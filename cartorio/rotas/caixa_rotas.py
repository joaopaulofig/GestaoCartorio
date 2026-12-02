"""Caixa: sessões, recebimentos vinculados a protocolos, estornos e conciliação."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Request

from .. import auditoria, balcao, caixa, servicos
from .. import validacao as v
from ..db import todos, transacao, um
from ..web import con_de, exigir, form_de, ip_de, pagina, voltar

router = APIRouter()


@router.get("/caixa")
def painel_caixa(request: Request):
    con = con_de(request)
    u = exigir(request, "caixa.operar")
    s = caixa.sessao_aberta(con, u["id"])
    resumo = caixa.resumo_sessao(con, s["id"]) if s else None
    q = (request.query_params.get("protocolo") or "").strip()
    prot = None
    saldo = None
    if q:
        prot = um(con, "SELECT p.*, pe.nome AS apresentante FROM protocolos p LEFT JOIN pessoas pe ON pe.id = p.apresentante_id WHERE p.numero = ? OR p.id = ?",
                  q, int(q) if q.isdigit() else -1)
        if prot:
            saldo = caixa.saldo_protocolo(con, prot["id"])
    pendentes = todos(con, "SELECT c.*, p.numero FROM cobrancas c JOIN protocolos p ON p.id = c.protocolo_id WHERE c.situacao = 'pendente' ORDER BY c.id LIMIT 30")
    return pagina(request, "caixa/painel.html", sessao=s, resumo=resumo, prot=prot, saldo=saldo, q=q, pendentes=pendentes, MEIOS=caixa.MEIOS,
                  pago_de=lambda cid: caixa.pago_da_cobranca(con, cid))


@router.post("/caixa/abrir")
async def abrir(request: Request):
    con = con_de(request)
    u = exigir(request, "caixa.operar")
    f = await form_de(request)
    try:
        sid = caixa.abrir(con, u["id"], v.para_centavos(f.get("saldo_inicial", "0")))
    except ValueError as e:
        return voltar("/caixa", erro=str(e))
    auditoria.registrar(con, "caixa.abrir", u, "sessao_caixa", sid, {"saldo_inicial": f.get("saldo_inicial")}, ip_de(request))
    return voltar("/caixa", ok="Caixa aberto.")


@router.post("/caixa/receber")
async def receber(request: Request):
    con = con_de(request)
    u = exigir(request, "caixa.operar")
    f = await form_de(request)
    s = caixa.sessao_aberta(con, u["id"])
    pid = int(f.get("protocolo_id", 0))
    volta = f"/caixa?protocolo={pid}"
    if not s:
        return voltar(volta, erro="Abra o caixa antes de receber.")
    try:
        valor = v.para_centavos(f.get("valor", ""))
        recebido = v.para_centavos(f["recebido"]) if (f.get("recebido") or "").strip() else 0
        troco = max(0, recebido - valor) if f.get("meio") == "dinheiro" else 0
        with transacao(con):
            pg = caixa.receber(con, s, pid, valor, f.get("meio", ""), f.get("comprovante", ""), u["id"], recebido)
            servicos.sincronizar_pagamentos(con, pid)
            auditoria.registrar(con, "caixa.receber", u, "pagamento", pg, {"protocolo": pid, "valor": valor, "meio": f.get("meio")}, ip_de(request))
    except ValueError as e:
        return voltar(volta, erro=str(e))
    nota_troco = f" TROCO a devolver ao cliente: {v.reais(troco)}." if troco else ""
    at = um(con, "SELECT id FROM atendimentos WHERE protocolo_id = ?", pid)
    if at:
        balcao.atualizar_situacao(con, at["id"])
        if um(con, "SELECT 1 FROM atendimentos WHERE id = ? AND situacao = 'pago'", at["id"]):
            return voltar(volta, ok=f"Pagamento de {v.reais(valor)} registrado. Atendimento de balcão quitado."+ nota_troco)
    return voltar(volta, ok=f"Pagamento de {v.reais(valor)} registrado e vinculado ao protocolo." + nota_troco)


@router.post("/caixa/estornar")
async def estornar(request: Request):
    con = con_de(request)
    u = exigir(request, "caixa.estornar")
    f = await form_de(request)
    s = caixa.sessao_aberta(con, u["id"])
    pg = um(con, "SELECT * FROM pagamentos WHERE id = ?", int(f.get("pagamento_id", 0)))
    volta = f"/protocolos/{pg['protocolo_id']}" if pg else "/caixa"
    if not s:
        return voltar(volta, erro="Abra o seu caixa para lançar o estorno.")
    try:
        with transacao(con):
            eid = caixa.estornar(con, s, pg["id"], f.get("motivo", ""), u["id"])
            servicos.sincronizar_pagamentos(con, pg["protocolo_id"])
            auditoria.registrar(con, "caixa.estornar", u, "pagamento", eid, {"original": pg["id"], "motivo": f.get("motivo")}, ip_de(request))
    except (ValueError, TypeError) as e:
        return voltar(volta, erro=str(e))
    return voltar(volta, ok="Estorno lançado. Atenção: o estorno não cancela selo nem ato já praticado.")


@router.post("/caixa/fechar")
async def fechar(request: Request):
    con = con_de(request)
    u = exigir(request, "caixa.operar")
    f = await form_de(request)
    s = caixa.sessao_aberta(con, u["id"])
    if not s:
        return voltar("/caixa", erro="Não há caixa aberto.")
    try:
        r = caixa.fechar(con, s["id"], v.para_centavos(f.get("saldo_informado", "0")), f.get("observacao", ""))
    except ValueError as e:
        return voltar("/caixa", erro=str(e))
    auditoria.registrar(con, "caixa.fechar", u, "sessao_caixa", s["id"], {"total": r["total"], "diferenca": r["diferenca"]}, ip_de(request))
    return voltar(f"/caixa/sessoes/{s['id']}", ok="Caixa fechado.")


@router.get("/caixa/sessoes/{sid}")
def sessao(request: Request, sid: int):
    con = con_de(request)
    u = exigir(request, "caixa.relatorios")
    r = caixa.resumo_sessao(con, sid)
    op = um(con, "SELECT nome FROM usuarios WHERE id = ?", r["sessao"]["operador_id"])
    return pagina(request, "caixa/sessao.html", r=r, operador=op, MEIOS=caixa.MEIOS)


@router.get("/caixa/relatorios")
def relatorios(request: Request):
    con = con_de(request)
    exigir(request, "caixa.relatorios")
    dia = v.ler_data(request.query_params.get("dia", "")) or date.today()
    conc = caixa.conciliacao_dia(con, dia)
    sessoes = todos(con, "SELECT sc.*, u.nome FROM sessoes_caixa sc JOIN usuarios u ON u.id = sc.operador_id WHERE substr(aberta_em,1,10) = ? ORDER BY sc.id", dia.isoformat())
    por_atr = todos(con, "SELECT a.atribuicao, COUNT(*) n, SUM(a.valor_total) v FROM atos a WHERE a.situacao = 'selado' AND substr(a.concluido_em,1,10) = ? GROUP BY a.atribuicao", dia.isoformat())
    return pagina(request, "caixa/relatorios.html", c=conc, sessoes=sessoes, por_atr=por_atr, dia=dia)
