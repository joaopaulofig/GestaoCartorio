"""Onda 1: Minhas tarefas, painel de prazos e tela do procedimento (eixos, exigências, rodadas, entrega)."""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Request

from .. import catalogo, certidoes, obrigacoes, procedimentos as pr, qualificacao as ql, servicos
from ..db import todos, um
from . import ondas
from .. import competencias
from ..web import con_de, exigir, form_de, ip_de, pagina, voltar

router = APIRouter()


@router.get("/tarefas")
def minhas_tarefas(request: Request):
    con = con_de(request)
    u = exigir(request, "protocolo.ver")
    pr.sincronizar(con)
    todas = request.query_params.get("todas") == "1"
    ativas = competencias.ativas(servicos.serventia(con))
    return pagina(request, "procedimentos/tarefas.html", tarefas=[t for t in pr.tarefas_do_usuario(con, u, todas) if t["atribuicao"] in ativas], todas=todas, PAPEIS=pr.PAPEIS,
                  papel=pr.PERFIL_PAPEL.get(u["perfil"]), hoje=date.today().isoformat())


@router.get("/prazos")
def painel_prazos(request: Request):
    con = con_de(request)
    exigir(request, "protocolo.ver")
    pr.sincronizar(con)
    hoje = date.today()
    ativas = competencias.ativas(servicos.serventia(con))
    linhas = []
    for p in todos(con, "SELECT z.*, pc.numero_juridico, pc.tipo AS proc_tipo, pc.atribuicao, pc.id AS proc FROM prazos z JOIN procedimentos pc ON pc.id = z.procedimento_id ORDER BY z.fim"):
        if p["atribuicao"] not in ativas:
            continue
        sit = pr.situacao_prazo(p, hoje)
        dias = (date.fromisoformat(p["fim"]) - hoje).days
        linhas.append({**dict(p), "situacao": sit, "dias": dias})
    filtro = request.query_params.get("f", "abertos")
    if filtro == "vencidos":
        linhas = [x for x in linhas if x["situacao"] == "vencido"]
    elif filtro == "hoje":
        linhas = [x for x in linhas if x["situacao"] == "correndo" and x["dias"] == 0]
    elif filtro == "3dias":
        linhas = [x for x in linhas if x["situacao"] == "correndo" and 0 <= x["dias"] <= 3]
    elif filtro == "abertos":
        linhas = [x for x in linhas if x["situacao"] != "cumprido"]
    return pagina(request, "procedimentos/prazos.html", prazos=linhas, filtro=filtro)


@router.get("/certidoes")
def painel_certidoes(request: Request):
    """Pedidos de certidão de todas as especialidades: espécie, prazo legal, conferência e emissão (cap. 17)."""
    con = con_de(request)
    exigir(request, "protocolo.ver")
    pr.sincronizar(con)
    hoje = date.today()
    tipos_cert = tuple(t for t in certidoes.TIPOS_CERTIDAO if catalogo.tipo(t).atribuicao in competencias.ativas(servicos.serventia(con)))
    marcas = ",".join("?" * len(tipos_cert))
    linhas = []
    for a in todos(con, f"SELECT a.*, pc.id AS proc, pc.rodada, pc.qualificacao_ok_rodada, z.fim, z.regra, z.base_legal, z.cumprido_em"
                        f" FROM atos a LEFT JOIN procedimentos pc ON pc.ato_id = a.id LEFT JOIN prazos z ON z.procedimento_id = pc.id AND z.chave = 'certidao'"
                        f" WHERE a.tipo IN ({marcas}) AND a.situacao != 'cancelado' ORDER BY a.id DESC LIMIT 300", *tipos_cert):
        dados = servicos.dados_de(a)
        esp = certidoes.especie(a["tipo"], dados)
        if a["situacao"] == "selado":
            etapa = "emitida"
        elif a["qualificacao_ok_rodada"] and a["qualificacao_ok_rodada"] == a["rodada"]:
            etapa = "conferida"
        else:
            etapa = "em conferência"
        sit = "cumprido" if a["situacao"] == "selado" else ("vencido" if a["fim"] and date.fromisoformat(a["fim"]) < hoje else "correndo")
        linhas.append({"a": a, "especie": esp.nome if esp else "", "central": esp.eletronica if esp else "", "etapa": etapa, "situacao": sit})
    filtro = request.query_params.get("f", "abertas")
    if filtro == "abertas":
        linhas = [x for x in linhas if x["etapa"] != "emitida"]
    elif filtro == "vencidas":
        linhas = [x for x in linhas if x["situacao"] == "vencido"]
    return pagina(request, "procedimentos/certidoes.html", linhas=linhas, filtro=filtro, ESPECIES={k: v for k, v in certidoes.ESPECIES.items() if k in tipos_cert})


@router.post("/prazos/{pid}/cumprir")
async def cumprir(request: Request, pid: int):
    con = con_de(request)
    u = exigir(request, "ato.conferir")
    await form_de(request)
    try:
        pr.cumprir_prazo(con, u, pid, ip_de(request))
    except pr.ErroProc as e:
        return voltar("/prazos", erro=str(e))
    return voltar("/prazos", ok="Prazo marcado como cumprido.")


def _proc(con, proc_id):
    return um(con, "SELECT * FROM procedimentos WHERE id = ?", proc_id)


@router.get("/procedimentos/{proc_id}")
def ver(request: Request, proc_id: int):
    con = con_de(request)
    exigir(request, "protocolo.ver")
    pr.sincronizar(con)
    p = _proc(con, proc_id)
    if not p:
        return voltar("/tarefas", erro="Procedimento não encontrado")
    ato = um(con, "SELECT * FROM atos WHERE id = ?", p["ato_id"])
    exigir(request, "protocolo.ver", p["atribuicao"])
    prazos = [{**dict(z), "situacao": pr.situacao_prazo(z)} for z in todos(con, "SELECT * FROM prazos WHERE procedimento_id = ? ORDER BY fim", proc_id)]
    from .. import fluxo
    return pagina(request, "procedimentos/detalhe.html", p=p, ato=ato, e=pr.eixos(con, p, ato), st=fluxo.situacao(con, p) if fluxo.aplica(p) else None, prazos=prazos, nome_ato=catalogo.tipo(p["tipo"]).nome,
                  exigencias=todos(con, "SELECT * FROM exigencias WHERE procedimento_id = ? ORDER BY rodada, id", proc_id),
                  eventos=todos(con, "SELECT ev.*, u.nome FROM procedimento_eventos ev LEFT JOIN usuarios u ON u.id = ev.usuario_id WHERE procedimento_id = ? ORDER BY ev.id DESC", proc_id),
                  tarefas=todos(con, "SELECT * FROM tarefas WHERE procedimento_id = ? AND situacao = 'aberta'", proc_id), PAPEIS=pr.PAPEIS,
                  q=ql.situacao(con, p) if ql.exige_qualificacao(p["tipo"]) else None, ESTADOS_Q=ql.ESTADOS, obs=obrigacoes.status(con, ato), MOMENTOS_OB=obrigacoes.MOMENTOS,
                  **ondas.contexto_extra(con, p))


@router.get("/atos/{ato_id}/procedimento")
def do_ato(request: Request, ato_id: int):
    con = con_de(request)
    exigir(request, "protocolo.ver")
    pr.sincronizar(con)
    p = um(con, "SELECT id FROM procedimentos WHERE ato_id = ?", ato_id)
    return voltar(f"/procedimentos/{p['id']}" if p else "/tarefas", erro="" if p else "Este ato não tem procedimento (balcão).")




@router.post("/procedimentos/{proc_id}/exigencia")
async def exigencia(request: Request, proc_id: int):
    con = con_de(request)
    u = exigir(request, "ato.editar")
    f = await form_de(request)
    try:
        pr.formular_exigencia(con, u, proc_id, f.get("item", ""), f.get("fundamento", ""), f.get("justificativa", ""), f.get("prazo_ate", ""), ip_de(request))
    except pr.ErroProc as e:
        return voltar(f"/procedimentos/{proc_id}", erro=str(e))
    return voltar(f"/procedimentos/{proc_id}", ok="Exigência formulada.")


@router.post("/procedimentos/exigencias/{eid}")
async def exigencia_resolver(request: Request, eid: int):
    con = con_de(request)
    u = exigir(request, "ato.editar")
    f = await form_de(request)
    ex = um(con, "SELECT procedimento_id FROM exigencias WHERE id = ?", eid)
    try:
        pr.resolver_exigencia(con, u, eid, f.get("situacao", ""), f.get("observacao", ""), ip_de(request))
    except pr.ErroProc as e:
        return voltar(f"/procedimentos/{ex['procedimento_id']}" if ex else "/tarefas", erro=str(e))
    return voltar(f"/procedimentos/{ex['procedimento_id']}", ok="Exigência atualizada.")


@router.post("/procedimentos/{proc_id}/reingresso")
async def reingresso(request: Request, proc_id: int):
    con = con_de(request)
    u = exigir(request, "ato.editar")
    await form_de(request)
    try:
        n = pr.reingressar(con, u, proc_id, ip_de(request))
    except pr.ErroProc as e:
        return voltar(f"/procedimentos/{proc_id}", erro=str(e))
    return voltar(f"/procedimentos/{proc_id}", ok=f"Reingresso registrado: rodada {n}.")


@router.get("/procedimentos/{proc_id}/nota-devolutiva")
def nota_devolutiva(request: Request, proc_id: int):
    con = con_de(request)
    exigir(request, "protocolo.ver")
    p = _proc(con, proc_id)
    if not p:
        return voltar("/tarefas", erro="Procedimento não encontrado")
    ex = todos(con, "SELECT * FROM exigencias WHERE procedimento_id = ? AND rodada = ? AND situacao = 'aberta' ORDER BY id", proc_id, p["rodada"])
    ped = um(con, "SELECT pr.*, pe.nome AS apresentante FROM protocolos pr LEFT JOIN pessoas pe ON pe.id = pr.apresentante_id WHERE pr.id = ?", p["pedido_id"])
    return pagina(request, "procedimentos/nota_devolutiva.html", p=p, ex=ex, ped=ped, nome_ato=catalogo.tipo(p["tipo"]).nome, hoje=date.today())


@router.post("/procedimentos/{proc_id}/entrega")
async def entrega(request: Request, proc_id: int):
    con = con_de(request)
    u = exigir(request, "protocolo.criar")
    f = await form_de(request)
    try:
        pr.registrar_entrega(con, u, proc_id, f.get("nome", ""), f.get("documento", ""), ip_de(request), f.get("forma", "retirada"))
    except pr.ErroProc as e:
        return voltar(f.get("volta") or f"/procedimentos/{proc_id}", erro=str(e))
    return voltar(f.get("volta") or f"/procedimentos/{proc_id}", ok="Entrega registrada.")


@router.post("/procedimentos/{proc_id}/qualificacao")
async def qualificacao_salvar(request: Request, proc_id: int):
    """Guia de exame e qualificação: grava as marcações e, se pedido, conclui o exame da rodada."""
    con = con_de(request)
    u = exigir(request, "ato.editar")
    f = await form_de(request)
    p = _proc(con, proc_id)
    if not p:
        return voltar("/tarefas", erro="Procedimento não encontrado")
    exigir(request, "ato.editar", p["atribuicao"])
    marc = {}
    for i in ql.itens(con, p["tipo"]):
        est = f.get(f"q_{i.id}", "")
        if est:
            marc[i.id] = (est, f.get(f"o_{i.id}", ""))
    url = f"/procedimentos/{proc_id}#qualificacao"
    try:
        erros = ql.marcar(con, u, proc_id, marc, ip_de(request)) if marc else []
        if erros:
            return voltar(url, erro=" ".join(erros[:6]))
        if f.get("acao") == "concluir":
            r = ql.concluir(con, u, proc_id, ip_de(request))
            if r["resultado"] == "positiva":
                return voltar(url, ok="Qualificação positiva: todos os itens confirmados. O ato pode seguir para a conferência.")
            return voltar(f"/procedimentos/{proc_id}/nota-devolutiva",
                          ok=f"Qualificação negativa: {r['exigencias']} exigência(s) fundamentada(s) lançada(s) na nota devolutiva.")
    except (ql.ErroQualif, pr.ErroProc) as e:
        return voltar(url, erro=str(e))
    return voltar(url, ok="Check-list salvo.")
