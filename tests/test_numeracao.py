"""Numeração automática: sequencial, sem repetição, sem lacuna, com virada de ano e sob concorrência."""
import sqlite3
import threading
from datetime import date

import pytest

from cartorio import config as cfg, numeracao, servicos
from cartorio.db import conectar, proximo_numero, transacao, um


@pytest.fixture()
def con(ambiente):
    c = conectar(cfg.config.banco)
    yield c
    c.close()


def _admin(con):
    return um(con, "SELECT * FROM usuarios WHERE perfil = 'admin' LIMIT 1") or um(con, "SELECT * FROM usuarios LIMIT 1")


def test_sequencia_simples_e_razao(con):
    with transacao(con):
        a = [proximo_numero(con, "T-LIVRO") for _ in range(5)]
    assert a == [1, 2, 3, 4, 5]
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO numeros_emitidos(chave, numero, emitido_em) VALUES ('T-LIVRO', 3, 'x')")


def test_numero_fora_de_transacao_e_recusado(con):
    with pytest.raises(RuntimeError):
        proximo_numero(con, "T-LIVRO")


def test_rollback_nao_deixa_lacuna(con):
    with transacao(con):
        assert proximo_numero(con, "T-LIVRO") == 1
    with pytest.raises(ValueError):
        with transacao(con):
            assert proximo_numero(con, "T-LIVRO") == 2
            raise ValueError("ato falhou")
    with transacao(con):
        assert proximo_numero(con, "T-LIVRO") == 2


def test_contador_zerado_continua_do_maior_numero_dos_atos(con):
    u = _admin(con)
    for _ in range(3):
        servicos.abrir_protocolo(con, u, "ri", None, "x")
    ano = date.today().year
    con.execute("UPDATE numeracao SET valor = 0 WHERE chave = ?", (f"PROTOCOLO-{ano}",))
    con.execute("DELETE FROM numeros_emitidos")
    ach = numeracao.auditar(con)
    assert any(a["chave"] == f"PROTOCOLO-{ano}" and a["nivel"] == "erro" for a in ach)
    pid = servicos.abrir_protocolo(con, u, "ri", None, "x")
    assert um(con, "SELECT numero FROM protocolos WHERE id = ?", pid)["numero"] == f"{ano}/000004"


def test_virada_de_ano_reinicia_protocolo_mas_nao_repete(con, monkeypatch):
    u = _admin(con)
    class D(date):
        hoje = date(2026, 12, 31)
        @classmethod
        def today(cls):
            return cls.hoje
    monkeypatch.setattr(servicos, "date", D)
    p1 = servicos.abrir_protocolo(con, u, "ri", None, "x")
    p2 = servicos.abrir_protocolo(con, u, "ri", None, "x")
    D.hoje = date(2027, 1, 2)
    p3 = servicos.abrir_protocolo(con, u, "ri", None, "x")
    nums = [um(con, "SELECT numero FROM protocolos WHERE id = ?", i)["numero"] for i in (p1, p2, p3)]
    assert nums[2] == "2027/000001"
    assert len(set(nums)) == 3 and nums[:2] == [nums[0], nums[0][:5] + "%06d" % (int(nums[0][5:]) + 1)]


def test_concorrencia_protocolos_sem_repeticao_e_sem_lacuna(ambiente):
    erros, ids = [], []
    base = conectar(cfg.config.banco)
    u = dict(_admin(base))
    base.close()

    def trabalho():
        c = conectar(cfg.config.banco)
        try:
            for _ in range(15):
                ids.append(servicos.abrir_protocolo(c, u, "ri", None, "concorrente"))
        except Exception as e:  # noqa: BLE001
            erros.append(repr(e))
        finally:
            c.close()

    ts = [threading.Thread(target=trabalho) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not erros
    c = conectar(cfg.config.banco)
    nums = [r["numero"] for r in c.execute("SELECT numero FROM protocolos WHERE descricao = 'concorrente'")]
    assert len(nums) == len(set(nums)) == 120
    seq = sorted(int(n[5:]) for n in nums)
    assert seq == list(range(seq[0], seq[0] + 120))
    c.close()


def test_concorrencia_numeros_de_livro(ambiente):
    resultados, erros = [], []

    def trabalho():
        c = conectar(cfg.config.banco)
        try:
            for _ in range(20):
                with transacao(c):
                    resultados.append(proximo_numero(c, "RI-LIVRO1"))
        except Exception as e:  # noqa: BLE001
            erros.append(repr(e))
        finally:
            c.close()

    ts = [threading.Thread(target=trabalho) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not erros
    assert sorted(resultados) == list(range(1, 121))


def test_sequencia_matricula_e_traslado_unicos(con):
    con.execute("INSERT INTO matriculas(numero, descricao_imovel, criado_em) VALUES (900, 'x', '2026-01-01')")
    mid = um(con, "SELECT id FROM matriculas WHERE numero = 900")["id"]
    assert numeracao.proxima_sequencia_matricula(con, mid) == 1
    con.execute("INSERT INTO matricula_lancamentos(matricula_id, sequencia, tipo, texto, data) VALUES (?,1,'R','t','d')", (mid,))
    assert numeracao.proxima_sequencia_matricula(con, mid) == 2
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO matricula_lancamentos(matricula_id, sequencia, tipo, texto, data) VALUES (?,1,'AV','t','d')", (mid,))


def test_matricula_nova_segue_a_maior_importada(con):
    con.execute("INSERT INTO matriculas(numero, descricao_imovel, criado_em) VALUES (5000, 'importada', '2026-01-01')")
    with transacao(con):
        assert proximo_numero(con, "RI-MATRICULA") == 5001


def test_tela_de_numeracao_para_o_administrador(cliente):
    cliente.entrar("admin")
    r = cliente.get("/admin/numeracao")
    assert r.status_code == 200 and "Numeração dos atos" in r.text


def test_atos_selados_recebem_numeros_consecutivos_e_distintos(cliente):
    from datetime import date
    from tests.test_fluxo_web import _abrir, _preencher_tudo, _qualificar
    cliente.entrar("oficial")
    numeros = []
    for _ in range(3):
        aid = _abrir(cliente, "rcpn", "RCPN-OBITO")
        _preencher_tudo(cliente, aid, "RCPN-OBITO", {0: {"data_obito": date.today().isoformat(), "cremacao": "Não", "fora_prazo": "Não"}})
        _qualificar(cliente, aid)
        cliente.post(f"/atos/{aid}/enviar")
        cliente.post(f"/atos/{aid}/conferir", {"confirmo": "1"})
        cliente.post(f"/atos/{aid}/selar")
        c = conectar(cfg.config.banco)
        a = um(c, "SELECT numero_ato, livro, folha, situacao FROM atos WHERE id = ?", aid)
        c.close()
        assert a["situacao"] == "selado"
        numeros.append((a["livro"], a["folha"], a["numero_ato"]))
    assert [n[2] for n in numeros] == ["1", "2", "3"]
    assert len(set(numeros)) == 3
