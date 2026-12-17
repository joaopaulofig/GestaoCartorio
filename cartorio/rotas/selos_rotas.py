"""Selos (estoque, lotes, rastreio), validação pública e fila das centrais."""
from __future__ import annotations

from fastapi import APIRouter, Request

from .. import auditoria, catalogo, competencias, emolumentos, integracoes, selos, servicos
from ..integracoes import siex
from ..config import config
from ..db import todos, transacao, um
from ..web import con_de, exigir, form_de, ip_de, pagina, voltar

router = APIRouter()


@router.get("/selos")
def painel_selos(request: Request):
    con = con_de(request)
    exigir(request, "selo.ver")
    q = (request.query_params.get("q") or "").strip().upper()
    if q:
        return voltar(f"/selos/{q}")
    serv = um(con, "SELECT * FROM serventia WHERE id = 1")
    lotes = todos(con, "SELECT l.*, (SELECT COUNT(*) FROM selos s WHERE s.lote_id = l.id AND s.situacao = 'disponivel') AS livres FROM selos_lotes l ORDER BY l.id DESC")
    recentes = todos(con, "SELECT s.*, p.numero FROM selos s LEFT JOIN protocolos p ON p.id = s.protocolo_id WHERE s.situacao != 'disponivel' ORDER BY s.utilizado_em DESC LIMIT 40")
    pend = siex.pendentes(con)
    alertas = {
        "transmissao": len(pend),
        "sem_selo": um(con, "SELECT COUNT(*) n FROM atos a WHERE a.situacao = 'selado' AND a.tipo NOT IN ('RI-NOTA','PROT-LAV','PROT-PAGO','PROT-RET')"
                            " AND NOT EXISTS (SELECT 1 FROM selos s WHERE s.ato_id = a.id)")["n"],
        "cancelado_pago": um(con, "SELECT COUNT(*) n FROM selos s JOIN cobrancas c ON c.ato_id = s.ato_id WHERE s.situacao = 'cancelado' AND c.situacao = 'paga'")["n"],
    }
    ok, msg = siex.pronto(serv)
    return pagina(request, "selos/painel.html", lotes=lotes, recentes=recentes, estoque=selos.estoque(con), situacao_estoque=selos.situacao_do_estoque(con), TIPOS=selos.TIPOS_SELO,
                  alertas=alertas, SIT=selos.SITUACOES, TRANS=selos.TRANSMISSAO, pendentes=pend[:50], siex_ok=ok, siex_msg=msg,
                  ambiente=siex.AMBIENTES[siex.ambiente(serv)], simulado=siex.ambiente(serv) == "simulado", MOTIVOS=selos.MOTIVOS_CANCELAMENTO)


@router.post("/selos/solicitar")
async def solicitar_lote(request: Request):
    """gerarLote no SIEX (ou lote fictício em modo simulado)."""
    con = con_de(request)
    u = exigir(request, "selo.gerir")
    f = await form_de(request)
    serv = um(con, "SELECT * FROM serventia WHERE id = 1")
    isento = f.get("tipo") == "Isento"
    try:
        qtd = int(f.get("quantidade") or 0)
        codigos, lote_siex, simulado = siex.gerar_lote(con, serv, qtd, isento)
        with transacao(con):
            lote = selos.cadastrar_codigos(con, codigos, u["id"], origem="SIMULADO (treinamento)" if simulado else f"SIEX – {siex.ambiente(serv)}",
                                           lote_siex=lote_siex, cns=serv["cns"])
            auditoria.registrar(con, "selo.gerar_lote", u, "lote", lote, {"quantidade": qtd, "isento": isento, "simulado": simulado,
                                                                          "lote_siex": lote_siex}, ip_de(request))
    except (ValueError, siex.ErroSiex) as e:
        return voltar("/selos", erro=str(e))
    aviso = " (SIMULADOS: não valem como selo oficial)" if simulado else ""
    return voltar("/selos", ok=f"{len(codigos)} selos “{'Isento' if isento else 'Normal'}” recebidos{aviso}.")


@router.post("/selos/importar")
async def importar_lote(request: Request):
    """Cadastra selos já retirados no portal do SIEX (um código por linha)."""
    con = con_de(request)
    u = exigir(request, "selo.gerir")
    f = await form_de(request)
    serv = um(con, "SELECT * FROM serventia WHERE id = 1")
    codigos = [c.strip() for c in (f.get("codigos") or "").replace(",", "\n").splitlines() if c.strip()]
    try:
        with transacao(con):
            lote = selos.cadastrar_codigos(con, codigos, u["id"], origem="SIEX – importado do portal", lote_siex=(f.get("lote_siex") or "")[:40],
                                           cns=serv["cns"])
            auditoria.registrar(con, "selo.importar", u, "lote", lote, {"quantidade": len(codigos)}, ip_de(request))
    except ValueError as e:
        return voltar("/selos", erro=str(e))
    return voltar("/selos", ok=f"{len(codigos)} selos cadastrados no estoque.")


@router.post("/selos/transmitir-pendentes")
async def transmitir_pendentes(request: Request):
    con = con_de(request)
    u = exigir(request, "selo.gerir")
    await form_de(request)
    ids = [s["id"] for s in siex.pendentes(con)]
    res = servicos.transmitir_selos(con, u, ids)
    auditoria.registrar(con, "selo.transmitir", u, "selo", "pendentes", {k: res[k] for k in ("ok", "erro", "simulado")}, ip_de(request))
    msg = f"Transmitidos: {res['ok']}; simulados: {res['simulado']}; com erro: {res['erro']}."
    if res["mensagens"]:
        return voltar("/selos", erro=msg + " " + " | ".join(res["mensagens"][:3]))
    return voltar("/selos", ok=msg)


@router.post("/selos/{codigo}/transmitir")
async def transmitir_um(request: Request, codigo: str):
    con = con_de(request)
    u = exigir(request, "selo.gerir")
    await form_de(request)
    s = um(con, "SELECT * FROM selos WHERE codigo = ?", codigo.upper())
    if not s or s["situacao"] != "utilizado":
        return voltar(f"/selos/{codigo}", erro="Só selos utilizados podem ser transmitidos")
    res = servicos.transmitir_selos(con, u, [s["id"]])
    auditoria.registrar(con, "selo.transmitir", u, "selo", codigo, {k: res[k] for k in ("ok", "erro", "simulado")}, ip_de(request))
    if res["erro"]:
        return voltar(f"/selos/{codigo}", erro=" | ".join(res["mensagens"]) or "Erro na transmissão")
    return voltar(f"/selos/{codigo}", ok="Selo transmitido." if res["ok"] else "Transmissão registrada em modo simulado.")


@router.post("/selos/{codigo}/consultar")
async def consultar_um(request: Request, codigo: str):
    con = con_de(request)
    u = exigir(request, "selo.ver")
    await form_de(request)
    serv = um(con, "SELECT * FROM serventia WHERE id = 1")
    try:
        r = siex.consultar(con, serv, [codigo.upper()])
    except siex.ErroSiex as e:
        return voltar(f"/selos/{codigo}", erro=str(e))
    auditoria.registrar(con, "selo.consultar", u, "selo", codigo, None, ip_de(request))
    if not r:
        return voltar(f"/selos/{codigo}", erro="O SIEX não encontrou o selo")
    x = r[0]
    if x.get("simulado"):
        return voltar(f"/selos/{codigo}", ok=f"Consulta simulada: situação local “{x['situacao']}”. {x['mensagem']}")
    return voltar(f"/selos/{codigo}", ok=f"SIEX: status {x['status']}; atualizado em {x['dataAtualizacao']}; guia do selo: {x['guia_selo'] or '—'}; "
                                       f"guia de taxas: {x['guia_taxas'] or '—'}; objeto: {x['objeto'][:120]}")


@router.post("/selos/{codigo}/cancelar")
async def cancelar_selo(request: Request, codigo: str):
    """Cancela no SIEX um selo não utilizado, extraviado ou com falha técnica (CN TJRN, art. 121-E)."""
    con = con_de(request)
    u = exigir(request, "selo.gerir")
    f = await form_de(request)
    s = um(con, "SELECT * FROM selos WHERE codigo = ?", codigo.upper())
    motivo = int(f["motivo"]) if (f.get("motivo") or "").isdigit() else 0 if f.get("motivo") else 1
    descricao = (f.get("descricao") or "").strip()
    if not s or s["situacao"] == "cancelado":
        return voltar("/selos", erro="Selo inexistente ou já cancelado")
    if s["situacao"] == "reservado":
        return voltar(f"/selos/{codigo}", erro="Selo reservado à minuta de um ato em elaboração: ele volta ao estoque sozinho se a minuta mudar ou o ato for cancelado.")
    if s["situacao"] == "utilizado":
        return voltar(f"/selos/{codigo}", erro="Selo utilizado em ato selado não se cancela aqui: o ato fica no livro e se corrige por retificação, averbação ou revogação. A baixa excepcional depende de decisão do oficial.")
    if motivo not in selos.MOTIVOS_CANCELAMENTO or len(descricao) < 10:
        return voltar(f"/selos/{codigo}", erro="Escolha o motivo e descreva o ocorrido (mínimo de 10 caracteres)")
    serv = um(con, "SELECT * FROM serventia WHERE id = 1")
    try:
        with transacao(con):
            res = siex.cancelar(con, serv, [(s["id"], descricao, motivo)], u["id"])
            if res["ok"]:
                con.execute("UPDATE selos SET situacao = 'cancelado', cancelado_motivo = ? WHERE id = ?", (f"{motivo} – {descricao}", s["id"]))
            auditoria.registrar(con, "selo.cancelar", u, "selo", codigo, {"motivo": motivo, "descricao": descricao, "ok": res["ok"]}, ip_de(request))
    except siex.ErroSiex as e:
        return voltar(f"/selos/{codigo}", erro=str(e))
    if not res["ok"]:
        return voltar(f"/selos/{codigo}", erro=" | ".join(res["mensagens"]) or "O SIEX não confirmou o cancelamento")
    return voltar(f"/selos/{codigo}", ok="Selo cancelado.")


@router.get("/selos/{codigo}")
def rastreio(request: Request, codigo: str):
    con = con_de(request)
    u = exigir(request, "selo.ver")
    r = selos.rastrear(con, codigo)
    if not r:
        return voltar("/selos", erro=f"Selo {codigo} não encontrado nesta serventia")
    auditoria.registrar(con, "selo.rastrear", u, "selo", codigo, None, ip_de(request))
    return pagina(request, "selos/rastreio.html", r=r, catalogo=catalogo, SIT=selos.SITUACOES, TRANS=selos.TRANSMISSAO, STATUS=siex.STATUS,
                  MOTIVOS=selos.MOTIVOS_CANCELAMENTO, MOTIVOS_ISENCAO=emolumentos.MOTIVOS_ISENCAO, url_consulta=selos.url_consulta)


@router.get("/validar")
def validar(request: Request):
    """Consulta pública do selo. Mostra apenas dados não pessoais (LGPD: minimização)."""
    con = con_de(request)
    q = (request.query_params.get("selo") or "").strip().upper()
    cod = (request.query_params.get("codigo") or "").strip().upper()
    res = None
    if q:
        s = um(con, "SELECT s.*, a.tipo AS ato_tipo, a.concluido_em, a.livro, a.folha, a.numero_ato, a.situacao AS sit_ato FROM selos s LEFT JOIN atos a ON a.id = s.ato_id"
                    " WHERE s.codigo = ? AND s.situacao != 'disponivel'", q)
        if s:
            t = catalogo.tipo(s["ato_tipo"] or "")
            lote = um(con, "SELECT origem FROM selos_lotes WHERE id = ?", s["lote_id"])
            res = {"ok": True, "selo": s, "ato": t.nome if t else "", "valido": s["situacao"] == "utilizado" and s["sit_ato"] == "selado",
                   "simulado": bool(lote and lote["origem"].startswith("SIMULADO")), "url_tjrn": selos.url_consulta(s["codigo"]),
                   "status": siex.STATUS.get(s["status_siex"] or 0, "")}
        else:
            res = {"ok": False}
    return pagina(request, "validar.html", q=q, cod=cod, res=res)


@router.get("/integracoes")
def fila(request: Request):
    con = con_de(request)
    exigir(request, "integracao.ver")
    central = request.query_params.get("central", "")
    sit = request.query_params.get("situacao", "")
    sql, args = "SELECT * FROM integracoes WHERE 1=1", []
    if central:
        sql += " AND central = ?"
        args.append(central)
    if sit:
        sql += " AND situacao = ?"
        args.append(sit)
    itens = todos(con, sql + " ORDER BY id DESC LIMIT 200", *args)
    resumo = todos(con, "SELECT central, situacao, COUNT(*) n FROM integracoes GROUP BY central, situacao")
    return pagina(request, "integracoes/fila.html", itens=itens, CENTRAIS={s: c for s, c in integracoes.CENTRAIS.items() if competencias.central_ativa(servicos.serventia(con), s)}, SIT=integracoes.SITUACOES, central=central,
                  sit=sit, resumo=resumo, credenciado=integracoes.credenciado, modo=config.modo_integracoes)


@router.post("/integracoes/{iid}/reprocessar")
async def reprocessar(request: Request, iid: int):
    con = con_de(request)
    u = exigir(request, "integracao.gerir")
    await form_de(request)
    sit = integracoes.processar(con, iid)
    auditoria.registrar(con, "integracao.reprocessar", u, "integracao", iid, {"resultado": sit}, ip_de(request))
    return voltar("/integracoes", ok=f"Item {iid}: {integracoes.SITUACOES.get(sit, sit)}")


@router.post("/integracoes/{iid}/manual")
async def manual(request: Request, iid: int):
    con = con_de(request)
    u = exigir(request, "integracao.gerir")
    f = await form_de(request)
    proto = (f.get("protocolo_externo") or "").strip()
    if len(proto) < 3:
        return voltar("/integracoes", erro="Informe o número do protocolo/recibo fornecido pela central")
    integracoes.registrar_envio_manual(con, iid, proto[:120], u["login"])
    auditoria.registrar(con, "integracao.manual", u, "integracao", iid, {"protocolo_externo": proto}, ip_de(request))
    return voltar("/integracoes", ok="Envio manual registrado.")


@router.get("/integracoes/doi")
def doi_mes(request: Request, ano: int = 0, mes: int = 0, baixar: int = 0):
    """DOI do mês: relatório de pendências por ato e arquivo JSON para importar no DOI-Web."""
    from datetime import date as _d
    from fastapi.responses import Response
    from ..integracoes import doi
    con = con_de(request)
    u = exigir(request, "integracao.gerir")
    hoje = _d.today()
    if not ano or not mes:
        ano, mes = (hoje.year, hoje.month - 1) if hoje.month > 1 else (hoje.year - 1, 12)
    serv = um(con, "SELECT * FROM serventia WHERE id = 1")
    ibge = (serv["nfse_cod_municipio"] if serv and "nfse_cod_municipio" in serv.keys() else "") or ""
    conteudo, relatorio = doi.arquivo_do_mes(con, ano, mes, ibge)
    if baixar:
        auditoria.registrar(con, "doi.arquivo", u, "doi", f"{ano}-{mes:02d}", {"atos": len(relatorio)}, ip_de(request))
        return Response(conteudo, media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="doi-{ano}-{mes:02d}.json"'})
    prontas = sum(1 for r in relatorio if not r["pendencias"])
    return pagina(request, "integracoes/doi.html", ano=ano, mes=mes, relatorio=relatorio, prontas=prontas)
