"""Telas do fluxo único em 7 etapas (cartorio/fluxo.py): uma tela por etapa, com a mesma linha do tempo no topo."""
from __future__ import annotations

import json

from fastapi import APIRouter, Request

from .. import acervo, caixa, catalogo, fluxo, notas, procedimentos as pr, qualificacao as ql, servicos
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
    if n == 1:
        ctx["precota"] = fluxo.precota(con, ato)
    elif n == 2:
        ctx["pendencias"] = fluxo.pendencias_da_fase(ato, 2) if ato["situacao"] == "rascunho" else []
    elif n == 3:
        ctx["q"] = ql.situacao(con, p) if ql.exige_qualificacao(p["tipo"]) else None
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
    perm = {"concluir": "ato.editar", "salvar": "ato.editar", "aprovar": "ato.conferir", "registrar": "ato.selar", "impresso": "ato.editar",
            "digitalizar": "ato.editar", "aviso": "ato.editar"}.get(acao, "ato.editar")
    con, u, p = _proc(request, proc_id, perm)
    if not p:
        return voltar("/tarefas", erro="Procedimento não encontrado.")
    f = await form_de(request)
    ip = ip_de(request)
    destino = _dest(proc_id, n)
    try:
        if acao == "concluir" and n == 1:
            fluxo.concluir_1(con, u, proc_id, ip)
            return voltar(_dest(proc_id, 2), ok="Etapa 1 concluída: prenotação feita e precota registrada.")
        if acao == "concluir" and n == 2:
            avisos = fluxo.concluir_2(con, u, proc_id, ip)
            return voltar(_dest(proc_id, 2 if avisos else 3), ok="Etapa 2 concluída; o título entrou no cadastro de contraditório." + (" ATENÇÃO: " + " ".join(avisos) if avisos else ""))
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
    except (fluxo.ErroEtapa, servicos.ErroFluxo, acervo.ErroAcervo, pr.ErroProc) as e:
        return voltar(destino, erro=str(e))
    return voltar(destino, erro="Ação desconhecida.")


def request_ids(form) -> list[str]:
    return [v for k, v in form.multi_items() if k == "signatario"]
