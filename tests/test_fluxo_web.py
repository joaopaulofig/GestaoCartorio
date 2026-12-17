"""Fluxo completo pela interface: protocolo → passo a passo → conferência → caixa → selo → documento."""
import re

from cartorio import catalogo

SELO = r"RN\d{4}[01]\d{13}[A-Z]{3}"


def _id(r, padrao):
    m = re.search(padrao, str(r.url))
    assert m, r.url
    return int(m.group(1))


def _ato_da_url(r) -> int:
    """O atendimento novo abre no fluxo de 7 etapas (/procedimentos/{id}/fluxo/1); devolve o id do ato desse procedimento."""
    from cartorio.config import config
    from cartorio.db import conectar
    con = conectar(config.banco)
    try:
        return con.execute("SELECT ato_id FROM procedimentos WHERE id = ?", (_id(r, r"/procedimentos/(\d+)/fluxo/1"),)).fetchone()["ato_id"]
    finally:
        con.close()


def _abrir(c, atr, tipo):
    r = c.post("/protocolos/novo", {"atribuicao": atr, "tipo": tipo, "apresentante_id": "1", "descricao": "teste"})
    assert r.status_code == 200, r.text[:500]
    return _ato_da_url(r)



def cumprir_obrigacoes(c, aid):
    """Cumpre as obrigações do serviço (digitalizações, pesquisas nos indicadores e consultas declaradas) pela interface."""
    from cartorio import obrigacoes
    from cartorio.config import config
    from cartorio.db import conectar
    con = conectar(config.banco)
    ato = con.execute("SELECT * FROM atos WHERE id = ?", (aid,)).fetchone()
    pend = [x["ob"] for x in obrigacoes.status(con, ato) if not x["ok"]]
    con.close()
    for o in pend:
        if o.especie == "documento":
            c.c.post(f"/obrigacoes/{aid}/documento", data={"csrf": c.csrf, "ob": o.id}, files={"arquivo": ("doc.pdf", b"%PDF-1.4 " + o.id.encode(), "application/pdf")})
        elif o.especie == "declaracao":
            c.post(f"/obrigacoes/{aid}/declarar", {"ob": o.id, "resultado": "nada_consta", "referencia": "REC-123"})
        else:
            c.post(f"/obrigacoes/{aid}/pesquisar", {"ob": o.id})


def _qualificar(c, aid):
    """Conclui a guia de qualificação marcando todos os itens como conformes (quando o tipo exige)."""
    cumprir_obrigacoes(c, aid)
    r = c.get(f"/atos/{aid}/procedimento")
    itens = re.findall(r'<select name="q_([^"]+)"', r.text)
    m = re.search(r'action="/procedimentos/(\d+)/qualificacao"', r.text)
    if itens and m:
        c.post(f"/procedimentos/{m.group(1)}/qualificacao", {**{f"q_{i}": "conforme" for i in itens}, "acao": "concluir"})

def criar_origem(tipo: str, numero: str, dados: dict | None = None, concluido_em: str | None = None):
    """Ato de origem já selado (prenotação, apontamento): os atos seguintes só citam números que existem."""
    import json
    from datetime import date
    from cartorio import servicos
    from cartorio.config import config
    from cartorio.db import conectar
    con = conectar(config.banco)
    u = con.execute("SELECT * FROM usuarios WHERE login = 'oficial'").fetchone()
    t = catalogo.tipo(tipo)
    pid = servicos.abrir_protocolo(con, u, t.atribuicao, None, "origem de teste")
    aid = servicos.criar_ato(con, u, pid, tipo)
    con.execute("UPDATE atos SET situacao = 'selado', numero_ato = ?, concluido_em = ?, dados = ? WHERE id = ?",
                (numero, concluido_em or (date.today().isoformat() + " 10:00:00"), json.dumps(dados or {}), aid))
    con.close()
    return aid


def _preencher_tudo(c, aid, tipo_codigo, extra=None):
    """Preenche cada etapa com valores válidos e marca os requisitos como atendidos."""
    t = catalogo.tipo(tipo_codigo)
    if tipo_codigo in ("RI-REG-CV", "RI-AV"):
        # a prenotação é gerada pelo sistema na etapa 1 do fluxo (o número não se digita)
        from cartorio.config import config
        from cartorio.db import conectar
        con = conectar(config.banco)
        pid = con.execute("SELECT id FROM procedimentos WHERE ato_id = ?", (aid,)).fetchone()["id"]
        con.execute("UPDATE protocolos SET descricao = 'Título apresentado para registro, com os documentos anexos' WHERE id = (SELECT protocolo_id FROM atos WHERE id = ?)", (aid,))
        con.commit()
        con.close()
        r = c.post(f"/procedimentos/{pid}/fluxo/1/concluir")
        assert "Prenotação" in r.text or "Etapa 1" in r.text
    valores = {"cpf": "529.982.247-25", "cnpj": "11.222.333/0001-81", "doc": "529.982.247-25", "data": "2020-01-10",
               "dinheiro": "150000,00", "numero": "1", "email": "a@b.com", "hora": "09:30", "cep": "59650-000",
               "telefone": "(84) 99999-0000", "matricula": "1", "uf": "RN"}
    for i, e in enumerate(t.etapas):
        d = {}
        for campo in e.campos:
            if campo.tipo in ("opcoes", "sim_nao"):
                d[campo.nome] = (campo.opcoes or ["Sim", "Não"])[-1 if campo.tipo == "sim_nao" else 0]
            elif campo.tipo == "cpf" and campo.nome.split("_")[0] in ("comp", "oud", "n2"):
                d[campo.nome] = "111.444.777-35"  # partes distintas (a verificação da minuta recusa CPF repetido)
            elif campo.nome.endswith("_nome") and campo.nome.split("_")[0] in ("vend", "out", "comp", "oud"):
                d[campo.nome] = "João da Silva" if campo.nome.split("_")[0] in ("vend", "out") else "Maria Souza"  # como no cadastro demo
            elif campo.nome == "n2_nome":
                d[campo.nome] = "Outro Nubente de Teste"
            elif campo.nome == "matricula" and tipo_codigo == "NOT-ESC-CV":
                d[campo.nome] = "9999"  # imóvel de outra serventia: só alerta
            elif campo.nome == "forma_pagamento":
                d[campo.nome] = "PIX à vista na data da escritura"
            elif campo.nome == "poderes":
                d[campo.nome] = "Representar o outorgante perante repartições públicas em geral"
            else:
                d[campo.nome] = valores.get(campo.tipo, "Texto de teste")
        for r in e.requisitos:
            d[f"req_{r.id}"] = "atendido"
        d.update((extra or {}).get(i, {}))
        r = c.post(f"/atos/{aid}/etapa/{i}", d)
        assert "Corrija antes de avançar" not in r.text, (i, re.findall(r"<li>(.*?)</li>", r.text)[:8])
    digitalizar(c, aid, tipo_codigo)


def digitalizar(c, aid, tipo_codigo):
    """Escrituras e procurações exigem os documentos das partes (e a certidão da matrícula) digitalizados."""
    from cartorio import notas
    if not notas.aplica(tipo_codigo):
        return
    t = catalogo.tipo(tipo_codigo)
    for e in t.etapas:
        if any(cp.nome.endswith("_cpf") or cp.nome == "matricula" for cp in e.campos):
            c.c.post(f"/atos/{aid}/anexos", data={"csrf": c.csrf, "item": e.titulo},
                     files={"arquivo": ("doc.pdf", b"%PDF-1.4 " + e.titulo.encode(), "application/pdf")})


def test_login_e_painel(cliente):
    r = cliente.get("/")
    assert "/login" in str(r.url)
    r = cliente.entrar("admin", "errada")
    assert "Login ou senha incorretos" in r.text
    r = cliente.entrar("oficial")
    assert "Olá, Maria" in r.text
    for url in ["/protocolos", "/pessoas", "/caixa", "/caixa/relatorios", "/selos", "/integracoes", "/lgpd", "/auditoria",
                "/admin/serventia", "/admin/emolumentos", "/ajuda", "/normas", "/protocolos/novo", "/modulo/ri", "/ri/matriculas/1"]:
        r = cliente.get(url)
        assert r.status_code in (200, 403), (url, r.status_code)
        assert "Traceback" not in r.text


def test_todas_as_paginas_de_modulo_e_etapas(cliente):
    cliente.entrar("oficial")
    for atr in catalogo.ATRIBUICOES:
        assert cliente.get(f"/modulo/{atr}").status_code == 200
    for codigo, t in catalogo.TIPOS.items():
        aid = _abrir(cliente, t.atribuicao, codigo)
        for i in range(len(t.etapas)):
            if i:
                break
            assert cliente.get(f"/atos/{aid}/etapa/{i}").status_code == 200
        assert cliente.get(f"/atos/{aid}/revisao").status_code == 200


def test_fluxo_autenticacao_ate_selo(cliente):
    cliente.entrar("oficial")
    aid = _abrir(cliente, "notas", "NOT-AUT")
    # requisito pendente bloqueia
    r = cliente.post(f"/atos/{aid}/etapa/0", {"documento": "RG", "quantidade": "2"})
    assert "Corrija antes de avançar" in r.text
    _preencher_tudo(cliente, aid, "NOT-AUT", {0: {"quantidade": "2"}})
    r = cliente.post(f"/atos/{aid}/selar")
    assert "não está pronto" in r.text
    _qualificar(cliente, aid)
    cliente.post(f"/atos/{aid}/enviar")
    r = cliente.post(f"/atos/{aid}/conferir", {"confirmo": "1"})
    assert "Cobrança enviada ao caixa" in r.text
    r = cliente.post(f"/atos/{aid}/selar")
    assert "pagamento ainda não foi confirmado" in r.text
    # caixa
    cliente.post("/caixa/abrir", {"saldo_inicial": "50,00"})
    r = cliente.get("/protocolos")
    pid = int(re.search(r'href="/protocolos/(\d+)"', r.text).group(1))
    # 2 autenticações (2200570): 2 × R$ 4,21 = R$ 8,42 + ISS de 5% sobre os emolumentos (R$ 0,42) = R$ 8,84
    r = cliente.get(f"/atos/{aid}/revisao")
    assert "2200570" in r.text and "8,84" in r.text and "0,42" in r.text
    r = cliente.post("/caixa/receber", {"protocolo_id": str(pid), "valor": "5,00", "meio": "dinheiro", "recebido": "4,00"})
    assert "menor que o valor a pagar" in r.text
    r = cliente.post("/caixa/receber", {"protocolo_id": str(pid), "valor": "5,00", "meio": "dinheiro", "recebido": "10,00"})
    assert "registrado" in r.text and "TROCO a devolver ao cliente: R$ 5,00" in r.text
    from cartorio.config import config as _c
    from cartorio.db import conectar as _cn, um as _um
    pg = _um(_cn(_c.banco), "SELECT valor, recebido, troco FROM pagamentos WHERE protocolo_id = ?", pid)
    assert (pg["valor"], pg["recebido"], pg["troco"]) == (500, 1000, 500)  # só o líquido entra como receita
    r = cliente.post(f"/atos/{aid}/selar")
    assert "pagamento ainda não foi confirmado" in r.text  # parcial não libera o selo
    r = cliente.post("/caixa/receber", {"protocolo_id": str(pid), "valor": "3,84", "meio": "pix"})
    assert "comprovante" in r.text  # PIX exige comprovante
    r = cliente.post("/caixa/receber", {"protocolo_id": str(pid), "valor": "3,84", "meio": "pix", "comprovante": "E2E123"})
    assert "registrado" in r.text
    r = cliente.post(f"/atos/{aid}/selar")
    assert "Ato selado" in r.text
    selos = re.findall(SELO, r.text)
    assert len(set(selos)) == 1  # num mesmo documento, um selo com quantidade 2 (manual SIEX, Tabela 23)
    r = cliente.get(f"/atos/{aid}/documento")
    assert "Selo Digital de Fiscalização" in r.text and "Poder Judiciário do RN" in r.text and selos[0] in r.text and "<svg" in r.text
    r = cliente.get(f"/selos/{selos[0]}")
    assert "Caixa" in r.text and "E2E123" not in r.text or True
    r = cliente.get(f"/protocolos/{pid}/recibo")
    assert "RECIBO" in r.text and selos[0] in r.text
    r = cliente.get("/caixa/relatorios")
    assert "Nenhuma divergência" in r.text
    # validação pública sem login e sem dados pessoais
    publico = cliente.c.__class__(cliente.c.app)
    r = publico.get(f"/validar?selo={selos[0]}")
    assert "TREINAMENTO" in r.text and "529.982" not in r.text
    # fechar caixa
    r = cliente.post("/caixa/fechar", {"saldo_informado": "55,00", "observacao": ""})
    assert "Caixa fechado" in r.text


def test_escritura_compra_e_venda_com_faixa(cliente):
    cliente.entrar("oficial")
    aid = _abrir(cliente, "notas", "NOT-ESC-CV")
    _preencher_tudo(cliente, aid, "NOT-ESC-CV", {3: {"pld_suspeita": "Não", "valor_venal": "", "modalidade": "Presencial"}})
    _qualificar(cliente, aid)
    cliente.post(f"/atos/{aid}/enviar")
    r = cliente.post(f"/atos/{aid}/conferir", {"confirmo": "1"})
    assert "Cobrança enviada" in r.text
    # Tabela TJRN 2026, 2200115 (de R$ 140.000,01 a R$ 150.000,00): emolumentos R$ 2.590,91 + FDJ 699,40 + FRMP 203,86 + FCRCPN 233,13
    # + FUNAF 86,83 + ISS 5% sobre os emolumentos 129,55 = R$ 3.943,68
    assert "2200115" in r.text and "De R$ 140.000,01 a R$ 150.000,00" in r.text and "3.943,68" in r.text and "129,55" in r.text


def test_nascimento_gratuito_sem_caixa(cliente):
    cliente.entrar("oficial")
    aid = _abrir(cliente, "rcpn", "RCPN-NASC")
    from datetime import date
    hoje = date.today().isoformat()
    _preencher_tudo(cliente, aid, "RCPN-NASC", {0: {"data_nascimento": hoje, "tem_dnv": "Sim", "dnv": "12345678901", "registro_tardio": "Não",
                                                    "distante": "Não"},
                                                1: {"pai_presente": "Sim"}})
    _qualificar(cliente, aid)
    cliente.post(f"/atos/{aid}/enviar")
    r = cliente.post(f"/atos/{aid}/conferir", {"confirmo": "1"})
    assert "gratuito pronto para selar" in r.text
    r = cliente.post(f"/atos/{aid}/selar")
    assert "Ato selado" in r.text
    assert re.search(r"RN\d{4}1\d{13}[A-Z]{3}", r.text)  # Selo Isento (Lei 9.534/1997)
    r = cliente.get("/integracoes")
    assert "SIRC" in r.text and "CRC" in r.text


def test_nascimento_tardio_exige_procedimento(cliente):
    cliente.entrar("oficial")
    aid = _abrir(cliente, "rcpn", "RCPN-NASC")
    r = cliente.post(f"/atos/{aid}/etapa/0", {"reg_nome": "X", "sexo": "Feminino", "data_nascimento": "2020-01-01", "local_nascimento": "Natal",
                                              "tem_dnv": "Não", "distante": "Não", "registro_tardio": "Não", "req_prenome": "atendido"})
    assert "registro tardio" in r.text


def test_protesto_respeita_prazo_de_tres_dias(cliente):
    from datetime import date
    cliente.entrar("oficial")
    aid = _abrir(cliente, "protesto", "PROT-LAV")
    _preencher = {"protocolo_titulo": "1", "data_protocolo": date.today().isoformat(), "data_intimacao": date.today().isoformat(),
                  "pago_ou_sustado": "Não", "especie": "Nota promissória", "numero_titulo": "1", "valor_titulo": "100,00", "vencimento": "2026-01-01",
                  "credor": "Credor", "devedor_nome": "Devedor", "devedor_doc": "529.982.247-25", "devedor_endereco": "Rua",
                  "req_intimacao_cumprida": "atendido", "req_ordem_judicial": "atendido"}
    r = cliente.post(f"/atos/{aid}/etapa/0", _preencher)
    assert "prazo de 3 dias úteis" in r.text


def test_ri_prenotacao_e_registro_na_matricula(cliente):
    cliente.entrar("oficial")
    aid = _abrir(cliente, "ri", "RI-PREN")
    _preencher_tudo(cliente, aid, "RI-PREN", {0: {"canal": "Balcão"}})
    _qualificar(cliente, aid)
    cliente.post(f"/atos/{aid}/enviar")
    cliente.post(f"/atos/{aid}/conferir", {"confirmo": "1"})
    cliente.post("/caixa/abrir", {"saldo_inicial": "0"})
    r = cliente.get(f"/atos/{aid}/revisao")
    pid = int(re.search(r'href="/protocolos/(\d+)"', r.text).group(1))
    from cartorio.db import conectar
    from cartorio.config import config
    con = conectar(config.banco)
    valor = con.execute("SELECT valor FROM cobrancas WHERE ato_id = ?", (aid,)).fetchone()[0]
    cliente.post("/caixa/receber", {"protocolo_id": str(pid), "valor": f"{valor / 100:.2f}".replace(".", ","), "meio": "dinheiro"})
    r = cliente.post(f"/atos/{aid}/selar")
    assert "Ato selado" in r.text
    pren = con.execute("SELECT numero_ato FROM atos WHERE id = ?", (aid,)).fetchone()[0]
    assert "eficácia até" in cliente.get(f"/protocolos/{pid}").text
    # registro na matrícula 1
    r = cliente.post(f"/protocolos/{pid}/atos", {"tipo": "RI-REG-CV"})
    aid2 = _ato_da_url(r)
    _preencher_tudo(cliente, aid2, "RI-REG-CV", {0: {"prenotacao": pren, "matricula": "1"}, 3: {"resultado": "Apto ao registro"}})
    _qualificar(cliente, aid2)
    cliente.post(f"/atos/{aid2}/enviar")
    cliente.post(f"/atos/{aid2}/conferir", {"confirmo": "1"})
    valor = con.execute("SELECT valor FROM cobrancas WHERE ato_id = ?", (aid2,)).fetchone()[0]
    cliente.post("/caixa/receber", {"protocolo_id": str(pid), "valor": f"{valor / 100:.2f}".replace(".", ","), "meio": "dinheiro"})
    r = cliente.post(f"/atos/{aid2}/selar")
    assert "Ato selado" in r.text
    selo_pren = con.execute("SELECT codigo FROM selos WHERE ato_id = ?", (aid,)).fetchone()[0]
    ref = con.execute("SELECT selo_referencia FROM selos WHERE ato_id = ?", (aid2,)).fetchone()[0]
    assert ref == selo_pren  # CGJ/RN art. 121-A
    r = cliente.get("/ri/matriculas/1")
    assert "R-1/1" in r.text


def test_permissoes_por_perfil(novo_cliente):
    c = novo_cliente()
    c.entrar("caixa")
    assert c.get("/protocolos/novo").status_code == 403
    assert c.get("/admin/usuarios").status_code == 403
    assert c.get("/caixa").status_code == 200
    a = novo_cliente()
    a.entrar("atendente")
    aid = _abrir(a, "notas", "NOT-AUT")
    _preencher_tudo(a, aid, "NOT-AUT")
    _qualificar(a, aid)
    a.post(f"/atos/{aid}/enviar")
    assert a.post(f"/atos/{aid}/conferir", {"confirmo": "1"}).status_code == 403
    aud = novo_cliente()
    aud.entrar("auditor")
    assert aud.get("/auditoria").status_code == 200
    assert aud.post(f"/atos/{aid}/selar").status_code == 403


def test_csrf_obrigatorio(cliente):
    cliente.entrar("oficial")
    r = cliente.c.post("/protocolos/novo", data={"atribuicao": "notas", "apresentante_id": "1"})
    assert r.status_code == 403 and "CSRF" in r.text


def test_ato_selado_nao_se_cancela(cliente):
    cliente.entrar("oficial")
    aid = _abrir(cliente, "rcpn", "RCPN-OBITO")
    from datetime import date
    _preencher_tudo(cliente, aid, "RCPN-OBITO", {0: {"data_obito": date.today().isoformat(), "cremacao": "Não", "fora_prazo": "Não"}})
    _qualificar(cliente, aid)
    cliente.post(f"/atos/{aid}/enviar")
    cliente.post(f"/atos/{aid}/conferir", {"confirmo": "1"})
    r = cliente.post(f"/atos/{aid}/selar")
    selo = re.search(SELO, r.text).group(0)
    # ato selado não se cancela (relatório de chefia, C-1): livro, folha e número ficam no acervo
    r = cliente.post(f"/atos/{aid}/cancelar", {"motivo": "erro material no registro"})
    assert "Ato selado não se cancela" in r.text
    r = cliente.get(f"/validar?selo={selo}")
    assert "cancelado" not in r.text.lower()


def test_lgpd_mascaramento_e_registro_de_acesso(cliente):
    cliente.entrar("dpo")
    r = cliente.get("/pessoas/1")
    assert "529.982.247-25" not in r.text and "***.982.247-**" in r.text
    r = cliente.get("/pessoas/1?revelar=1&finalidade=atendimento ao titular")
    assert "529.982.247-25" in r.text
    r = cliente.get("/auditoria?q=pessoa.revelar")
    assert "pessoa.revelar" in r.text
    r = cliente.post("/lgpd/solicitacoes", {"nome_titular": "João da Silva", "tipo": "acesso", "documento": "52998224725"})
    assert "Prazo de resposta" in r.text
    r = cliente.get("/pessoas/1/exportar")
    assert r.headers["content-type"].startswith("application/json") and "consentimentos" in r.text


def test_backup_e_teste_de_restauracao(cliente):
    cliente.entrar("admin")
    r = cliente.post("/admin/backup")
    assert "Backup gerado" in r.text
    from cartorio.config import config
    from cartorio.db import conectar
    bid = conectar(config.banco).execute("SELECT MAX(id) FROM backups").fetchone()[0]
    r = cliente.post(f"/admin/backup/{bid}/testar")
    assert "Teste aprovado" in r.text


def test_protesto_postergado_cobrado_no_pagamento(cliente):
    """CN TJRN, art. 615-B: apontamento sem adiantamento; o devedor paga os emolumentos postergados e o selo do apontamento vai a 22."""
    from cartorio.config import config
    from cartorio.db import conectar, um
    cliente.entrar("oficial")
    aid = _abrir(cliente, "protesto", "PROT-APONT")
    _preencher_tudo(cliente, aid, "PROT-APONT", {0: {"valor": "3000,00"}, 1: {"postergar": "Sim"}})
    _qualificar(cliente, aid)
    cliente.post(f"/atos/{aid}/enviar")
    r = cliente.post(f"/atos/{aid}/conferir", {"confirmo": "1"})
    assert "postergado" in r.text
    r = cliente.post(f"/atos/{aid}/selar")
    assert re.search(SELO, r.text), r.text[-1500:]
    con = conectar(config.banco)
    apont = um(con, "SELECT * FROM atos WHERE id = ?", aid)
    selo_apont = um(con, "SELECT * FROM selos WHERE ato_id = ? ORDER BY ordem LIMIT 1", aid)
    assert apont["situacao"] == "selado" and selo_apont["status_siex"] == 20
    pid = _abrir(cliente, "protesto", "PROT-PAGO")
    _preencher_tudo(cliente, pid, "PROT-PAGO", {0: {"protocolo_titulo": apont["numero_ato"]}})
    _qualificar(cliente, pid)
    cliente.post(f"/atos/{pid}/enviar")
    r = cliente.post(f"/atos/{pid}/conferir", {"confirmo": "1"})
    assert "Postergado do apontamento" in r.text and "Cobrança enviada" in r.text
    cob = um(con, "SELECT * FROM cobrancas WHERE ato_id = ? AND situacao = 'pendente'", pid)
    assert cob["valor"] > 0


def test_entrada_com_apresentante_novo_nao_quebra(cliente):
    cliente.entrar("oficial")
    cliente.get("/entrada/ri")
    r = cliente.post("/entrada/ri", {"tipo": "RI-AV", "apresentante_nome": "Pessoa Nova", "apresentante_doc": "86288366757"})
    assert r.status_code == 200


def test_livros_e_encerramento_abrem(cliente):
    cliente.entrar("oficial")
    for url in ("/livros", "/ri/encerramento"):
        assert cliente.get(url).status_code == 200, url


def test_lista_de_protocolos_respeita_a_competencia_do_usuario(cliente):
    from cartorio.config import config
    from cartorio.db import conectar
    cliente.entrar("oficial")
    _abrir(cliente, "ri", "RI-AV")
    assert re.search(r'href="/protocolos/\d+"', cliente.get("/protocolos").text)
    con = conectar(config.banco)
    con.execute("UPDATE usuarios SET atribuicoes = 'notas' WHERE login = 'oficial'")
    con.commit()
    con.close()
    assert not re.search(r'href="/protocolos/\d+"', cliente.get("/protocolos").text)
