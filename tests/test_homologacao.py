"""Regressões do relatório de testes para homologação de 12/12/2026."""
import json
import re
import threading
from datetime import date

import pytest

from cartorio import auditoria, certidoes
from cartorio.config import config
from cartorio.db import agora, conectar
from cartorio.integracoes import siex

from .test_fluxo_web import _abrir, _preencher_tudo, _qualificar


def test_b3_auditoria_com_acessos_simultaneos(cliente):
    def gravar():
        con = conectar(config.banco)
        for _ in range(40):
            auditoria.registrar(con, "teste.simultaneo")
        con.close()

    fios = [threading.Thread(target=gravar) for _ in range(8)]
    [f.start() for f in fios]
    [f.join() for f in fios]
    assert auditoria.verificar_cadeia(conectar(config.banco))[0]


def _ato(con, tipo, dados, situacao="selado", numero="", quando=None):
    atribuicao = "protesto" if tipo.startswith("PROT") else "ri"
    n = con.execute("SELECT COUNT(*) FROM protocolos").fetchone()[0] + 1
    prot = con.execute("INSERT INTO protocolos(numero, atribuicao, criado_em) VALUES (?,?,?)", (f"T{n}", atribuicao, agora())).lastrowid
    aid = con.execute("INSERT INTO atos(protocolo_id, atribuicao, tipo, versao_catalogo, situacao, dados, numero_ato, criado_em, concluido_em)"
                      " VALUES (?,?,?,'t',?,?,?,?,?)",
                      (prot, atribuicao, tipo, situacao, json.dumps(dados), numero, agora(), quando or agora())).lastrowid
    return con.execute("SELECT * FROM atos WHERE id = ?", (aid,)).fetchone()


def _contraditorio(con, ato, matricula):
    pid = con.execute("INSERT INTO procedimentos(pedido_id, ato_id, atribuicao, tipo, numero_juridico, criado_em) VALUES (?,?,?,?,?,?)",
                      (ato["protocolo_id"], ato["id"], "ri", ato["tipo"], f"J{ato['id']}", agora())).lastrowid
    con.execute("INSERT INTO contraditorios(procedimento_id, matricula, cadastrado_em) VALUES (?,?,?)", (pid, matricula, agora()))


def test_b2_certidao_de_protesto_calculada(cliente):
    con = conectar(config.banco)
    lav = {"protocolo_titulo": "1", "devedor_doc": "111.444.777-35", "devedor_nome": "Maria Souza"}
    _ato(con, "PROT-LAV", lav, numero="1")
    pedido = _ato(con, "PROT-CERT", {}, "rascunho")
    d, erros = certidoes.completar(con, pedido, {"resultado": "Negativa", "pesquisado_doc": "11144477735"})
    assert not erros and d["resultado"] == "Positiva" and d["titulos"] == "1" and "Maria Souza" in d["detalhes"]
    manual = {"resultado": "Positiva", "titulos": "3", "detalhes": "Protesto antigo do livro 9", "pesquisado_doc": "11144477735"}
    d = certidoes.completar(con, pedido, manual)[0]
    assert d["titulos"] == "3" and "livro 9" in d["detalhes"] and "Maria Souza" in d["detalhes"]
    assert certidoes.completar(con, pedido, d)[0] == d
    _ato(con, "PROT-CANC", {"protocolo_titulo": "1"}, numero="2")
    d, erros = certidoes.completar(con, pedido, {"resultado": "Negativa", "pesquisado_doc": "11144477735"})
    assert not erros and d["resultado"] == "Negativa"


def test_b1_certidao_de_matricula_transcreve_e_lista_pendentes(cliente):
    con = conectar(config.banco)
    mid = con.execute("INSERT INTO matriculas(numero, descricao_imovel, proprietarios, criado_em) VALUES (7,'Lote 7','João',?)", (agora(),)).lastrowid
    con.execute("INSERT INTO matricula_lancamentos(matricula_id, sequencia, tipo, texto, data) VALUES (?,1,'R','R-1/7 – compra e venda',?)", (mid, agora()))
    _ato(con, "RI-PREN", {"matriculas": "7"}, numero="3")
    pedido = _ato(con, "RI-CERT", {}, "rascunho")
    d, erros = certidoes.completar(con, pedido, {"matricula": "7"})
    assert not erros and "R-1/7 – compra e venda" in d["conteudo"] and "Prenotação nº 3" in d["prenotacoes"]
    assert certidoes.completar(con, pedido, d)[0]["conteudo"] == d["conteudo"]  # recalcular não duplica
    # outra certidão sobre a matrícula não é título pendente; nota devolutiva não baixa a prenotação
    outra = _ato(con, "RI-CERT", {"matricula": "7"}, "rascunho")
    _contraditorio(con, outra, 7)
    _ato(con, "RI-NOTA", {"prenotacao": "3"}, numero="1")
    d = certidoes.completar(con, pedido, {"matricula": "7"})[0]
    assert "Prenotação nº 3" in d["prenotacoes"] and "RI-CERT" not in d["prenotacoes"]
    # certidão sem texto não sai
    nota = _ato(con, "NOT-CERT", {}, "rascunho")
    assert certidoes.completar(con, nota, {"tipo_certidao": "Certidão em inteiro teor / segundo traslado de escritura"})[1]


def test_a2_rodape_nao_afirma_assinatura():
    assert "ICP-Brasil" not in certidoes.RODAPE


@pytest.mark.parametrize("tipo,dados", [("RCPN-CAS", {}), ("RCPN-CERT", {}), ("RCPN-CERT", {"tipo": "Negativa"})])
def test_b4_selos_saem_com_status(cliente, tipo, dados):
    from cartorio import catalogo
    for s in catalogo.tipo(tipo).servicos(dados):
        if siex._em(s["servico"], siex.STATUS_OBRIGATORIO):
            assert s.get("status"), s


@pytest.mark.parametrize("perfil", ["escrevente", "atendente", "auditor", "caixa", "dpo", "oficial"])
def test_m2_nenhum_link_leva_a_acesso_negado(cliente, perfil):
    cliente.entrar(perfil)
    vistos, fila, negados = {"/"}, ["/"], []
    origem = {}
    while fila and len(vistos) < 200:
        url = fila.pop(0)
        r = cliente.get(url)
        if r.status_code == 403:
            negados.append(f"{url} (em {origem.get(url)})")
            continue
        if "text/html" not in r.headers.get("content-type", ""):
            continue
        for h in re.findall(r'<a [^>]*href="(/[^"#?]*)', r.text):
            if h not in vistos and not h.startswith(("/sair", "/static")):
                vistos.add(h)
                origem[h] = url
                fila.append(h)
    assert any(u != "/" for u in vistos) and not negados, negados[:25]


def test_a1_exame_positivo_exige_as_etapas_anteriores(cliente):
    from cartorio import qualificacao
    con = conectar(config.banco)
    con.execute("UPDATE serventia SET par_fluxo_sete_etapas = 'obrigatorio'")
    cliente.entrar("oficial")
    aid = _abrir(cliente, "ri", "RI-AV")
    cliente.get(f"/atos/{aid}/procedimento")
    proc = con.execute("SELECT * FROM procedimentos WHERE ato_id = ?", (aid,)).fetchone()
    u = con.execute("SELECT * FROM usuarios WHERE login = 'oficial'").fetchone()
    qualificacao.marcar(con, u, proc["id"], {i.id: ("conforme", "") for i in qualificacao.itens(con, "RI-AV")})
    with pytest.raises(qualificacao.ErroQualif, match="etapa 1"):
        qualificacao.concluir(con, u, proc["id"])


def test_b1_minuta_e_documento_da_certidao_trazem_a_matricula(cliente):
    from .test_fluxo_sete_etapas import _avancar_ate_5, _obrigatorio, _proc
    _obrigatorio()
    cliente.entrar("oficial")
    con = conectar(config.banco)
    oficial = con.execute("SELECT id FROM usuarios WHERE login = 'oficial'").fetchone()["id"]
    mid = con.execute("INSERT INTO matriculas(numero, descricao_imovel, proprietarios, criado_em) VALUES (4521,'Lote 7','João',?)", (agora(),)).lastrowid
    con.execute("INSERT INTO matricula_lancamentos(matricula_id, sequencia, tipo, texto, data) VALUES (?,1,'R','R-1/4521 – hipoteca',?)", (mid, agora()))
    aid = _abrir(cliente, "ri", "RI-CERT")
    _preencher_tudo(cliente, aid, "RI-CERT", {0: {"tipo_certidao": "Inteiro teor / ônus reais da matrícula", "matricula": "4521", "canal": "Balcão",
                                                  "conteudo": "", "prenotacoes": ""}})
    con.execute("UPDATE protocolos SET descricao = 'Pedido de certidão de inteiro teor'")
    pid = _proc(cliente, aid)
    _avancar_ate_5(cliente, aid, pid, f"/procedimentos/{pid}/fluxo", oficial)
    minuta = con.execute("SELECT texto FROM minutas WHERE procedimento_id = ? ORDER BY versao DESC", (pid,)).fetchone()["texto"]
    documento = cliente.get(f"/atos/{aid}/documento").text
    for texto in (minuta, documento):
        assert "R-1/4521 – hipoteca" in texto and "(transcrever" not in texto and "________" not in texto


def test_m3_demonstracao_emite_nfse_sem_configurar(cliente):
    from .test_fiscal import _atendimento_pago
    cliente.entrar("admin")
    pid = _atendimento_pago(cliente)
    cliente.post(f"/fiscal/nfse/protocolo/{pid}")
    assert conectar(config.banco).execute("SELECT COUNT(*) n FROM nfse").fetchone()["n"] > 0
