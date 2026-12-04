"""Fiscal: configuração da NFS-e e do CNPJ técnico, notas emitidas e Livro Diário Auxiliar da Receita e da Despesa."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import Response

from .. import auditoria, livro, nfse
from .. import validacao as v
from ..db import todos, um
from ..servicos import serventia
from ..web import con_de, exigir, form_de, ip_de, pagina, voltar

router = APIRouter()

MESES = ["", "janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]


def _pct(txt: str, padrao: float) -> float:
    try:
        x = float((txt or "").replace("%", "").replace(",", "."))
        return x if 0 <= x <= 30 else padrao
    except ValueError:
        return padrao


# ------------------------------------------------------------------ configuração

@router.get("/admin/fiscal")
def fiscal_form(request: Request):
    con = con_de(request)
    exigir(request, "admin.config")
    return pagina(request, "fiscal/config.html", AMBIENTES=nfse.AMBIENTES, pendencias=nfse.emitente_pronto(serventia(con)))


@router.post("/admin/fiscal")
async def fiscal_salvar(request: Request):
    con = con_de(request)
    u = exigir(request, "admin.config")
    f = await form_de(request)
    tipo = "cpf" if f.get("emitente_tipo") == "cpf" else "cnpj"
    doc = (v.cnpj_normalizar(f.get("emitente_doc", "")) if tipo == "cnpj" else v.so_digitos(f.get("emitente_doc", "")))
    if doc and tipo == "cnpj" and not v.cnpj_alfa_valido(doc):
        return voltar("/admin/fiscal", erro="CNPJ da serventia inválido (aceita numérico e alfanumérico).")
    if doc and tipo == "cpf" and not v.cpf_valido(doc):
        return voltar("/admin/fiscal", erro="CPF do titular inválido.")
    tec = v.cnpj_normalizar(f.get("tec_cnpj", ""))
    if tec and not v.cnpj_alfa_valido(tec):
        return voltar("/admin/fiscal", erro="CNPJ técnico inválido: informe o CNPJ do desenvolvedor do sistema (aceita alfanumérico).")
    mun = v.so_digitos(f.get("nfse_cod_municipio", ""))
    if mun and len(mun) != 7:
        return voltar("/admin/fiscal", erro="Código IBGE do município deve ter 7 dígitos.")
    amb = f.get("nfse_ambiente") if f.get("nfse_ambiente") in nfse.AMBIENTES else "simulado"
    con.execute("UPDATE serventia SET nfse_ambiente=?, nfse_emitente_tipo=?, nfse_emitente_doc=?, nfse_im=?, nfse_cod_municipio=?, nfse_serie=?,"
                " nfse_ctribnac=?, nfse_nbs=?, nfse_destacar_ibscbs=?, nfse_ibs_pct=?, nfse_cbs_pct=?, tec_cnpj=?, tec_razao=?, tec_sistema=?,"
                " tec_versao=?, tec_contato=? WHERE id = 1",
                (amb, tipo, doc, (f.get("nfse_im") or "").strip()[:30], mun, (f.get("nfse_serie") or "1").strip()[:5],
                 v.so_digitos(f.get("nfse_ctribnac", "")) or "210101", (f.get("nfse_nbs") or "").strip()[:20], int(f.get("destacar") == "1"),
                 _pct(f.get("nfse_ibs_pct"), 0.1), _pct(f.get("nfse_cbs_pct"), 0.9), tec, (f.get("tec_razao") or "").strip()[:120],
                 (f.get("tec_sistema") or "Sistema Cartorário RN").strip()[:60], (f.get("tec_versao") or "v4.0").strip()[:20], (f.get("tec_contato") or "").strip()[:120]))
    auditoria.registrar(con, "admin.fiscal", u, "serventia", 1, {"ambiente": amb, "emitente_tipo": tipo, "tec_cnpj": tec}, ip_de(request))
    return voltar("/admin/fiscal", ok="Configuração fiscal salva.")


# ------------------------------------------------------------------ notas

@router.get("/fiscal/nfse")
def lista_notas(request: Request):
    con = con_de(request)
    exigir(request, "nfse.ver")
    hoje = date.today()
    ano = int(request.query_params.get("ano") or hoje.year)
    mm = int(request.query_params.get("mes") or hoje.month)
    notas = todos(con, "SELECT * FROM nfse WHERE substr(competencia,1,7) = ? ORDER BY id DESC", f"{ano:04d}-{mm:02d}")
    ativas = [n for n in notas if n["situacao"] == "emitida"]
    tot = {k: sum(n[k] for n in ativas) for k in ("valor_servico", "valor_iss", "valor_ibs", "valor_cbs", "valor_repasses")}
    return pagina(request, "fiscal/notas.html", notas=notas, tot=tot, ano=ano, mes=mm, MESES=MESES, pendencias=nfse.emitente_pronto(serventia(con)))


@router.get("/fiscal/nfse/{nid}")
def ver_nota(request: Request, nid: int):
    con = con_de(request)
    exigir(request, "nfse.ver")
    n = um(con, "SELECT * FROM nfse WHERE id = ?", nid)
    if not n:
        return voltar("/fiscal/nfse", erro="Nota não encontrada")
    return pagina(request, "fiscal/nota.html", n=n)


@router.get("/fiscal/nfse/{nid}/xml")
def xml_nota(request: Request, nid: int):
    con = con_de(request)
    exigir(request, "nfse.ver")
    n = um(con, "SELECT * FROM nfse WHERE id = ?", nid)
    if not n:
        return voltar("/fiscal/nfse", erro="Nota não encontrada")
    return Response(n["xml"], media_type="application/xml", headers={"Content-Disposition": f'attachment; filename="nfse-{n["serie"]}-{n["numero"]}.xml"'})


@router.post("/fiscal/nfse/emitir/{ato_id}")
async def emitir_nota(request: Request, ato_id: int):
    con = con_de(request)
    u = exigir(request, "nfse.emitir")
    await form_de(request)
    ato = um(con, "SELECT * FROM atos WHERE id = ?", ato_id)
    if not ato:
        return voltar("/fiscal/nfse", erro="Ato não encontrado")
    try:
        nid = nfse.emitir(con, serventia(con), u, ato, ip_de(request))
    except nfse.ErroNfse as e:
        return voltar(f"/protocolos/{ato['protocolo_id']}", erro=str(e))
    return voltar(f"/fiscal/nfse/{nid}", ok="Nota emitida (modo " + serventia(con)["nfse_ambiente"] + ").")


@router.post("/fiscal/nfse/protocolo/{pid}")
async def emitir_todas(request: Request, pid: int):
    con = con_de(request)
    u = exigir(request, "nfse.emitir")
    await form_de(request)
    serv = serventia(con)
    pend = nfse.atos_emitiveis(con, pid)
    if not pend:
        return voltar(f"/protocolos/{pid}", erro="Não há atos pagos sem nota neste protocolo.")
    try:
        for a in pend:
            nfse.emitir(con, serv, u, a, ip_de(request))
    except nfse.ErroNfse as e:
        return voltar(f"/protocolos/{pid}", erro=str(e))
    return voltar(f"/fiscal/nfse?ano={date.today().year}&mes={date.today().month}", ok=f"{len(pend)} nota(s) emitida(s).")


@router.post("/fiscal/nfse/{nid}/cancelar")
async def cancelar_nota(request: Request, nid: int):
    con = con_de(request)
    u = exigir(request, "nfse.emitir")
    f = await form_de(request)
    try:
        nfse.cancelar(con, u, nid, f.get("motivo", ""), ip_de(request))
    except nfse.ErroNfse as e:
        return voltar(f"/fiscal/nfse/{nid}", erro=str(e))
    return voltar(f"/fiscal/nfse/{nid}", ok="Nota cancelada.")


# ------------------------------------------------------------------ livro diário auxiliar

def _periodo(request):
    hoje = date.today()
    return int(request.query_params.get("ano") or hoje.year), int(request.query_params.get("mes") or hoje.month)


@router.get("/livro")
def livro_mes(request: Request):
    con = con_de(request)
    exigir(request, "livro.ver")
    ano, mm = _periodo(request)
    termos = {t["tipo"]: t for t in todos(con, "SELECT * FROM livro_termos WHERE ano = ?", ano)}
    return pagina(request, "fiscal/livro.html", m=livro.mes(con, ano, mm), ano=ano, mes=mm, MESES=MESES, CATEGORIAS=livro.CATEGORIAS,
                  anual=livro.balanco_anual(con, ano), termos=termos, hoje=date.today().isoformat())


@router.get("/livro/csv")
def livro_csv(request: Request):
    con = con_de(request)
    exigir(request, "livro.ver")
    ano, mm = _periodo(request)
    from .. import catalogo
    corpo = livro.csv_mes(livro.mes(con, ano, mm), {k: i[0] for k, i in catalogo.ATRIBUICOES.items()})
    return Response("﻿" + corpo, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="livro-diario-auxiliar-{ano}-{mm:02d}.csv"'})


@router.post("/livro/despesa")
async def livro_despesa(request: Request):
    con = con_de(request)
    u = exigir(request, "livro.lancar")
    f = await form_de(request)
    ano, mm = _periodo(request)
    try:
        livro.lancar_despesa(con, u, f, ip_de(request))
    except ValueError as e:
        return voltar(f"/livro?ano={ano}&mes={mm}", erro=str(e))
    d = v.ler_data(f.get("data", ""))
    return voltar(f"/livro?ano={d.year}&mes={d.month}", ok="Despesa lançada.")


@router.post("/livro/despesa/{did}/estornar")
async def livro_estorno(request: Request, did: int):
    con = con_de(request)
    u = exigir(request, "livro.lancar")
    f = await form_de(request)
    ano, mm = _periodo(request)
    try:
        livro.estornar_despesa(con, u, did, f.get("motivo", ""), ip_de(request))
    except ValueError as e:
        return voltar(f"/livro?ano={ano}&mes={mm}", erro=str(e))
    return voltar(f"/livro?ano={date.today().year}&mes={date.today().month}", ok="Estorno lançado.")


@router.get("/livro/termo/{tipo}")
def livro_termo(request: Request, tipo: str):
    con = con_de(request)
    exigir(request, "livro.ver")
    ano, _ = _periodo(request)
    if tipo not in ("abertura", "encerramento"):
        return voltar("/livro", erro="Termo inválido")
    return pagina(request, "fiscal/termo.html", tipo=tipo, ano=ano, termo=um(con, "SELECT * FROM livro_termos WHERE ano = ? AND tipo = ?", ano, tipo))


@router.post("/livro/termo/{tipo}")
async def livro_termo_registrar(request: Request, tipo: str):
    con = con_de(request)
    u = exigir(request, "admin.config")
    f = await form_de(request)
    ano, _ = _periodo(request)
    if tipo not in ("abertura", "encerramento"):
        return voltar("/livro", erro="Termo inválido")
    from ..db import agora
    con.execute("INSERT INTO livro_termos(ano, tipo, numero_livro, folhas, lavrado_em, usuario_id) VALUES (?,?,?,?,?,?)"
                " ON CONFLICT(ano, tipo) DO UPDATE SET numero_livro = excluded.numero_livro, folhas = excluded.folhas",
                (ano, tipo, (f.get("numero_livro") or "").strip()[:20], int(v.so_digitos(f.get("folhas", "")) or 0), agora(), u["id"]))
    auditoria.registrar(con, "livro.termo", u, "livro_termos", f"{ano}-{tipo}", {"livro": f.get("numero_livro")}, ip_de(request))
    return voltar(f"/livro/termo/{tipo}?ano={ano}", ok="Termo registrado.")
