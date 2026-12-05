"""Telas de consulta por especialidade."""
from __future__ import annotations

from fastapi import APIRouter, Request

from .. import catalogo, competencias, consultas, servicos
from ..web import con_de, exigir, ip_de, pagina, voltar

router = APIRouter()


@router.get("/consultas")
def hub(request: Request):
    u = exigir(request, "protocolo.ver")
    for atr in competencias.do_usuario(servicos.serventia(request.state.con), u):
        return voltar(f"/consultas/{atr}")
    return voltar("/", erro="Nenhuma especialidade habilitada para consulta.")


@router.get("/consultas/{atr}")
def consulta(request: Request, atr: str):
    con = con_de(request)
    if atr not in catalogo.ATRIBUICOES:
        return voltar("/consultas", erro="Especialidade não encontrada.")
    u = exigir(request, "protocolo.ver", atr)
    f = {k: request.query_params.get(k, "") for k in [c[0] for c in consultas.CAMPOS[atr]] + ["tipo"]}
    res = consultas.buscar(con, u, atr, f, ip_de(request)) if any(v.strip() for v in f.values()) else None
    return pagina(request, "consultas/busca.html", atr=atr, info=catalogo.ATRIBUICOES[atr], campos=consultas.CAMPOS[atr], f=f, res=res, tipos=consultas.tipos_da(atr),
                  abas=[(k, catalogo.ATRIBUICOES[k][0]) for k in competencias.do_usuario(servicos.serventia(con), u)])
