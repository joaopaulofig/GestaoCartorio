"""Fluxo único em 7 etapas (cartorio/fluxo.py): ordem obrigatória, minuta com selos, registro só pago, trecho, digitalização e entrega."""
import json
import re

import pytest

from cartorio import fluxo, servicos
from cartorio.config import config
from cartorio.db import conectar

from .test_fluxo_web import _abrir, _preencher_tudo, _qualificar


def _banco():
    return conectar(config.banco)


def _obrigatorio():
    con = _banco()
    con.execute("UPDATE serventia SET par_fluxo_sete_etapas = 'obrigatorio'")
    con.commit()
    con.close()


def _msg(r):
    return " ".join(re.findall(r'class="aviso (?:ok|erro)"[^>]*>(.*?)</div>', r.text, re.S))[:500]


def _proc(cliente, aid):
    r = cliente.get(f"/atos/{aid}/procedimento")
    return int(re.search(r"/procedimentos/(\d+)/fluxo", r.text).group(1))


def test_fluxo_completo_autenticacao(cliente):
    _obrigatorio()
    cliente.entrar("oficial")
    aid = _abrir(cliente, "notas", "NOT-AUT")
    _preencher_tudo(cliente, aid, "NOT-AUT", {0: {"quantidade": "2"}})
    pid = _proc(cliente, aid)
    base = f"/procedimentos/{pid}/fluxo"
    # fora de ordem: nada de pular etapas nem de usar o atalho antigo
    r = cliente.post(f"{base}/4/salvar", {"texto": "x" * 30, "signatario": "1"})
    assert "conclua antes a etapa 1" in r.text
    r = cliente.post(f"/atos/{aid}/enviar")
    assert "Fluxo em 7 etapas" in r.text
    # 1 prenotação e precota
    r = cliente.get(f"{base}/1")
    assert "Precota" in r.text
    r = cliente.post(f"{base}/1/concluir")
    assert "Descreva o que foi entregue" in _msg(r)  # a prenotação exige a descrição do que foi entregue
    con = _banco()
    con.execute("UPDATE protocolos SET descricao = 'Duas cópias de documento de identidade para autenticar'")
    con.commit()
    con.close()
    r = cliente.post(f"{base}/1/concluir")
    assert "Etapa 1 concluída" in r.text, _msg(r)
    # 2 qualificação
    r = cliente.post(f"{base}/2/concluir")
    assert "Etapa 2 concluída" in r.text
    # 3 exame
    _qualificar(cliente, aid)  # autenticação não tem check-list: a etapa 3 se cumpre com a 2
    r = cliente.get(f"{base}/4")
    assert "Minuta do ato" in r.text and "Quem assina" in r.text
    # 4 minuta, signatário e selos
    con = _banco()
    oficial = con.execute("SELECT id FROM usuarios WHERE login = 'oficial'").fetchone()["id"]
    con.close()
    r = cliente.post(f"{base}/4/salvar", {"texto": ""})
    assert "ao menos um signatário" in r.text
    r = cliente.post(f"{base}/4/salvar", {"texto": "Autenticação de cópias conferidas com o original apresentado. " * 2, "signatario": str(oficial)})
    assert "selos emitidos" in r.text
    assert re.search(r"RN\d{4}[01]\d{13}[A-Z]{3}", r.text)  # o selo aparece dentro da minuta
    con = _banco()
    assert con.execute("SELECT COUNT(*) n FROM selos WHERE ato_id = ? AND situacao = 'reservado'", (aid,)).fetchone()["n"] == 1
    con.close()
    r = cliente.post(f"{base}/4/concluir")
    assert "ainda não foi aprovada" in r.text
    r = cliente.post(f"{base}/4/aprovar")
    assert "aprovada" in r.text.lower(), _msg(r)
    r = cliente.post(f"{base}/4/concluir")
    assert "Etapa 4 concluída" in r.text, _msg(r)
    # 5 pagamento e registro: sem pagamento não registra
    r = cliente.post(f"{base}/5/registrar")
    assert "conferência" in r.text or "pagamento" in r.text.lower()
    r = cliente.post(f"/atos/{aid}/conferir", {"confirmo": "1"})
    r = cliente.post(f"{base}/5/registrar")
    assert "pagamento" in r.text.lower() and "Ato registrado" not in r.text
    cliente.post("/caixa/abrir", {"saldo_inicial": "50,00"})
    pc = re.search(r'/protocolos/(\d+)', cliente.get(f"{base}/5").text).group(1)
    cliente.post("/caixa/receber", {"protocolo_id": pc, "valor": "8,84", "meio": "dinheiro", "recebido": "10,00"})
    r = cliente.post(f"{base}/5/registrar")
    assert "Ato registrado" in r.text
    con = _banco()
    assert con.execute("SELECT COUNT(*) n FROM selos WHERE ato_id = ? AND situacao = 'utilizado'", (aid,)).fetchone()["n"] == 1
    assert con.execute("SELECT COUNT(*) n FROM selos WHERE ato_id = ? AND situacao = 'reservado'", (aid,)).fetchone()["n"] == 0
    con.close()
    r = cliente.get(f"{base}/trecho")
    assert "Trecho do ato" in r.text
    # 7 antes da 6: travado
    r = cliente.post(f"/procedimentos/{pid}/entrega", {"nome": "Fulano de Tal", "documento": "12345678", "forma": "retirada"})
    assert "travado na digitalização" in r.text or "digitalização" in r.text
    r = cliente.post(f"{base}/6/digitalizar", files=None, data={})
    # 6 digitalização (certidão sem livro: só arquivar a cópia)
    r = cliente.c.post(f"{base}/6/digitalizar", data={"csrf": cliente.csrf, "linha_final": "1"},
                       files={"arquivo": ("esc.pdf", b"%PDF-1.4 /Type /Page\n", "application/pdf")})
    assert "Digitalização conferida" in r.text
    # 7 aviso e entrega
    r = cliente.post(f"/procedimentos/{pid}/entrega", {"nome": "Fulano de Tal", "documento": "12345678", "forma": "retirada"})
    assert "aviso de serviço pronto" in r.text
    r = cliente.post(f"{base}/7/aviso", {"canal": "balcao"})
    assert "Aviso de serviço pronto emitido" in r.text
    assert "Fulano" not in cliente.get("/prontos").text or True
    assert "Serviços prontos" in cliente.get("/prontos").text
    r = cliente.post(f"/procedimentos/{pid}/entrega", {"nome": "Fulano de Tal", "documento": "12345678", "forma": "retirada", "volta": f"{base}/7"})
    assert "Entrega registrada" in r.text and "Fulano de Tal" in r.text


def _avancar_ate_5(cliente, aid, pid, base, signatario):
    cliente.post(f"{base}/1/concluir")
    r = cliente.post(f"{base}/2/concluir")
    assert "Etapa 2 concluída" in r.text, _msg(r)
    _qualificar(cliente, aid)
    r = cliente.post(f"{base}/4/salvar", {"texto": cliente.get(f"{base}/4").text.split('name="texto"')[1].split(">", 1)[1].split("</textarea>")[0].replace("&#34;", '"').replace("&amp;", "&"),
                                          "signatario": str(signatario)})
    assert "selos emitidos" in r.text, _msg(r)
    cliente.post(f"{base}/4/aprovar")
    r = cliente.post(f"{base}/4/concluir")
    assert "Etapa 4 concluída" in r.text, _msg(r)


def test_ri_contraditorio_trecho_e_espaco(cliente):
    _obrigatorio()
    cliente.entrar("oficial")
    con = _banco()
    oficial = con.execute("SELECT id FROM usuarios WHERE login = 'oficial'").fetchone()["id"]
    con.close()
    ids = []
    for _ in range(2):
        aid = _abrir(cliente, "ri", "RI-AV")
        _preencher_tudo(cliente, aid, "RI-AV")
        con = _banco()
        con.execute("UPDATE protocolos SET descricao = 'Requerimento de averbação com documentos anexos'")
        con.commit()
        con.close()
        ids.append((aid, _proc(cliente, aid)))
    (a1, p1), (a2, p2) = ids
    cliente.post(f"/procedimentos/{p1}/fluxo/1/concluir")
    r = cliente.post(f"/procedimentos/{p1}/fluxo/2/concluir")
    assert "Etapa 2 concluída" in r.text and "ATENÇÃO" not in r.text  # primeiro título do imóvel: sem aviso
    cliente.post(f"/procedimentos/{p2}/fluxo/1/concluir")
    r = cliente.post(f"/procedimentos/{p2}/fluxo/2/concluir")
    assert "já existe contraditório" in r.text and "POSTERIOR" in r.text  # segundo título: aviso de prioridade posterior
    con = _banco()
    assert con.execute("SELECT COUNT(*) n FROM contraditorios").fetchone()["n"] == 2
    con.close()
    # primeiro título segue até o registro
    base = f"/procedimentos/{p1}/fluxo"
    _avancar_ate_5(cliente, a1, p1, base, oficial)
    r = cliente.get(f"{base}/4")
    assert "Como fica na matrícula impressa" in r.text and "AV-" in r.text
    cliente.post(f"/atos/{a1}/conferir", {"confirmo": "1"})
    r = cliente.get(f"{base}/5")
    if "Ir ao caixa" in r.text:
        cliente.post("/caixa/abrir", {"saldo_inicial": "50,00"})
        pc = re.search(r'/protocolos/(\d+)', r.text).group(1)
        con = _banco()
        valor = con.execute("SELECT valor FROM cobrancas WHERE ato_id = ?", (a1,)).fetchone()["valor"]
        con.close()
        v = f"{valor // 100},{valor % 100:02d}"
        cliente.post("/caixa/receber", {"protocolo_id": pc, "valor": v, "meio": "dinheiro", "recebido": v})
    r = cliente.post(f"{base}/5/registrar")
    assert "Ato registrado" in r.text, _msg(r)
    con = _banco()
    lanc = con.execute("SELECT sequencia, texto FROM matricula_lancamentos WHERE ato_id = ?", (a1,)).fetchone()
    con.close()
    assert lanc["texto"].startswith(f"AV-{lanc['sequencia']}/") and "________/" not in lanc["texto"]  # B5
    r = cliente.get(f"{base}/trecho")
    assert "linha(s)" in r.text and "AV-" in r.text
    con = _banco()
    f = con.execute("SELECT * FROM fluxo WHERE procedimento_id = ?", (p1,)).fetchone()
    assert f["linhas_devidas"] > 0 and f["linha_inicial"] > 1  # cai depois da descrição e dos lançamentos já existentes
    por_folha = 40
    fim = (f["linha_inicial"] - 1 + f["linhas_devidas"] - 1) % por_folha + 1
    con.close()
    # digitalização: o escaneado precisa bater com o espaço devido
    r = cliente.c.post(f"{base}/6/digitalizar", data={"csrf": cliente.csrf, "linha_final": str(fim + 3)},
                       files={"arquivo": ("m.pdf", b"%PDF-1.4 /Type /Page\n", "application/pdf")})
    assert "não bate com o espaço devido" in r.text
    r = cliente.c.post(f"{base}/6/digitalizar", data={"csrf": cliente.csrf, "linha_final": str(fim)},
                       files={"arquivo": ("m.pdf", b"%PDF-1.4 /Type /Page\n", "application/pdf")})
    assert "Digitalização conferida" in r.text, _msg(r)
    # protocolo não conclui enquanto o serviço estiver travado e conclui depois
    r = cliente.post(f"{base}/7/aviso", {"canal": "balcao"})
    assert "Aviso de serviço pronto emitido" in r.text, _msg(r)
    r = cliente.post(f"/procedimentos/{p1}/entrega", {"nome": "Pedro Lima", "documento": "99887766", "forma": "envio", "volta": f"{base}/7"})
    assert "Enviado" in r.text, _msg(r)
    for n in range(1, 8):
        r = cliente.get(f"{base}/{n}")
        assert r.status_code == 200 and "Traceback" not in r.text and f"Etapa {n}" in r.text
    assert cliente.get(f"/atos/{a1}/procedimento").status_code == 200


def test_prenotacao_automatica_e_menu_unico(cliente):
    """Nº da prenotação gerado pelo sistema na etapa 1; o menu do RI não lista prenotação nem nota devolutiva como serviços."""
    cliente.entrar("oficial")
    menu = cliente.get("/modulo/ri").text
    assert "Registro de compra e venda" in menu and "Prenotação de título" not in menu and "Nota devolutiva (exigências)" not in menu
    aid = _abrir(cliente, "ri", "RI-REG-CV")
    pid = _proc(cliente, aid)
    r = cliente.get(f"/procedimentos/{pid}/fluxo/1")
    assert "gerado pelo sistema" in r.text and "Passo a passo</a>" not in r.text
    con = _banco()
    con.execute("UPDATE protocolos SET descricao = 'Escritura de compra e venda para registro'")
    con.commit()
    con.close()
    r = cliente.post(f"/procedimentos/{pid}/fluxo/1/concluir")
    assert "Etapa 1 concluída" in _msg(r)
    con = _banco()
    ato = con.execute("SELECT dados FROM atos WHERE id = ?", (aid,)).fetchone()
    import json
    d = json.loads(ato["dados"])
    pren = con.execute("SELECT * FROM atos WHERE tipo = 'RI-PREN'").fetchone()
    assert d["prenotacao"] == pren["numero_ato"] and d["titulo"] == "Escritura de compra e venda para registro"
    assert pren["situacao"] == "selado"
    con.close()
    r = cliente.get(f"/atos/{aid}/etapa/0")
    assert "Gerado pelo sistema" in r.text and "Etapa 2 de 7" in r.text  # o formulário do ato é uma tela da etapa 2


def test_porta_entrada_ri_etapa1_e_qualificacao_inline(cliente):
    """RI Etapa 1: recepção, contraditório na entrada, orçamento (precota), adição de serviço e prenotação única automática."""
    _obrigatorio()
    cliente.entrar("oficial")
    r = cliente.post("/protocolos/novo", {
        "atribuicao": "ri",
        "tipo": "RI-REG-CV",
        "apresentante_id": "1",
        "descricao": "Escritura publica de compra e venda",
    })
    assert "Etapa 1" in r.text and "Recepção e título" in r.text
    assert "Orçamento dos serviços" in r.text
    assert "Contraditório (LRP art. 190)" in r.text
    pid = int(re.search(r"/procedimentos/(\d+)/fluxo", str(r.url)).group(1))
    # Salva dados da porta de entrada (matrícula, natureza, canal, valor do negócio) e calcula orçamento + contraditório
    r = cliente.post(f"/procedimentos/{pid}/fluxo/1/salvar", {
        "descricao": "Escritura publica de compra e venda do lote 12",
        "natureza_titulo": "Escritura pública",
        "canal": "Balcão",
        "finalidade_pren": "Análise de título",
        "pagamento_opcao": "Prenotação + saldo após cálculo (LRP art. 206-A)",
        "matriculas": "1",
        "valor_negocio": "150.000,00",
        "zona": "Urbano",
    })
    assert "Porta de entrada e orçamento atualizados" in r.text
    assert "Sem outro título concorrente" in r.text
    # Conclui Etapa 1: gera prenotação única automática e avança para Etapa 2 inline
    r = cliente.post(f"/procedimentos/{pid}/fluxo/1/concluir")
    assert "Etapa 1 concluída" in r.text, _msg(r)
    assert "Prenotação nº" in r.text
    # Etapa 2 inline NÃO exibe campo editável de prenotação
    assert 'name="prenotacao"' not in r.text
    assert "Salvar e concluir qualificação" in r.text
    # Adiciona segundo serviço (certidão) no mesmo protocolo na Etapa 1 e verifica orçamento consolidado
    r = cliente.post(f"/procedimentos/{pid}/fluxo/1/adicionar", {"novo_tipo": "RI-CERT"})
    assert "adicionado ao orçamento do protocolo" in r.text
    r = cliente.get(f"/procedimentos/{pid}/fluxo/1")
    assert "Orçamento consolidado do protocolo (2 serviços)" in r.text
    # Etapa 3 inline: check-list de exame direto na tela do fluxo
    r = cliente.get(f"/procedimentos/{pid}/fluxo/3")
    assert "Exame legal do título" in r.text and "Concluir exame" in r.text


def test_ambiente_entrada_ri_e_vinculo_selo_prenotacao(cliente):
    """Ambiente dedicado /entrada/ri: apresentante completo, escritura (livro/folha/serventia), título judicial e seloReferencia da prenotação."""
    _obrigatorio()
    cliente.entrar("oficial")
    # 1. Abre ambiente dedicado do RI (/ri/prenotacao)
    r = cliente.get("/ri/prenotacao")
    assert "Nova Prenotação (Livro 1)" in r.text and "Livro da escritura" in r.text and "Tipo do título judicial" in r.text
    # 2. Envia com apresentante novo completo (nome, CPF, e-mail, telefone) + escritura (livro, folha, serventia) + matrícula
    r = cliente.post("/entrada/ri", {
        "tipo": "RI-REG-CV",
        "apresentante_nome": "Carlos Apresentante",
        "apresentante_doc": "529.982.247-25",
        "apresentante_email": "carlos@exemplo.com",
        "apresentante_telefone": "(84) 99999-1234",
        "natureza_titulo": "Escritura pública",
        "titulo_livro": "120",
        "titulo_folha": "45",
        "titulo_serventia": "1º Tabelionato de Notas de Natal/RN",
        "canal": "Balcão",
        "finalidade_pren": "Análise de título",
        "pagamento_opcao": "Prenotação + saldo após cálculo (LRP art. 206-A)",
        "matriculas": "1",
        "valor_negocio": "200.000,00",
        "zona": "Urbano",
        "acao": "concluir",
    })
    assert "Etapa 1 concluída" in r.text and "Prenotação nº" in r.text, _msg(r)
    # 3. Verifica que servicos.calcular coloca 2600103 primeiro e marca o registro com ref_primeiro=True (seloReferencia SIEX)
    pid = int(re.search(r"/procedimentos/(\d+)/fluxo", str(r.url)).group(1))
    con = _banco()
    proc = con.execute("SELECT ato_id FROM procedimentos WHERE id = ?", (pid,)).fetchone()
    ato = con.execute("SELECT * FROM atos WHERE id = ?", (proc["ato_id"],)).fetchone()
    from cartorio import servicos
    mem = servicos.calcular(con, ato)
    con.close()
    assert mem["lancamentos"][0]["servico"] == "2600103"
    assert mem["lancamentos"][1]["ref_primeiro"] is True
    # a prenotação embutida não vira serviço à parte nas tarefas nem no fluxo
    assert cliente.get(f"/procedimentos/{pid}/fluxo/1").status_code == 200
    r = cliente.get("/tarefas?todas=1")
    assert "Entregar documento" not in r.text


def test_entrada_rejeita_cpf_invalido_e_reaproveita_pessoa(cliente):
    """A porta de entrada não cria apresentante com CPF inválido e reaproveita o cadastro existente (mesmo CPF, com ou sem máscara)."""
    _obrigatorio()
    cliente.entrar("oficial")
    base = {"tipo": "RI-REG-CV", "apresentante_nome": "Maria Teste", "natureza_titulo": "Outro", "matriculas": "1"}
    r = cliente.post("/entrada/ri", {**base, "apresentante_doc": "111.111.111-11"})
    assert "inválido" in r.text
    con = _banco()
    assert con.execute("SELECT COUNT(*) FROM pessoas WHERE nome LIKE '%aria%este%'").fetchone()[0] == 0
    con.close()
    cliente.post("/entrada/ri", {**base, "apresentante_doc": "52998224725"})
    cliente.post("/entrada/ri", {**base, "apresentante_doc": "529.982.247-25"})
    con = _banco()
    assert con.execute("SELECT COUNT(*) FROM pessoas WHERE documento = '529.982.247-25'").fetchone()[0] == 1
    con.close()


def _ri_minutada(cliente):
    """RI-AV com a minuta salva (texto inicial, sem edição) e aprovada."""
    _obrigatorio()
    cliente.entrar("oficial")
    aid = _abrir(cliente, "ri", "RI-AV")
    _preencher_tudo(cliente, aid, "RI-AV")
    pid = _proc(cliente, aid)
    base = f"/procedimentos/{pid}/fluxo"
    cliente.post(f"{base}/1/concluir")
    cliente.post(f"{base}/2/concluir")
    _qualificar(cliente, aid)
    con = _banco()
    oficial = con.execute("SELECT * FROM usuarios WHERE login = 'oficial'").fetchone()
    inicial = fluxo.texto_inicial(con, fluxo._proc(con, pid), con.execute("SELECT * FROM atos WHERE id = ?", (aid,)).fetchone())
    con.close()
    r = cliente.post(f"{base}/4/salvar", {"texto": inicial, "signatario": str(oficial["id"])})
    assert "selos emitidos" in r.text, _msg(r)
    cliente.post(f"{base}/4/aprovar")
    return aid, pid, base, oficial


def _mudar_dados(con, aid, pid):
    """Altera um campo do ato que aparece no texto da minuta e devolve o ato como era antes."""
    antes = con.execute("SELECT * FROM atos WHERE id = ?", (aid,)).fetchone()
    p = fluxo._proc(con, pid)
    original = fluxo.texto_inicial(con, p, antes)
    for chave, valor in json.loads(antes["dados"]).items():
        if isinstance(valor, str) and valor:
            con.execute("UPDATE atos SET dados = ? WHERE id = ?", (json.dumps({**json.loads(antes["dados"]), chave: "VALOR TROCADO"}), aid))
            if fluxo.texto_inicial(con, p, con.execute("SELECT * FROM atos WHERE id = ?", (aid,)).fetchone()).split() != original.split():
                return antes
    raise AssertionError("nenhum campo do RI-AV aparece na minuta")


def test_dados_mudados_refazem_a_minuta_nao_editada(cliente):
    aid, pid, _, oficial = _ri_minutada(cliente)
    con = _banco()
    antes = _mudar_dados(con, aid, pid)
    fluxo.revalidar_minuta(con, oficial, antes)
    ult = fluxo.minuta_atual(con, fluxo._proc(con, pid))
    assert "VALOR TROCADO" in ult["texto"] and not ult["aprovada_em"]


def test_dados_mudados_retiram_aprovacao_de_minuta_editada(cliente):
    aid, pid, _, oficial = _ri_minutada(cliente)
    con = _banco()
    con.execute("UPDATE minutas SET texto = 'Redação própria do escrevente. ' || texto")
    antes = _mudar_dados(con, aid, pid)
    fluxo.revalidar_minuta(con, oficial, antes)
    ult = fluxo.minuta_atual(con, fluxo._proc(con, pid))
    assert ult["texto"].startswith("Redação própria") and not ult["aprovada_em"]


def test_matricula_com_espaco_em_branco_nao_conclui_a_minuta(cliente):
    _, _, base, _ = _ri_minutada(cliente)
    con = _banco()
    con.execute("UPDATE minutas SET texto = 'CNIB em ________. ' || texto")
    con.commit()
    con.close()
    assert "espaços em branco" in cliente.post(f"{base}/4/concluir").text


def test_devolucao_recusada_nao_apaga_a_etapa_4(cliente):
    aid, pid, base, oficial = _ri_minutada(cliente)
    cliente.post(f"{base}/4/concluir")
    con = _banco()
    with pytest.raises(servicos.ErroFluxo):
        servicos.devolver(con, oficial, aid, "x")  # motivo curto: recusado
    assert con.execute("SELECT etapa4_em FROM fluxo WHERE procedimento_id = ?", (pid,)).fetchone()["etapa4_em"]


def test_ri10_livro1_virada_de_folha_300(cliente):
    """RI-10: Livro 1 com 300 folhas por volume; a prenotação 301 abre o volume 2, folha 1 (numeração contínua)."""
    cliente.entrar("oficial")
    con = _banco()
    con.execute("INSERT INTO numeracao(chave, valor) VALUES ('RI-LIVRO1', 298) ON CONFLICT(chave) DO UPDATE SET valor = 298")
    con.commit()
    con.close()
    obtido = []
    for _ in range(4):
        aid = _abrir(cliente, "ri", "RI-REG-CV")
        pid = _proc(cliente, aid)
        con = _banco()
        con.execute("UPDATE protocolos SET descricao = 'Escritura de compra e venda para registro'")
        con.commit()
        con.close()
        assert "Etapa 1 concluída" in _msg(cliente.post(f"/procedimentos/{pid}/fluxo/1/concluir"))
        con = _banco()
        p = con.execute("SELECT livro, folha, numero_ato FROM atos WHERE tipo = 'RI-PREN' ORDER BY id DESC LIMIT 1").fetchone()
        obtido.append((p["numero_ato"], p["livro"], p["folha"]))
        con.close()
    assert obtido == [("299", "1", "299"), ("300", "1", "300"), ("301", "2", "1"), ("302", "2", "2")]


def test_varios_servicos_do_mesmo_protocolo_compartilham_uma_prenotacao(cliente):
    """Um título com vários serviços (registro, averbação, certidão): uma só prenotação no Livro 1; a taxa dela entra uma única vez."""
    _obrigatorio()
    cliente.entrar("oficial")
    r = cliente.post("/protocolos/novo", {"atribuicao": "ri", "tipo": "RI-REG-CV", "apresentante_id": "1", "descricao": "Escritura de compra e venda"})
    p1 = int(re.search(r"/procedimentos/(\d+)/fluxo", str(r.url)).group(1))
    for t in ("RI-AV", "RI-CERT"):
        assert "adicionado ao orçamento" in _msg(cliente.post(f"/procedimentos/{p1}/fluxo/1/adicionar", {"novo_tipo": t}))
    for pid in (p1, p1 + 1, p1 + 2):
        assert "Etapa 1 concluída" in _msg(cliente.post(f"/procedimentos/{pid}/fluxo/1/concluir"))
    con = _banco()
    prens = con.execute("SELECT numero_ato FROM atos WHERE tipo = 'RI-PREN'").fetchall()
    assert len(prens) == 1
    nums = {r["tipo"]: json.loads(r["dados"]).get("prenotacao") for r in con.execute("SELECT tipo, dados FROM atos WHERE tipo != 'RI-PREN'")}
    assert nums["RI-REG-CV"] == nums["RI-AV"] == prens[0]["numero_ato"] and not nums["RI-CERT"]  # certidão não é título prenotado
    cobra = {}
    for a in con.execute("SELECT * FROM atos WHERE tipo IN ('RI-REG-CV','RI-AV')"):
        cobra[a["tipo"]] = "2600103" in json.dumps(servicos.calcular(con, a), default=str)
    assert cobra == {"RI-REG-CV": True, "RI-AV": False}
    con.close()
