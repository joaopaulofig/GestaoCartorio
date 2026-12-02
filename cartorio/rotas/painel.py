"""Painel, páginas de módulo, busca e ajuda."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Request

from .. import catalogo, selos
from ..db import todos, um
from ..seguranca import atua_em
from ..web import Proibido, con_de, exigir, pagina, usuario_de, voltar

router = APIRouter()


@router.get("/")
def painel(request: Request):
    con = con_de(request)
    u = usuario_de(request)
    hoje = date.today().isoformat()
    indicadores = {
        "protocolos_abertos": um(con, "SELECT COUNT(*) n FROM protocolos WHERE situacao = 'aberto'")["n"],
        "conferencia": um(con, "SELECT COUNT(*) n FROM atos WHERE situacao = 'aguardando_conferencia'")["n"],
        "pagamento": um(con, "SELECT COUNT(*) n FROM atos WHERE situacao = 'aguardando_pagamento'")["n"],
        "selar": um(con, "SELECT COUNT(*) n FROM atos WHERE situacao = 'pronto_para_selar'")["n"],
        "selados_hoje": um(con, "SELECT COUNT(*) n FROM atos WHERE situacao = 'selado' AND substr(concluido_em,1,10) = ?", hoje)["n"],
        "recebido_hoje": um(con, "SELECT COALESCE(SUM(valor),0) v FROM pagamentos WHERE substr(quando,1,10) = ?", hoje)["v"],
        "integracoes_pendentes": um(con, "SELECT COUNT(*) n FROM integracoes WHERE situacao IN ('pendente','erro','simulado')")["n"],
        "lgpd_abertas": um(con, "SELECT COUNT(*) n FROM lgpd_solicitacoes WHERE situacao = 'aberta'")["n"],
    }
    minhas = todos(con, "SELECT a.*, p.numero FROM atos a JOIN protocolos p ON p.id = a.protocolo_id WHERE a.situacao NOT IN ('selado','cancelado')"
                        " ORDER BY a.id DESC LIMIT 12")
    filas = {
        "conferencia": todos(con, "SELECT a.*, p.numero FROM atos a JOIN protocolos p ON p.id = a.protocolo_id WHERE a.situacao = 'aguardando_conferencia' ORDER BY a.id LIMIT 8"),
        "selar": todos(con, "SELECT a.*, p.numero FROM atos a JOIN protocolos p ON p.id = a.protocolo_id WHERE a.situacao = 'pronto_para_selar' ORDER BY a.id LIMIT 8"),
    }
    prenotacoes = todos(con, "SELECT a.*, p.numero FROM atos a JOIN protocolos p ON p.id = a.protocolo_id WHERE a.tipo = 'RI-PREN' AND a.situacao = 'selado'"
                             " AND p.situacao = 'aberto' ORDER BY a.id DESC LIMIT 5")
    return pagina(request, "painel.html", ind=indicadores, minhas=minhas, filas=filas, estoque=selos.estoque(con),
                  catalogo=catalogo, prenotacoes=prenotacoes)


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
    return pagina(request, "modulo.html", atribuicao=atribuicao, info=catalogo.ATRIBUICOES[atribuicao],
                  tipos=catalogo.por_atribuicao(atribuicao), atos=atos, **extra)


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
