"""Painel, páginas de módulo, busca e ajuda."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Request

from .. import catalogo, competencias, selos, servicos
from ..db import todos, um
from .. import seguranca
from ..seguranca import atua_em
from ..web import Proibido, con_de, exigir, pagina, usuario_de, voltar

router = APIRouter()


@router.get("/")
def painel(request: Request):
    con = con_de(request)
    u = usuario_de(request)
    hoje = date.today().isoformat()
    ativas = competencias.do_usuario(servicos.serventia(con), u)
    marcas = ",".join("?" * len(ativas))
    em = f"a.atribuicao IN ({marcas})"

    def n(sql, *args):
        return um(con, sql, *args)["n"]
    indicadores = {
        "protocolos_abertos": n(f"SELECT COUNT(*) n FROM protocolos p WHERE p.situacao = 'aberto' AND p.atribuicao IN ({marcas})", *ativas),
        "conferencia": n(f"SELECT COUNT(*) n FROM atos a WHERE a.situacao = 'aguardando_conferencia' AND {em}", *ativas),
        "pagamento": n(f"SELECT COUNT(*) n FROM atos a WHERE a.situacao = 'aguardando_pagamento' AND {em}", *ativas),
        "selar": n(f"SELECT COUNT(*) n FROM atos a WHERE a.situacao = 'pronto_para_selar' AND {em}", *ativas),
        "selados_hoje": n(f"SELECT COUNT(*) n FROM atos a WHERE a.situacao = 'selado' AND substr(a.concluido_em,1,10) = ? AND {em}", hoje, *ativas),
        "recebido_hoje": um(con, "SELECT COALESCE(SUM(valor),0) v FROM pagamentos WHERE substr(quando,1,10) = ?", hoje)["v"],
        "integracoes_pendentes": n("SELECT COUNT(*) n FROM integracoes WHERE situacao IN ('pendente','erro','simulado')"),
        "lgpd_abertas": n("SELECT COUNT(*) n FROM lgpd_solicitacoes WHERE situacao = 'aberta'"),
    }
    por_competencia = []
    for atr in ativas:
        por_competencia.append({
            "chave": atr, "info": catalogo.ATRIBUICOES[atr], "nome": competencias.NOMES_CURTOS[atr],
            "abertos": n("SELECT COUNT(*) n FROM protocolos WHERE situacao = 'aberto' AND atribuicao = ?", atr),
            "conferencia": n("SELECT COUNT(*) n FROM atos WHERE situacao = 'aguardando_conferencia' AND atribuicao = ?", atr),
            "selar": n("SELECT COUNT(*) n FROM atos WHERE situacao = 'pronto_para_selar' AND atribuicao = ?", atr),
            "selados_hoje": n("SELECT COUNT(*) n FROM atos WHERE situacao = 'selado' AND substr(concluido_em,1,10) = ? AND atribuicao = ?", hoje, atr),
            "atalhos": [(r, url, i) for r, url, i, perm, _m in competencias.ITENS[atr][1:] if seguranca.pode(u, perm)],
        })
    minhas = todos(con, f"SELECT a.*, p.numero FROM atos a JOIN protocolos p ON p.id = a.protocolo_id WHERE a.situacao NOT IN ('selado','cancelado') AND {em}"
                        " ORDER BY a.id DESC LIMIT 12", *ativas)
    filas = {
        "conferencia": todos(con, f"SELECT a.*, p.numero FROM atos a JOIN protocolos p ON p.id = a.protocolo_id WHERE a.situacao = 'aguardando_conferencia' AND {em} ORDER BY a.id LIMIT 8", *ativas),
        "selar": todos(con, f"SELECT a.*, p.numero FROM atos a JOIN protocolos p ON p.id = a.protocolo_id WHERE a.situacao = 'pronto_para_selar' AND {em} ORDER BY a.id LIMIT 8", *ativas),
    }
    prenotacoes = todos(con, "SELECT a.*, p.numero FROM atos a JOIN protocolos p ON p.id = a.protocolo_id WHERE a.tipo = 'RI-PREN' AND a.situacao = 'selado'"
                             " AND p.situacao = 'aberto' ORDER BY a.id DESC LIMIT 5") if "ri" in ativas else []
    return pagina(request, "painel.html", ind=indicadores, minhas=minhas, filas=filas, estoque=selos.estoque(con),
                  catalogo=catalogo, prenotacoes=prenotacoes, por_competencia=por_competencia)


@router.get("/area/{chave}")
def area(request: Request, chave: str):
    """Área transversal (Acompanhar, Financeiro, Gestão): abas com cartões grandes no lugar de uma lista de menus."""
    u = usuario_de(request)
    if chave not in competencias.AREAS:
        return voltar("/", erro="Área inexistente")
    abas = competencias.itens_da_area(chave, u)
    if not abas:
        raise Proibido("Seu perfil não tem acesso a esta área.")
    nome, icone, descricao, _ = competencias.AREAS[chave]
    return pagina(request, "area.html", chave=chave, area_nome=nome, icone_area=icone, descricao=descricao, abas=abas)


@router.get("/modulo/{atribuicao}")
def modulo(request: Request, atribuicao: str):
    con = con_de(request)
    u = exigir(request, "protocolo.ver")
    if atribuicao not in catalogo.ATRIBUICOES:
        return voltar("/", erro="Atribuição inexistente")
    if not atua_em(u, atribuicao):
        raise Proibido("Você não está habilitado(a) para esta atribuição.")
    atos = todos(con, "SELECT a.*, p.numero FROM atos a JOIN protocolos p ON p.id = a.protocolo_id WHERE a.atribuicao = ? ORDER BY a.id DESC LIMIT 30", atribuicao)
    extra = {}
    if atribuicao == "ri":
        extra["matriculas"] = todos(con, "SELECT * FROM matriculas ORDER BY numero DESC LIMIT 20")
    atalhos = [(r, url, i) for r, url, i, perm, _m in competencias.ITENS[atribuicao][1:] if seguranca.pode(u, perm)]
    return pagina(request, "modulo.html", atribuicao=atribuicao, info=catalogo.ATRIBUICOES[atribuicao],
                  tipos=catalogo.por_atribuicao(atribuicao), atos=atos, atalhos=atalhos, **extra)


@router.get("/ri/matriculas/{numero}")
def matricula(request: Request, numero: int):
    con = con_de(request)
    exigir(request, "protocolo.ver", "ri")
    m = um(con, "SELECT * FROM matriculas WHERE numero = ?", numero)
    if not m:
        return voltar("/modulo/ri", erro="Matrícula não encontrada")
    lanc = todos(con, "SELECT * FROM matricula_lancamentos WHERE matricula_id = ? ORDER BY sequencia", m["id"])
    return pagina(request, "matricula.html", m=m, lancamentos=lanc)


@router.get("/buscar")
def buscar(request: Request):
    con = con_de(request)
    exigir(request, "protocolo.ver")
    q = (request.query_params.get("q") or "").strip()
    res = {"protocolos": [], "selos": [], "atos": []}
    if q:
        like = f"%{q}%"
        res["protocolos"] = todos(con, "SELECT * FROM protocolos WHERE numero LIKE ? OR descricao LIKE ? ORDER BY id DESC LIMIT 20", like, like)
        res["selos"] = todos(con, "SELECT * FROM selos WHERE codigo LIKE ? AND situacao != 'disponivel' LIMIT 20", like.upper())
        res["atos"] = todos(con, "SELECT a.*, p.numero FROM atos a JOIN protocolos p ON p.id = a.protocolo_id WHERE a.numero_ato = ? OR a.dados LIKE ?"
                                 " ORDER BY a.id DESC LIMIT 20", q, like)
        ativas = competencias.ativas(servicos.serventia(con))
        res["protocolos"] = [x for x in res["protocolos"] if x["atribuicao"] in ativas]
        res["atos"] = [x for x in res["atos"] if x["atribuicao"] in ativas]
        if len(res["protocolos"]) == 1 and not res["selos"] and q == res["protocolos"][0]["numero"]:
            return voltar(f"/protocolos/{res['protocolos'][0]['id']}")
    return pagina(request, "buscar.html", q=q, res=res, catalogo=catalogo)


@router.get("/ajuda")
def ajuda(request: Request):
    usuario_de(request)
    return pagina(request, "ajuda.html", catalogo=catalogo)


@router.get("/normas")
def normas(request: Request):
    usuario_de(request)
    return pagina(request, "normas.html", catalogo=catalogo)
