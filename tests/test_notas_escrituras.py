"""Escrituras e procurações: importação do cadastro, verificação da minuta, lavratura com folhas, livro e traslados."""
import re

from tests.test_fluxo_web import _abrir, _preencher_tudo, _qualificar


def test_api_importacao(cliente):
    cliente.entrar("oficial")
    p = cliente.get("/api/pessoas?q=Maria").json()[0]
    j = cliente.get(f"/api/pessoas/{p['id']}/campos").json()
    assert j["campos"]["nome"] == "Maria Souza" and "cpf" in j["campos"]
    m = cliente.get("/api/matriculas?q=1").json()
    assert m and "descricao_imovel" in m[0]["campos"]
    aid = _abrir(cliente, "notas", "NOT-ESC-CV")
    assert "Importar do cadastro de pessoas" in cliente.get(f"/atos/{aid}/etapa/0").text


def test_verificacao_localiza_erros(cliente):
    cliente.entrar("oficial")
    aid = _abrir(cliente, "notas", "NOT-PROC")
    _preencher_tudo(cliente, aid, "NOT-PROC", {1: {"oud_cpf": "529.982.247-25"}, 2: {"poderes": "vender"}})
    r = cliente.get(f"/atos/{aid}/revisao")
    assert "mesmo CPF" in r.text and "Poderes outorgados descritos de forma insuficiente" in r.text
    _qualificar(cliente, aid)
    r = cliente.post(f"/atos/{aid}/enviar")
    assert "Verificação da minuta encontrou erros" in r.text


def test_sem_documento_digitalizado_bloqueia(cliente, monkeypatch):
    import tests.test_fluxo_web as f
    monkeypatch.setattr(f, "digitalizar", lambda *a: None)
    cliente.entrar("oficial")
    aid = _abrir(cliente, "notas", "NOT-PROC")
    f._preencher_tudo(cliente, aid, "NOT-PROC")
    assert "Digitalize o documento de identificação do(a) outorgante" in cliente.get(f"/atos/{aid}/revisao").text


def _pagar_e_selar(c, aid):
    from cartorio.config import config
    from cartorio.db import conectar
    con = conectar(config.banco)
    cob = con.execute("SELECT * FROM cobrancas WHERE ato_id = ?", (aid,)).fetchone()
    con.close()
    c.post("/caixa/abrir", {"saldo_inicial": "0,00"})
    valor = f"{cob['valor'] // 100},{cob['valor'] % 100:02d}"
    c.post("/caixa/receber", {"protocolo_id": str(cob["protocolo_id"]), "valor": valor, "meio": "pix", "comprovante": "E2E123"})
    return c.post(f"/atos/{aid}/selar")


def test_lavratura_livro_e_traslado(cliente):
    cliente.entrar("oficial")
    longo = "Cláusula especial de teste. " * 200  # força mais de uma folha
    aid = _abrir(cliente, "notas", "NOT-ESC-CV")
    _preencher_tudo(cliente, aid, "NOT-ESC-CV", {3: {"pld_suspeita": "Não", "valor_venal": "", "modalidade": "Presencial"}, 4: {"clausulas": longo}})
    _qualificar(cliente, aid)
    assert "Enviado para conferência" in cliente.post(f"/atos/{aid}/enviar").text
    cliente.post(f"/atos/{aid}/conferir", {"confirmo": "1"})
    r = _pagar_e_selar(cliente, aid)
    assert "Ato selado" in r.text and "Lavratura no livro" in r.text
    m = re.search(r"Livro de Notas nº (\d+), folhas (\d+) a (\d+)", r.text)
    assert m and int(m.group(3)) > int(m.group(2))
    r = cliente.get(f"/notas/atos/{aid}/livro")
    assert r.text.count("folha-livro") == int(m.group(3)) - int(m.group(2)) + 1 and "COMPRADOR" in r.text and "continua na folha" in r.text
    r = cliente.post(f"/notas/atos/{aid}/traslado", {"tipo": "primeiro", "entregue_a": "Maria Souza"})
    assert "PRIMEIRO TRASLADO" in r.text.upper() and "reprodução fiel" in r.text
    r = cliente.post(f"/notas/atos/{aid}/traslado", {"tipo": "primeiro", "entregue_a": "Maria Souza"})
    assert "já foi emitido" in r.text
    assert "Segundo traslado" in cliente.post(f"/notas/atos/{aid}/traslado", {"tipo": "segundo", "entregue_a": "João da Silva"}).text
    r = cliente.get("/notas/livro")
    assert "Escritura pública de compra e venda" in r.text
    # protocolo guarda os documentos digitalizados
    pid = re.search(r'href="/protocolos/(\d+)"', cliente.get(f"/atos/{aid}/revisao").text).group(1)
    r = cliente.get(f"/protocolos/{pid}")
    assert "Documentos digitalizados do protocolo" in r.text and r.text.count("doc.pdf") >= 3
    # o texto lavrado não se altera
    from cartorio.config import config
    from cartorio.db import conectar
    import pytest, sqlite3
    con = conectar(config.banco)
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("UPDATE notas_lavraturas SET texto = 'x' WHERE ato_id = ?", (aid,))
    con.close()


def test_procuracao_no_livro_de_procuracoes(cliente):
    cliente.entrar("oficial")
    aid = _abrir(cliente, "notas", "NOT-PROC")
    _preencher_tudo(cliente, aid, "NOT-PROC", {2: {"pld_suspeita": "Não", "em_causa_propria": "Não", "finalidade": "Ad judicia"}})
    _qualificar(cliente, aid)
    assert "Enviado para conferência" in cliente.post(f"/atos/{aid}/enviar").text
    cliente.post(f"/atos/{aid}/conferir", {"confirmo": "1"})
    r = _pagar_e_selar(cliente, aid)
    assert "Livro de Procurações nº 1, folha 1" in r.text
