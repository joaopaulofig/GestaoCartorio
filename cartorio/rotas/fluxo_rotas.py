"""Telas do fluxo único em 7 etapas (cartorio/fluxo.py): uma tela por etapa, com a mesma linha do tempo no topo."""
from __future__ import annotations

import json

from fastapi import APIRouter, Request

from .. import acervo, caixa, catalogo, fluxo, notas, obrigacoes, procedimentos as pr, qualificacao as ql, servicos, vinculos
from ..catalogo.base import ESTADOS_REQUISITO
from ..db import todos, um
from ..web import con_de, exigir, form_de, ip_de, pagina, voltar

router = APIRouter()


def _proc(request: Request, proc_id: int, permissao: str = "protocolo.ver"):
    con = con_de(request)
    p = um(con, "SELECT * FROM procedimentos WHERE id = ?", proc_id)
    if not p:
        return con, None, None
    u = exigir(request, permissao, p["atribuicao"])
    return con, u, p


def _dest(proc_id: int, n: int | None = None) -> str:
    return f"/procedimentos/{proc_id}/fluxo" + (f"/{n}" if n else "")


@router.get("/prontos")
def prontos(request: Request):
    con = con_de(request)
    exigir(request, "protocolo.ver")
    from .. import competencias
    ativas = competencias.ativas(servicos.serventia(con))
    return pagina(request, "procedimentos/prontos.html", linhas=[x for x in fluxo.prontos(con) if x["atribuicao"] in ativas])


TITULOS_RI_ENTRADA = [
    "Escritura pública",
    "Título judicial",
    "Instrumento particular com força de escritura (SFH/SFI)",
    "Título administrativo",
    "Extrato eletrônico (Prov. CNJ 228/2026)",
    "Outro",
]

AMBIENTES_ENTRADA = {
    "ri": ("Nova Prenotação (Livro 1)", "Porta de entrada do Registro de Imóveis: título, apresentante, contraditório e orçamento."),
    "notas": ("Novo Protocolo de Notas", "Recepção de escrituras, procurações, testamentos, inventários e atas."),
    "rcpn": ("Recepção RCPN", "Nascimento, habilitação de casamento, óbito e averbações com controle de gratuidade."),
    "protesto": ("Novo Apontamento de Protesto", "Recepção do título, devedor e prazo de 3 dias úteis (Lei 9.492/1997)."),
    "rtd": ("Novo Protocolo RTD", "Registros para conservação, eficácia ou notificação extrajudicial."),
    "rcpj": ("Novo Protocolo RCPJ", "Constituição, atas, alterações estatutárias e certidões de pessoas jurídicas."),
}


@router.get("/ri/prenotacao")
def ri_prenotacao_atalho(request: Request):
    return entrada_competencia(request, "ri")


@router.get("/entrada/{atribuicao}")
def entrada_competencia(request: Request, atribuicao: str):
    if atribuicao not in catalogo.ATRIBUICOES:
        return voltar("/", erro="Competência inválida.")
    exigir(request, "protocolo.criar", atribuicao)
    from ..catalogo import ri as cat_ri
    tit, sub = AMBIENTES_ENTRADA.get(atribuicao, ("Novo atendimento", ""))
    return pagina(
        request, "procedimentos/entrada.html",
        usa=lambda nome: "|".join(t.codigo for t in catalogo.por_atribuicao(atribuicao) if any(c.nome == nome for e in t.etapas for c in e.campos)),
        atribuicao=atribuicao,
        info=catalogo.ATRIBUICOES[atribuicao],
        titulo_ambiente=tit,
        subtitulo_ambiente=sub,
        tipos=catalogo.por_atribuicao(atribuicao),
        tipo_sel=request.query_params.get("tipo", ""),
        TITULOS_RI=TITULOS_RI_ENTRADA,
        STATUS_PRENOTACAO=list(cat_ri.STATUS_PRENOTACAO),
    )


@router.post("/entrada/{atribuicao}")
async def salvar_entrada_competencia(request: Request, atribuicao: str):
    if atribuicao not in catalogo.ATRIBUICOES:
        return voltar("/", erro="Competência inválida.")
    con = con_de(request)
    u = exigir(request, "protocolo.criar", atribuicao)
    f = await form_de(request)
    ip = ip_de(request)
    tipo = (f.get("tipo") or "").strip()
    if not tipo or not catalogo.tipo(tipo) or catalogo.tipo(tipo).atribuicao != atribuicao:
        return voltar(f"/entrada/{atribuicao}", erro="Escolha um serviço válido desta competência.")

    # 1. Localiza ou cria apresentante com nome, CPF/CNPJ, e-mail e telefone
    apres_id = int(f["apresentante_id"]) if (f.get("apresentante_id") or "").isdigit() else None
    nome = (f.get("apresentante_nome") or "").strip()
    doc = (f.get("apresentante_doc") or "").strip()
    email = (f.get("apresentante_email") or "").strip()
    tel = (f.get("apresentante_telefone") or "").strip()
    aviso_nome = ""
    if not apres_id:
        if not nome:
            return voltar(f"/entrada/{atribuicao}?tipo={tipo}", erro="Selecione uma pessoa cadastrada ou informe o nome do apresentante.")
        from .. import validacao as v
        from ..db import agora, transacao
        if doc:
            doc = v.formatar_documento(doc)
            if not (v.cpf_valido(doc) or v.cnpj_alfa_valido(doc)):
                return voltar(f"/entrada/{atribuicao}?tipo={tipo}", erro="CPF/CNPJ do apresentante inválido. Confira os dígitos.")
            existente = um(con, "SELECT id FROM pessoas WHERE documento = ? AND anonimizada = 0", doc)
            if existente:
                apres_id = existente["id"]
                cadastrado = um(con, "SELECT nome FROM pessoas WHERE id = ?", apres_id)["nome"]
                if cadastrado.strip().casefold() != nome.casefold():
                    aviso_nome = f" O CPF/CNPJ já está cadastrado para {cadastrado}: esse cadastro foi usado no lugar do nome digitado."
        if not apres_id:
            exigir(request, "pessoa.editar")
            tipo_p = "PJ" if len(v.so_digitos(doc)) == 14 else "PF"
            with transacao(con):
                cur = con.execute(
                    "INSERT INTO pessoas(tipo, nome, documento, email, telefone, criado_em, criado_por) VALUES (?,?,?,?,?,?,?)",
                    (tipo_p, nome[:160], doc[:25], email[:160], tel[:40], agora(), u["id"]),
                )
                apres_id = cur.lastrowid
    elif email or tel:
        from ..db import transacao
        with transacao(con):
            if email:
                con.execute("UPDATE pessoas SET email = ? WHERE id = ? AND email = ''", (email[:160], apres_id))
            if tel:
                con.execute("UPDATE pessoas SET telefone = ? WHERE id = ? AND telefone = ''", (tel[:40], apres_id))

    # 2. Monta descrição automática se veio estruturada e o campo livre ficou vazio
    desc = (f.get("descricao") or "").strip()
    if not desc and atribuicao == "ri":
        nat = f.get("natureza_titulo") or "Título"
        if nat == "Escritura pública":
            partes = ["Escritura pública"]
            if f.get("titulo_livro"):
                partes.append(f"Livro {f['titulo_livro']}")
            if f.get("titulo_folha"):
                partes.append(f"fl. {f['titulo_folha']}")
            if f.get("titulo_serventia"):
                partes.append(f["titulo_serventia"])
            desc = ", ".join(partes)
        elif nat == "Título judicial":
            desc = " – ".join(x for x in (f.get("titulo_judicial_tipo") or "Título judicial", f.get("titulo_processo")) if x)
        else:
            desc = " – ".join(x for x in (nat, f.get("titulo_origem")) if x)
    elif not desc and atribuicao == "protesto":
        desc = " – ".join(x for x in (f.get("especie"), f.get("numero_titulo"), f.get("devedor_nome")) if x)

    # 3. Abre protocolo, cria ato, grava dados de Etapa 1 + orçamento + contraditório
    pid_prot = servicos.abrir_protocolo(con, u, atribuicao, apres_id, desc or catalogo.tipo(tipo).nome, ip)
    aid = servicos.criar_ato(con, u, pid_prot, tipo, ip)
    proc = fluxo.proc_do_ato(con, aid)
    proc_id = proc["id"]
    f_dados = dict(f)
    if desc:
        f_dados["descricao"] = desc
    try:
        avisos = fluxo.salvar_etapa_1(con, u, proc_id, f_dados, ip)
        if f.get("acao") == "concluir":
            avisos = fluxo.concluir_1(con, u, proc_id, f_dados, ip)
            msg = "Etapa 1 concluída: número único gerado." + (" ATENÇÃO (Contraditório): " + " ".join(avisos) if avisos else "")
            return voltar(_dest(proc_id, 2), ok=msg + aviso_nome)
        msg = "Orçamento e contraditório calculados. Confira e conclua a Etapa 1." + (" ATENÇÃO (Contraditório): " + " ".join(avisos) if avisos else "")
        return voltar(_dest(proc_id, 1), ok=msg + aviso_nome)
    except (fluxo.ErroEtapa, servicos.ErroFluxo) as e:
        return voltar(_dest(proc_id, 1), erro=str(e))


@router.get("/atos/{ato_id}/fluxo")
def do_ato(request: Request, ato_id: int):
    con = con_de(request)
    exigir(request, "protocolo.ver")
    pr.sincronizar(con)
    p = um(con, "SELECT id FROM procedimentos WHERE ato_id = ?", ato_id)
    return voltar(_dest(p["id"]) if p else "/tarefas", erro="" if p else "Este ato não tem procedimento (balcão: atendimento próprio).")


@router.get("/procedimentos/{proc_id}/fluxo")
def entrada(request: Request, proc_id: int):
    con, u, p = _proc(request, proc_id)
    if not p:
        return voltar("/tarefas", erro="Procedimento não encontrado.")
    pr.sincronizar(con)
    st = fluxo.situacao(con, p)
    return voltar(_dest(proc_id, min(st["atual"], 7)))


@router.get("/procedimentos/{proc_id}/fluxo/trecho")
def trecho(request: Request, proc_id: int):
    con, u, p = _proc(request, proc_id)
    if not p:
        return voltar("/tarefas", erro="Procedimento não encontrado.")
    try:
        t = fluxo.trecho_para_impressao(con, p)
    except fluxo.ErroEtapa as e:
        return voltar(_dest(proc_id, 5), erro=str(e))
    ato = um(con, "SELECT * FROM atos WHERE id = ?", p["ato_id"])
    m, _ = fluxo.matricula_atual(con, ato)
    return pagina(request, "procedimentos/trecho.html", p=p, ato=ato, t=t, nome_ato=catalogo.tipo(p["tipo"]).nome, matricula=m)


@router.get("/procedimentos/{proc_id}/fluxo/{n}")
def etapa(request: Request, proc_id: int, n: int):
    con, u, p = _proc(request, proc_id)
    if not p:
        return voltar("/tarefas", erro="Procedimento não encontrado.")
    if not fluxo.aplica(p):
        if p["entregue_documento"] == fluxo.EMBUTIDA:
            return voltar(_dest(fluxo.proc_do_ato(con, p["ato_id"])["id"], 1))
        return voltar(f"/atos/{p['ato_id']}/procedimento", erro="Serviço do balcão: segue o atendimento próprio, fora das 7 etapas.")
    if not 1 <= n <= 7:
        return voltar(_dest(proc_id))
    pr.sincronizar(con)
    st = fluxo.situacao(con, p)
    ato = st["ato"]
    t = catalogo.tipo(p["tipo"])
    prot = um(con, "SELECT pt.*, pe.nome AS apresentante_nome, pe.documento AS apresentante_doc FROM protocolos pt LEFT JOIN pessoas pe ON pe.id = pt.apresentante_id WHERE pt.id = ?", ato["protocolo_id"])
    ctx: dict = dict(p=p, ato=ato, st=st, n=n, t=t, prot=prot, nome_ato=t.nome, rotulos=fluxo.ROTULOS.get(p["atribuicao"], {}), NOMES=fluxo.NOMES,
                     contr=fluxo.contraditorio(con, p), avisos_contr=[c["aviso"] for c in fluxo.contraditorio(con, p) if c["aviso"]])
    for g in (2, 3, 4):
        ctx[f"telas{g}"] = [{"i": i, "titulo": t.etapas[i].titulo, "feita": i < ato["etapa"]} for i in fluxo.telas_da_fase(t, g)]
    ctx["dados"] = servicos.dados_de(ato)
    ctx["vai_prenotar"] = fluxo.tem_prenotacao(p["tipo"])
    ctx["orcamento"] = fluxo.orcamento_protocolo(con, ato["protocolo_id"])
    if n == 1:
        from ..catalogo import ri as cat_ri
        mats = acervo.matriculas_citadas(ctx["dados"]) if p["atribuicao"] == "ri" else []
        mats_info = [um(con, "SELECT numero, descricao_imovel, proprietarios FROM matriculas WHERE numero = ?", m) for m in mats]
        ctx.update(
            precota=fluxo.precota(con, ato),
            campos_orc=fluxo.campos_orcamento(t),
            tipos_disponiveis=catalogo.por_atribuicao(p["atribuicao"]),
            TITULOS_RI=cat_ri.TITULOS,
            STATUS_PRENOTACAO=list(cat_ri.STATUS_PRENOTACAO),
            matriculas_info=[m for m in mats_info if m],
        )
    elif n == 2:
        ctx["pendencias"] = fluxo.pendencias_da_fase(ato, 2) if ato["situacao"] == "rascunho" else []
        ctx["etapas2_obj"] = [{"i": i, "etapa": t.etapas[i], "feita": i < ato["etapa"]} for i in fluxo.telas_da_fase(t, 2)]
        ctx["check"] = servicos.checklist_de(ato)
        ctx["ESTADOS"] = ESTADOS_REQUISITO
        ctx["automaticos"] = vinculos.automaticos(t.codigo)
    elif n == 3:
        ctx["q"] = ql.situacao(con, p) if ql.exige_qualificacao(p["tipo"]) else None
        ctx["ESTADOS_QL"] = ql.ESTADOS
        ctx["obrigacoes"] = obrigacoes.status(con, ato)
        ctx["telas3"] = [{"i": i, "titulo": t.etapas[i].titulo} for i in fluxo.telas_da_fase(t, 3)]
        ctx["pend3"] = fluxo.pendencias_da_fase(ato, 3) if ato["situacao"] == "rascunho" else []
    elif n == 4:
        ult = fluxo.minuta_atual(con, p)
        f = st["f"]
        ids = json.loads(f["signatarios"] or "[]")
        codigos = json.loads(f["selos_reservados"] or "[]")
        if ult:
            texto = fluxo.corpo(ult["texto"])
        else:
            texto = fluxo.texto_inicial(con, p, ato)
        existentes, novo = fluxo.prever_matricula(con, ato, texto, codigos, ids)
        ctx["pend4"] = fluxo.pendencias_da_fase(ato, 4) if ato["situacao"] == "rascunho" else []
        ctx.update(ult=ult, texto=texto, ids=ids, codigos=codigos, possiveis=fluxo.signatarios_possiveis(con), existentes=existentes, novo=novo,
                   rodape=fluxo.rodape(con, ids, codigos).replace(fluxo.RODAPE, ""), matricula=fluxo.matricula_atual(con, ato)[0],
                   revalidar=ato["situacao"] not in ("rascunho", "selado", "cancelado") and fluxo._precisa_revalidar(con, p),
                   desatualizada=bool(ult and acervo.minuta_desatualizada(con, p)), colunas=int(ql.parametro(con, "par_colunas_linha")),
                   versoes=todos(con, "SELECT versao, criada_em, aprovada_em FROM minutas WHERE procedimento_id = ? ORDER BY versao DESC", p["id"]),
                   precisa_selo=bool(t.exige_selo))
    elif n == 5:
        cob = um(con, "SELECT * FROM cobrancas WHERE ato_id = ? AND situacao IN ('pendente','paga')", ato["id"])
        ctx.update(pag=fluxo.situacao_pagamento(con, ato), cob=cob, pago=caixa.pago_da_cobranca(con, cob["id"]) if cob else 0, notas_tipo=notas.aplica(t.codigo),
                   postergado=(json.loads(ato["memoria"]).get("postergado") if ato["memoria"] else False), selos=todos(con, "SELECT * FROM selos WHERE ato_id = ? ORDER BY ordem, id", ato["id"]))
    elif n == 6:
        ctx.update(esp=fluxo.espaco_esperado(con, p) if st["ok"][5] else None,
                   doc=um(con, "SELECT * FROM documentos WHERE id = ?", st["f"]["digitalizacao_documento"]) if st["f"]["digitalizacao_documento"] else None)
    elif n == 7:
        ctx["apresentante"] = prot["apresentante_nome"]
    return pagina(request, "procedimentos/fluxo.html", **ctx)


def _int(v, padrao=0) -> int:
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return padrao


@router.post("/procedimentos/{proc_id}/fluxo/{n}/{acao}")
async def acao(request: Request, proc_id: int, n: int, acao: str):
    perm = {"concluir": "ato.editar", "salvar": "ato.editar", "adicionar": "protocolo.criar", "exame": "ato.editar",
            "aprovar": "ato.conferir", "registrar": "ato.selar", "impresso": "ato.editar",
            "digitalizar": "ato.editar", "aviso": "ato.editar"}.get(acao, "ato.editar")
    con, u, p = _proc(request, proc_id, perm)
    if not p:
        return voltar("/tarefas", erro="Procedimento não encontrado.")
    f = await form_de(request)
    ip = ip_de(request)
    destino = _dest(proc_id, n)
    try:
        if acao == "salvar" and n == 1:
            avisos = fluxo.salvar_etapa_1(con, u, proc_id, f, ip)
            msg = "Porta de entrada e orçamento atualizados." + (" ATENÇÃO (Contraditório): " + " ".join(avisos) if avisos else "")
            return voltar(destino, ok=msg)
        if acao == "adicionar" and n == 1:
            ato = um(con, "SELECT protocolo_id FROM atos WHERE id = ?", p["ato_id"])
            novo_tipo = f.get("novo_tipo", "")
            if not novo_tipo or not catalogo.tipo(novo_tipo):
                raise fluxo.ErroEtapa("Escolha um serviço válido para adicionar ao protocolo.")
            servicos.criar_ato(con, u, ato["protocolo_id"], novo_tipo, ip)
            return voltar(destino, ok=f"Serviço '{catalogo.tipo(novo_tipo).nome}' adicionado ao orçamento do protocolo.")
        if acao == "concluir" and n == 1:
            avisos = fluxo.concluir_1(con, u, proc_id, f, ip)
            msg = "Etapa 1 concluída: prenotação/protocolo gerado e orçamento registrado." + (" ATENÇÃO (Contraditório): " + " ".join(avisos) if avisos else "")
            return voltar(_dest(proc_id, 2), ok=msg)
        if acao == "salvar" and n == 2:
            t = catalogo.tipo(p["tipo"])
            erros_todos: list[str] = []
            for idx in fluxo.telas_da_fase(t, 2):
                erros_todos.extend(servicos.salvar_etapa(con, u, p["ato_id"], idx, f, ip))
            if erros_todos:
                return voltar(destino, erro="Pendências na qualificação: " + "; ".join(erros_todos[:5]))
            if f.get("concluir") == "1":
                avisos = fluxo.concluir_2(con, u, proc_id, ip)
                return voltar(_dest(proc_id, 2 if avisos else 3), ok="Etapa 2 concluída." + (" ATENÇÃO: " + " ".join(avisos) if avisos else ""))
            return voltar(destino, ok="Dados da qualificação salvos.")
        if acao == "concluir" and n == 2:
            avisos = fluxo.concluir_2(con, u, proc_id, ip)
            return voltar(_dest(proc_id, 2 if avisos else 3), ok="Etapa 2 concluída; o título entrou no cadastro de contraditório." + (" ATENÇÃO: " + " ".join(avisos) if avisos else ""))
        if acao == "exame" and n == 3:
            if not ql.exige_qualificacao(p["tipo"]):
                return voltar(_dest(proc_id, 4), ok="Este serviço não exige check-list de qualificação.")
            itens = ql.itens(con, p["tipo"])
            marcacoes = {it.id: (f.get(f"ql_{it.id}", ""), f.get(f"obs_ql_{it.id}", "")) for it in itens if f.get(f"ql_{it.id}")}
            erros_ql = ql.marcar(con, u, proc_id, marcacoes, ip) if marcacoes else []
            if erros_ql:
                return voltar(destino, erro="Corrija no check-list: " + "; ".join(erros_ql[:4]))
            if f.get("concluir") == "1":
                res = ql.concluir(con, u, proc_id, ip)
                if res["resultado"] == "positiva":
                    return voltar(_dest(proc_id, 4), ok="Exame aprovado (qualificação positiva). Siga para a minuta e selos.")
                return voltar(destino, erro=f"Exame gerou {res['exigencias']} exigência(s) na Nota Devolutiva.")
            return voltar(destino, ok="Marcações do exame salvas.")
        if acao == "salvar" and n == 4:
            ids = [_int(x) for x in request_ids(await request.form())]
            fluxo.salvar_minuta(con, u, proc_id, f.get("texto", ""), ids, ip)
            return voltar(destino, ok="Minuta salva, signatários escolhidos e selos emitidos na minuta.")
        if acao == "aprovar" and n == 4:
            ult = fluxo.minuta_atual(con, p)
            if not ult:
                raise fluxo.ErroEtapa("Salve a minuta antes de aprovar.")
            acervo.aprovar_minuta(con, u, proc_id, ult["versao"], ip)
            return voltar(destino, ok="Minuta aprovada.")
        if acao == "concluir" and n == 4:
            fluxo.concluir_4(con, u, proc_id, ip)
            return voltar(_dest(proc_id, 5), ok="Etapa 4 concluída: ato enviado à conferência.")
        if acao == "registrar" and n == 5:
            if p["tipo"] and notas.aplica(p["tipo"]) and f.get("leitura") != "1":
                raise fluxo.ErroEtapa("Confirme que o ato foi lido às partes, que o acharam conforme e assinaram (CC art. 215, §1º, VI e VII).")
            fluxo.registrar(con, u, proc_id, f.get("leitura") == "1", ip)
            return voltar(_dest(proc_id, 5), ok="Ato registrado. Imprima o trecho e passe à digitalização.")
        if acao == "impresso" and n == 5:
            fluxo.marcar_impressao(con, u, proc_id, ip)
            return voltar(_dest(proc_id, 6), ok="Trecho impresso. Escaneie a folha para conferir o espaço.")
        if acao == "digitalizar" and n == 6:
            arq = f.get("arquivo")
            if not hasattr(arq, "read"):
                raise fluxo.ErroEtapa("Escolha o arquivo escaneado.")
            r = fluxo.digitalizar(con, u, proc_id, await arq.read(), arq.filename or "escaneado", getattr(arq, "content_type", "") or "",
                                  f.get("linha_final", ""), f.get("folhas", ""), ip)
            return voltar(_dest(proc_id, 7), ok="Digitalização conferida: " + r["resultado"])
        if acao == "aviso" and n == 7:
            fluxo.emitir_aviso(con, u, proc_id, f.get("canal", "balcao"), ip)
            return voltar(destino, ok="Aviso de serviço pronto emitido ao balcão.")
    except (fluxo.ErroEtapa, servicos.ErroFluxo, acervo.ErroAcervo, pr.ErroProc, ql.ErroQualif) as e:
        return voltar(destino, erro=str(e))
    return voltar(destino, erro="Ação desconhecida.")


def request_ids(form) -> list[str]:
    return [v for k, v in form.multi_items() if k == "signatario"]
