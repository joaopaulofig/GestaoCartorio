import re
"""Backup, restauração, cabeçalhos de produção e relatório LGPD por titular."""
import pytest

from cartorio import backup
from cartorio.config import config
from cartorio.db import conectar, um
from cartorio.rotas.admin import gerar_backup


def test_backup_restaura_e_guarda_o_banco_atual(ambiente):
    con = conectar(config.banco)
    destino, _ = gerar_backup(con)
    con.execute("UPDATE serventia SET nome = 'ALTERADO DEPOIS DO BACKUP'")
    con.commit()
    nome_backup = um(sqlite_ro(destino), "SELECT nome FROM serventia")["nome"]
    con.close()
    guarda = backup.restaurar(str(destino))
    assert guarda.exists()
    c2 = conectar(config.banco)
    assert um(c2, "SELECT nome FROM serventia")["nome"] == nome_backup
    c2.close()


def sqlite_ro(p):
    import sqlite3
    c = sqlite3.connect(p)
    c.row_factory = sqlite3.Row
    return c


def test_restaurar_recusa_arquivo_invalido_e_cadeia_quebrada(ambiente, tmp_path):
    lixo = tmp_path / "lixo.db"
    lixo.write_text("isto não é um banco")
    with pytest.raises(backup.ErroRestauracao):
        backup.restaurar(str(lixo))
    with pytest.raises(backup.ErroRestauracao, match="não encontrado"):
        backup.restaurar(str(tmp_path / "nao-existe.db"))
    con = conectar(config.banco)
    destino, _ = gerar_backup(con)
    con.close()
    adulterado = tmp_path / "cartorio-adulterado.db"
    adulterado.write_bytes(destino.read_bytes())
    c = sqlite_ro(adulterado)
    c.execute("DROP TRIGGER auditoria_sem_update")
    c.execute("UPDATE auditoria SET acao = 'x' WHERE id = (SELECT MIN(id) FROM auditoria)")
    c.commit()
    c.close()
    with pytest.raises(backup.ErroRestauracao, match="auditoria"):
        backup.restaurar(str(adulterado))


def test_copia_externa_e_retencao(ambiente, tmp_path):
    con = conectar(config.banco)
    arqs = []
    for i in range(4):
        d, _ = gerar_backup(con)
        novo = d.with_name(f"cartorio-2026010{i}-000000.db")
        d.rename(novo)
        arqs.append(novo)
    con.close()
    cop = backup.copiar_externo(arqs[-1], str(tmp_path / "externo"))
    assert cop.read_bytes() == arqs[-1].read_bytes()
    assert backup.podar(arqs[0].parent, 2) >= 2
    assert len(list(arqs[0].parent.glob("cartorio-*.db"))) == 2


def test_hsts_so_com_https(app, monkeypatch):
    from fastapi.testclient import TestClient
    c = TestClient(app)
    assert "Strict-Transport-Security" not in c.get("/login").headers
    monkeypatch.setattr(config, "cookie_seguro", True)
    h = c.get("/login").headers
    assert "max-age" in h["Strict-Transport-Security"]


def test_relatorio_acessos_por_titular(cliente):
    cliente.entrar("admin")
    r = cliente.post("/pessoas/nova", data={"tipo": "PF", "nome": "Maria Titular Teste", "documento": "390.533.447-05"})
    assert "/pessoas/nova" not in str(r.url), re.findall(r"class=\"(?:erro|aviso)[^>]*>(.{0,200})", r.text)
    rel = cliente.get("/lgpd/titular?q=39053344705")
    assert rel.status_code == 200
    assert "Maria Titular Teste" in rel.text and "pessoa.criar" in rel.text
