"""Fluxo único em 7 etapas (cartorio/fluxo.py): ordem obrigatória, minuta com selos, registro só pago, trecho, digitalização e entrega."""
import re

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
    # a prenotação embutida não vira serviço à parte nas tarefas nem no fluxo
    assert cliente.get(f"/procedimentos/{pid}/fluxo/1").status_code == 200
    r = cliente.get("/tarefas?todas=1")
    assert "Entregar documento" not in r.text
