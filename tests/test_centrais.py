"""Adaptadores das centrais: fichas, configuração por ambiente e montagem das requisições."""
import json

from cartorio.integracoes.adaptadores import FICHAS, adaptador, resolver_operacao

TODAS = ["SIEX", "CONECTA+RN", "ONR", "CNIB", "CENSEC", "e-Notariado", "DOI", "CRC", "SIRC", "CENPROT", "ONRTDPJ", "Receita Federal", "COAF"]


def test_todas_as_centrais_tem_ficha_completa():
    for s in TODAS:
        f = FICHAS[s]
        assert f.protocolo and f.autenticacao and f.como_obter and f.operacoes
        assert f.especificacao in ("publica", "restrita", "portal")
        if f.especificacao != "publica":
            assert f.pedir_a


def test_simulado_nunca_envia():
    def transporte(*a):
        raise AssertionError("não deveria enviar")
    for s in TODAS:
        r = adaptador(s).enviar(FICHAS[s].operacoes[0], {"protocoloEnvio": "1", "tabela": "t", "cns": "1", "id_ordem_judicial": "1", "id": "1", "cpf_cnpj": "1"}, "simulado", transporte)
        assert r.situacao == "simulado"


def test_homologacao_sem_credencial_lista_variaveis(monkeypatch):
    monkeypatch.delenv("CARTORIO_ONRTDPJ_HML_TOKEN", raising=False)
    monkeypatch.delenv("CARTORIO_ONRTDPJ_TOKEN", raising=False)
    r = adaptador("ONRTDPJ").enviar("enviar_indice_rtd", {}, "homologacao")
    assert r.situacao == "erro" and "CARTORIO_ONRTDPJ_HML_TOKEN" in r.resposta


def test_onrtdpj_homologacao_monta_requisicao_do_manual(monkeypatch):
    monkeypatch.setenv("CARTORIO_ONRTDPJ_HML_TOKEN", "tok-hml")
    enviados = []

    def transporte(req, amb):
        enviados.append(req)
        return 201, json.dumps({"protocoloEnvio": "P123"}).encode()
    r = adaptador("ONRTDPJ").enviar("enviar_indice_rtd", {"numeroRegistro": 10}, "homologacao", transporte)
    req = enviados[0]
    assert r.situacao == "enviado" and r.protocolo_externo == "P123"
    assert req.url == "https://indices.fpsti.com.br/indices/api/v1/rtd/atos"
    assert req.cabecalhos["Authorization"] == "Bearer tok-hml" and req.cabecalhos["Idempotency-Key"]


def test_producao_usa_credencial_de_producao_e_url_substituivel(monkeypatch):
    monkeypatch.setenv("CARTORIO_CENPROT_TOKEN", "tok-prd")
    monkeypatch.setenv("CARTORIO_CENPROT_URL", "https://api.exemplo/cenprot")
    enviados = []
    r = adaptador("CENPROT").enviar("Atualização da CENPROT (protestos)", {"valor": 10.556}, "producao",
                                    lambda req, a: (enviados.append(req) or (200, b"{}")))
    assert r.situacao == "enviado"
    assert enviados[0].url == "https://api.exemplo/cenprot/lotes/protestos"
    assert json.loads(enviados[0].corpo)["valor"] == 10.56


def test_onr_soap_com_hash_sha1(monkeypatch):
    monkeypatch.setenv("CARTORIO_ONR_HML_CHAVE", "CHAVE")
    monkeypatch.setenv("CARTORIO_ONR_HML_URL", "https://hml.onr")
    a = adaptador("ONR")
    req = a.montar("ObterXMLSolicitacoes_v4", {"_token": "ABC123", "_ambiente": "homologacao"}, "homologacao")
    import hashlib
    assert hashlib.sha1(b"CHAVEABC123").hexdigest() in req.corpo.decode()
    assert req.cabecalhos["SOAPAction"].endswith("ObterXMLSolicitacoes_v4")


def test_central_so_portal_pede_envio_manual():
    r = adaptador("COAF").enviar("comunicar_operacao", {}, "producao")
    assert r.situacao == "aguardando_manual" and "siscoaf" in r.resposta


def test_operacoes_do_catalogo_sao_roteadas():
    assert resolver_operacao("CENSEC", "Comunicação ao RCTO – Registro Central de Testamentos On-line") == "comunicar_rcto"
    assert resolver_operacao("CENSEC", "Comunicação à CESDI") == "comunicar_cesdi"
    assert resolver_operacao("CRC", "Pedido de certidão via CRC (e-Protocolo)") == "obter2aViaCertidaoPendente"
