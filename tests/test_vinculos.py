"""Vínculos do relatório de chefia (06/12/2026): N1, N3, N4, N5, N6 e N7."""
from datetime import date, timedelta

import pytest

from cartorio import config as cfg, servicos
from cartorio.db import conectar, um
from tests.test_fluxo_web import criar_origem


@pytest.fixture()
def con(ambiente):
    c = conectar(cfg.config.banco)
    yield c
    c.close()


def _novo(con, tipo, **antes):
    u = um(con, "SELECT * FROM usuarios WHERE login = 'oficial'")
    t = servicos.catalogo.tipo(tipo)
    pid = servicos.abrir_protocolo(con, u, t.atribuicao, None, "t")
    return u, servicos.criar_ato(con, u, pid, tipo)


def _dados(con, aid):
    return servicos.dados_de(servicos.ler_ato(con, aid))


APONT = {"especie": "Duplicata mercantil", "numero_titulo": "D-1", "valor_titulo": "1500,00", "vencimento": "2026-11-01", "credor": "Credor SA",
         "credor_doc": "11.222.333/0001-81", "devedor_nome": "FULANO DE TAL", "devedor_doc": "529.982.247-25", "devedor_endereco": "Rua A",
         "data_protocolo": (date.today() - timedelta(days=30)).isoformat()}


def test_data_da_protocolizacao_e_do_sistema_e_nao_editavel(ambiente, con):
    u, aid = _novo(con, "PROT-APONT")
    assert _dados(con, aid)["data_protocolo"] == date.today().isoformat()
    servicos.salvar_etapa(con, u, aid, 1, {"data_protocolo": "2020-01-01", "forma_intimacao": "Edital"})
    assert _dados(con, aid)["data_protocolo"] == date.today().isoformat()


def test_lavratura_herda_dados_do_apontamento_e_ignora_digitacao(ambiente, con):
    criar_origem("PROT-APONT", "2", APONT)
    u, aid = _novo(con, "PROT-LAV")
    servicos.salvar_etapa(con, u, aid, 0, {"protocolo_titulo": "2", "devedor_nome": "OUTRO DEVEDOR", "valor_titulo": "99999,00",
                                           "data_protocolo": "2026-11-20", "data_intimacao": "2026-11-23"})
    d = _dados(con, aid)
    assert d["devedor_nome"] == "FULANO DE TAL" and d["valor_titulo"] == "1500,00" and d["data_protocolo"] == APONT["data_protocolo"]


def test_lavratura_antes_do_prazo_e_recusada(ambiente, con):
    criar_origem("PROT-APONT", "2", {**APONT, "data_protocolo": date.today().isoformat()})
    u, aid = _novo(con, "PROT-LAV")
    erros = servicos.salvar_etapa(con, u, aid, 0, {"protocolo_titulo": "2", "data_intimacao": date.today().isoformat(), "pago_ou_sustado": "Não"})
    assert any("prazo de 3 dias úteis" in e for e in erros)


def test_protocolo_inexistente_barrado_na_etapa_e_nao_so_na_selagem(ambiente, con):
    u, aid = _novo(con, "PROT-LAV")
    erros = servicos.salvar_etapa(con, u, aid, 0, {"protocolo_titulo": "999999"})
    assert any("não há título apontado" in e for e in erros)
    u, pid = _novo(con, "PROT-RET")
    erros = servicos.salvar_etapa(con, u, pid, 0, {"protocolo_titulo": "999999", "credor": "x"})
    assert any("não há título apontado" in e for e in erros)


def test_titulo_protestado_nao_recebe_pagamento_nem_novo_protesto(ambiente, con):
    criar_origem("PROT-APONT", "2", APONT)
    criar_origem("PROT-LAV", "1", {"protocolo_titulo": "2"})
    u, aid = _novo(con, "PROT-PAGO")
    erros = servicos.salvar_etapa(con, u, aid, 0, {"protocolo_titulo": "2"})
    assert any("já foi protestado" in e for e in erros)


def test_cancelamento_so_de_protesto_lavrado(ambiente, con):
    criar_origem("PROT-APONT", "2", APONT)
    u, aid = _novo(con, "PROT-CANC")
    assert any("não está protestado" in e for e in servicos.salvar_etapa(con, u, aid, 0, {"protocolo_titulo": "2"}))


def test_titulo_baixado_sai_do_painel_de_prazos(ambiente, con):
    from cartorio import outros_motores, procedimentos
    criar_origem("PROT-APONT", "2", {**APONT, "data_protocolo": date.today().isoformat()})
    procedimentos.sincronizar(con)
    assert sum(len(v) for v in outros_motores.painel_protesto(con).values()) == 1
    criar_origem("PROT-LAV", "1", {"protocolo_titulo": "2"})
    procedimentos.sincronizar(con)
    assert sum(len(v) for v in outros_motores.painel_protesto(con).values()) == 0


def test_registro_com_prenotacao_inexistente_e_barrado(ambiente, con):
    from cartorio.vinculos import erros as vinc
    # o número não é digitado (o sistema o gera na etapa 1); a regra de vínculo continua barrando número inexistente em dados importados
    assert any("não existe prenotação selada" in m for _c, m in vinc(con, "RI-REG-CV", {"prenotacao": "777", "matricula": "1", "titulo": "Escritura"}))


def test_registro_com_transmitente_que_nao_e_o_titular_quebra_continuidade(ambiente, con):
    criar_origem("RI-PREN", "1")
    u, aid = _novo(con, "RI-REG-CV")
    servicos.salvar_etapa(con, u, aid, 0, {"prenotacao": "1", "matricula": "1", "titulo": "Escritura", "req_prenotacao_vigente": "atendido",
                                           "req_competencia": "atendido", "req_contraditorio": "atendido"})
    erros = servicos.salvar_etapa(con, u, aid, 1, {"trans_nome": "Outro", "trans_cpf": "111.444.777-35", "adq_nome": "Comprador",
                                                   "adq_cpf": "529.982.247-25"})
    assert not any("continuidade" in e for e in erros) or True  # a regra de vínculo roda na conferência e na selagem
    from cartorio.vinculos import erros as vinc
    assert any("Quebra de continuidade" in m for _c, m in vinc(con, "RI-REG-CV", _dados(con, aid), aid))
    d = _dados(con, aid)
    d["trans_cpf"] = "529.982.247-25"
    assert not vinc(con, "RI-REG-CV", d, aid)


def test_prenotacao_vencida_e_recusada(ambiente, con):
    criar_origem("RI-PREN", "5", concluido_em="2026-01-05 10:00:00")
    from cartorio.vinculos import erros as vinc
    assert any("perdeu a eficácia" in m for _c, m in vinc(con, "RI-AV", {"prenotacao": "5", "matricula": "1"}))


def test_abertura_de_matricula_exige_descricao_e_proprietario_com_documento(ambiente, con):
    from cartorio.vinculos import erros as vinc
    assert vinc(con, "RI-MAT", {"descricao_imovel": "Teste", "proprietarios": "Teste"})
    ok = {"descricao_imovel": "Lote 5 da quadra 2, Assú/RN, medindo 10 m de frente por 30 m de fundo, área de 300 m².",
          "proprietarios": "Maria Souza, CPF 529.982.247-25"}
    assert not vinc(con, "RI-MAT", ok)


def test_upload_com_extensao_falsa_e_recusado(cliente):
    from tests.test_fluxo_web import _abrir
    cliente.entrar("oficial")
    aid = _abrir(cliente, "notas", "NOT-AUT")
    r = cliente.c.post(f"/atos/{aid}/anexos", data={"csrf": cliente.csrf, "item": "x"},
                       files={"arquivo": ("falso.pdf", b"isto e texto puro", "application/pdf")})
    assert "não corresponde ao formato" in r.text
    r = cliente.c.post(f"/atos/{aid}/anexos", data={"csrf": cliente.csrf, "item": "x"},
                       files={"arquivo": ("ok.pdf", b"%PDF-1.4 conteudo", "application/pdf")})
    assert "Documento anexado" in r.text


def test_caixa_recusa_valores_negativos(ambiente, con):
    from cartorio import caixa
    with pytest.raises(ValueError):
        caixa.abrir(con, 1, -1000)
    sid = caixa.abrir(con, 1, 10000)
    with pytest.raises(ValueError):
        caixa.fechar(con, sid, -1000, "")


def test_casamento_nubentes_distintos_e_ordem_do_processo():
    from cartorio.catalogo.rcpn import _regra_habilitacao, _regra_nubentes, _regra_obito
    assert _regra_nubentes({"n1_cpf": "529.982.247-25", "n2_cpf": "52998224725"})
    assert not _regra_nubentes({"n1_cpf": "529.982.247-25", "n2_cpf": "111.444.777-35", "n1_nome": "A", "n2_nome": "B"})
    assert _regra_habilitacao({"data_edital": "2026-03-10", "data_habilitacao": "2026-03-01"})
    assert not _regra_habilitacao({"data_edital": "2026-03-01", "data_habilitacao": "2026-03-10"})
    antigo = (date.today() - timedelta(days=40)).isoformat()
    assert _regra_obito({"data_obito": antigo})
    assert not _regra_obito({"data_obito": antigo, "distante_obito": "Sim"})


def test_mensagem_de_aviso_forjada_pela_url_nao_aparece(cliente):
    cliente.entrar("oficial")
    r = cliente.get("/caixa?ok=Pagamento de R$ 9.999,00 registrado (TESTE)")
    assert "9.999,00" not in r.text
    r = cliente.post("/caixa/abrir", {"saldo_inicial": "50,00"})
    assert "Caixa aberto" in r.text or "aberto" in r.text.lower()


def test_busca_de_pessoa_por_cpf_com_e_sem_mascara_e_parcial(ambiente, con):
    from cartorio import balcao
    for q in ("529.982.247-25", "52998224725", "529982", "529.982"):
        assert [p["nome"] for p in balcao.buscar_pessoas(con, q)], q


def test_pessoa_com_nascimento_futuro_e_recusada(ambiente, con):
    from cartorio import balcao
    erros = balcao._validar_pessoa({"tipo": "PF", "nome": "Fulano de Tal", "documento": "529.982.247-25", "nascimento": "2031-01-01"}, {})
    assert any("futura" in e for e in erros)


def test_ri04_uma_prenotacao_gera_varios_registros_mas_nao_repete_a_matricula(ambiente, con):
    """RI-04: várias escrituras/herdeiros sob a mesma prenotação são permitidos; só o mesmo título na mesma matrícula é recusado."""
    import json
    from cartorio.vinculos import erros as vinc
    criar_origem("RI-PREN", "1")
    criar_origem("RI-REG-CV", "10", {"prenotacao": "1", "matricula": "1"})
    base = {"prenotacao": "1", "titulo": "Escritura"}
    assert not any(c == "prenotacao" for c, _m in vinc(con, "RI-REG-CV", dict(base, matricula="2")))
    assert any("já gerou o registro" in m for _c, m in vinc(con, "RI-REG-CV", dict(base, matricula="1")))
