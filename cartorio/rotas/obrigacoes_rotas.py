"""Obrigações do serviço: registro das pesquisas e digitalizações exigidas e configuração pelo oficial."""
from __future__ import annotations

from fastapi import APIRouter, Request, UploadFile

from .. import catalogo, competencias, obrigacoes as ob, servicos
from ..db import um
from ..web import Proibido, con_de, exigir, form_de, ip_de, pagina, voltar

router = APIRouter()


def _destino(con, aid: int) -> str:
    p = um(con, "SELECT id FROM procedimentos WHERE ato_id = ?", aid)
    return f"/procedimentos/{p['id']}#obrigacoes" if p else f"/atos/{aid}/revisao"


@router.post("/obrigacoes/{aid}/pesquisar")
async def pesquisar(request: Request, aid: int):
    con = con_de(request)
    ato = servicos.ler_ato(con, aid)
    u = exigir(request, "ato.editar", ato["atribuicao"])
    f = await form_de(request)
    try:
        n = ob.registrar_pesquisa(con, u, aid, f.get("ob", ""), ip_de(request))
    except ob.ErroObrigacao as e:
        return voltar(_destino(con, aid), erro=str(e))
    return voltar(_destino(con, aid), ok=f"{n} pesquisa(s) executada(s) e registrada(s) com data, hora e usuário.")


@router.post("/obrigacoes/{aid}/declarar")
async def declarar(request: Request, aid: int):
    con = con_de(request)
    ato = servicos.ler_ato(con, aid)
    u = exigir(request, "ato.editar", ato["atribuicao"])
    f = await form_de(request)
    try:
        ob.registrar_declaracao(con, u, aid, f.get("ob", ""), f.get("resultado", ""), f.get("referencia", ""), ip_de(request))
    except ob.ErroObrigacao as e:
        return voltar(_destino(con, aid), erro=str(e))
    return voltar(_destino(con, aid), ok="Consulta declarada e registrada.")


@router.post("/obrigacoes/{aid}/documento")
async def documento(request: Request, aid: int, arquivo: UploadFile):
    con = con_de(request)
    ato = servicos.ler_ato(con, aid)
    u = exigir(request, "ato.editar", ato["atribuicao"])
    form = await request.form()
    if not request.state.sessao or form.get("csrf") != request.state.sessao["csrf"]:
        raise Proibido("Formulário expirado (CSRF).")
    conteudo = await arquivo.read(ob.LIMITE + 1)
    try:
        ob.anexar(con, u, aid, str(form.get("ob", "")), arquivo.filename or "documento", arquivo.content_type or "", conteudo, ip_de(request))
    except ob.ErroObrigacao as e:
        return voltar(_destino(con, aid), erro=str(e))
    return voltar(_destino(con, aid), ok="Documento digitalizado e guardado com o protocolo (SHA-256 registrado).")


@router.get("/admin/obrigacoes")
def config(request: Request):
    con = con_de(request)
    exigir(request, "admin.config")
    return pagina(request, "admin/obrigacoes.html", OBS=[o for o in ob.OBRIGACOES if any(catalogo.tipo(t).atribuicao in competencias.ativas(servicos.serventia(con)) for t in o.tipos)], MODOS=ob.MODOS, MOMENTOS=ob.MOMENTOS, atual={o.id: ob.modo(con, o.id) for o in ob.OBRIGACOES},
                  validade=ob.validade_dias(con))


@router.post("/admin/obrigacoes")
async def config_salvar(request: Request):
    con = con_de(request)
    u = exigir(request, "admin.config")
    f = await form_de(request)
    try:
        ob.salvar_config(con, u, {o.id: f.get(o.id) or ob.modo(con, o.id) for o in ob.OBRIGACOES}, f.get("validade_dias", ""), ip_de(request))
    except ob.ErroObrigacao as e:
        return voltar("/admin/obrigacoes", erro=str(e))
    con.commit()
    return voltar("/admin/obrigacoes", ok="Obrigações salvas. Valem a partir da próxima conferência ou selagem.")
