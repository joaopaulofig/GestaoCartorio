"""Obrigações do serviço (digitalização da matrícula, indicadores real e pessoal) e telas de consulta por especialidade."""
import re

from cartorio import catalogo
from tests.test_fluxo_web import _abrir, _preencher_tudo, _qualificar, cumprir_obrigacoes


def _status(aid):
    from cartorio import obrigacoes
    from cartorio.config import config
    from cartorio.db import conectar
    con = conectar(config.banco)
    ato = con.execute("SELECT * FROM atos WHERE id = ?", (aid,)).fetchone()
    r = {x["ob"].id: x for x in obrigacoes.status(con, ato)}
    con.close()
    return r


def _ri_pronto(cliente):
    aid = _abrir(cliente, "ri", "RI-REG-CV")
    _preencher_tudo(cliente, aid, "RI-REG-CV")
    return aid


def test_indicadores_so_alertam_e_a_pesquisa_registra_o_resultado(cliente):
    cliente.entrar("oficial")
    aid = _ri_pronto(cliente)
    # qualifica sem cumprir as obrigações
    r = cliente.get(f"/atos/{aid}/procedimento")
    itens = re.findall(r'<select name="q_([^"]+)"', r.text)
    pid = re.search(r'action="/procedimentos/(\d+)/qualificacao"', r.text).group(1)
    cliente.post(f"/procedimentos/{pid}/qualificacao", {**{f"q_{i}": "conforme" for i in itens}, "acao": "concluir"})
    assert "Obrigações do serviço" in r.text and "OB-RI-02" in r.text
    # decisão do oficial (12/12/2026, PEN-34): a pesquisa nos indicadores só alerta, não bloqueia o envio
    assert not _status(aid)["OB-RI-02"]["ok"] and not _status(aid)["OB-RI-03"]["ok"]
    from cartorio import obrigacoes as ob_
    from cartorio.config import config as cfg_
    from cartorio.db import conectar as con_
    c_ = con_(cfg_.banco)
    ato_ = c_.execute("SELECT * FROM atos WHERE id = ?", (aid,)).fetchone()
    assert not [m for m in ob_.bloqueios(c_, ato_, "conferencia") if "OB-RI-02" in m or "OB-RI-03" in m]
    c_.close()
    # pesquisa registrada: a pesquisa executa de verdade e grava o resultado
    cliente.post(f"/obrigacoes/{aid}/pesquisar", {"ob": "OB-RI-02"})
    cliente.post(f"/obrigacoes/{aid}/pesquisar", {"ob": "OB-RI-03"})
    st = _status(aid)
    assert st["OB-RI-02"]["ok"] and st["OB-RI-03"]["ok"] and "Matrícula" in st["OB-RI-02"]["linhas"][0]["resumo"]
    assert "Enviado para conferência" in cliente.post(f"/atos/{aid}/enviar").text


def test_sem_matricula_digitalizada_nao_registra(cliente):
    cliente.entrar("oficial")
    aid = _ri_pronto(cliente)
    _qualificar(cliente, aid)  # cumpre também as obrigações
    st = _status(aid)
    assert all(x["ok"] for x in st.values())
    # remove a prova da digitalização: o registro (selagem) é barrado
    from cartorio.config import config
    from cartorio.db import conectar
    con = conectar(config.banco)
    con.execute("DELETE FROM anexos WHERE ato_id = ? AND item = 'Matrícula digitalizada'", (aid,))
    con.commit()
    con.close()
    assert "OB-RI-01 não cumprida" in cliente.post(f"/atos/{aid}/enviar").text or not _status(aid)["OB-RI-01"]["ok"]
    from cartorio import obrigacoes
    con = conectar(config.banco)
    ato = con.execute("SELECT * FROM atos WHERE id = ?", (aid,)).fetchone()
    assert any("OB-RI-01" in m for m in obrigacoes.bloqueios(con, ato, "selar"))
    assert not obrigacoes.bloqueios(con, ato, "conferencia")  # a digitalização só vale na hora de registrar
    con.close()


def test_modo_alerta_e_desligada_pelo_admin(cliente):
    cliente.entrar("oficial")
    aid = _ri_pronto(cliente)
    assert "OB-RI-02" in cliente.get("/admin/obrigacoes").text
    from cartorio import obrigacoes
    dados = {o.id: o.padrao for o in obrigacoes.OBRIGACOES}
    dados.update({"OB-RI-02": "alerta", "OB-RI-03": "desligada", "validade_dias": "5"})
    r = cliente.post("/admin/obrigacoes", dados)
    assert "Obrigações salvas" in r.text
    st = _status(aid)
    assert st["OB-RI-02"]["modo"] == "alerta" and "OB-RI-03" not in st
    assert "Opção inválida" in cliente.post("/admin/obrigacoes", {**dados, "OB-RI-01": "talvez"}).text


def test_pesquisa_registrada_nao_se_altera(cliente):
    cliente.entrar("oficial")
    aid = _ri_pronto(cliente)
    cliente.post(f"/obrigacoes/{aid}/pesquisar", {"ob": "OB-RI-03"})
    import sqlite3
    from cartorio.config import config
    from cartorio.db import conectar
    con = conectar(config.banco)
    try:
        con.execute("UPDATE obrigacoes_registro SET resultado = 'nada_consta'")
        raise AssertionError("deveria abortar")
    except sqlite3.DatabaseError as e:
        assert "não se altera" in str(e)
    con.close()


def test_outras_competencias_tem_obrigacoes(cliente):
    cliente.entrar("oficial")
    for atr, tipo, esperadas in [("rcpn", "RCPN-NASC", {"OB-RC-01a", "OB-RC-02"}), ("protesto", "PROT-APONT", {"OB-PT-01", "OB-PT-02"}),
                                 ("rtd", "RTD-REG", {"OB-TD-01a"}), ("rcpj", "RCPJ-CONST", {"OB-TD-01b", "OB-PJ-02"}), ("notas", "NOT-INV", {"OB-NT-02"})]:
        aid = _abrir(cliente, atr, tipo)
        assert esperadas <= set(_status(aid)), tipo
        r = cliente.get(f"/atos/{aid}/procedimento")
        assert "Obrigações do serviço" in r.text, tipo
    # declaração externa (RCTO/CENSEC) precisa de referência
    aid = _abrir(cliente, "notas", "NOT-INV")
    assert "recibo" in cliente.post(f"/obrigacoes/{aid}/declarar", {"ob": "OB-NT-02", "resultado": "nada_consta", "referencia": ""}).text
    cliente.post(f"/obrigacoes/{aid}/declarar", {"ob": "OB-NT-02", "resultado": "nada_consta", "referencia": "REC-1"})
    assert _status(aid)["OB-NT-02"]["ok"]


def test_telas_de_consulta(cliente):
    cliente.entrar("oficial")
    for atr, qs in [("ri", "matricula=1"), ("ri", "proprietario=Silva"), ("ri", "endereco=Rua"), ("ri", "documento=529.982.247-25"),
                    ("notas", "parte=Maria&livro=1"), ("rcpn", "nome=Maria"), ("protesto", "devedor=Silva&titulo=123"),
                    ("rtd", "parte=Silva"), ("rcpj", "entidade=Associa")]:
        r = cliente.get(f"/consultas/{atr}?{qs}")
        assert r.status_code == 200 and "Traceback" not in r.text and "Consultas" in r.text, (atr, qs)
        assert "Atos e protocolos" in r.text
    assert "Indicador real" in cliente.get("/consultas/ri?matricula=1").text
    assert "Preencha ao menos um campo" in cliente.get("/consultas/ri").text
    assert cliente.get("/consultas").status_code == 200
    # a consulta acha o ato pelo número do protocolo
    aid = _abrir(cliente, "ri", "RI-REG-CV")
    from cartorio.config import config
    from cartorio.db import conectar
    con = conectar(config.banco)
    num = con.execute("SELECT p.numero FROM protocolos p JOIN atos a ON a.protocolo_id = p.id WHERE a.id = ?", (aid,)).fetchone()["numero"]
    assert f"/atos/{aid}" in cliente.get(f"/consultas/ri?protocolo={num}").text
    # a trilha de auditoria guarda os campos usados, não o conteúdo
    d = con.execute("SELECT detalhes FROM auditoria WHERE acao = 'consulta.buscar' ORDER BY id DESC LIMIT 1").fetchone()["detalhes"]
    assert "campos" in d and "529" not in d
    con.close()


def test_catalogo_de_obrigacoes_referencia_tipos_validos():
    from cartorio import obrigacoes
    for o in obrigacoes.OBRIGACOES:
        assert all(catalogo.tipo(t) for t in o.tipos), o.id
        assert o.padrao in obrigacoes.MODOS and o.momento in obrigacoes.MOMENTOS
        assert o.especie != "documento" or o.item
