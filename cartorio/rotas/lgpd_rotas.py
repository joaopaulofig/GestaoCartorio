"""LGPD: solicitações de titulares, incidentes, registro de operações e auditoria."""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Request

from .. import auditoria
from ..db import agora, todos, um
from ..web import con_de, exigir, form_de, ip_de, pagina, voltar

router = APIRouter()

TIPOS_SOLICITACAO = {
    "confirmacao": "Confirmação de tratamento (art. 18, I)",
    "acesso": "Acesso aos dados (art. 18, II)",
    "correcao": "Correção de dados (art. 18, III)",
    "eliminacao": "Eliminação de dados desnecessários ou tratados com consentimento (art. 18, IV e VI)",
    "informacao_compartilhamento": "Informação sobre compartilhamento (art. 18, VII)",
    "revogacao": "Revogação de consentimento (art. 18, IX)",
    "oposicao": "Oposição / revisão (art. 18, §2º; art. 20)",
}

# Registro das operações de tratamento (LGPD art. 37; Prov. CNJ 213/2026, art. 7º; Prov. CNJ 149/2023, LGPD nas serventias)
OPERACOES = [
    ("Prática de atos notariais e registrais", "Partes, apresentantes, declarantes, testemunhas: identificação, qualificação civil, endereço",
     "Cumprimento de obrigação legal e execução de competência pública (LGPD arts. 7º, II e III, e 23, §4º); Lei 8.935/1994; Lei 6.015/1973",
     "Permanente (livros e acervo – Lei 8.935/1994, art. 46)", "SIEX/TJRN, centrais nacionais obrigatórias, órgãos públicos por dever legal"),
    ("Cobrança de emolumentos e caixa", "Nome, CPF/CNPJ, valores, meio de pagamento, comprovantes",
     "Obrigação legal (lei estadual de emolumentos, legislação tributária)", "Prazo de guarda fiscal/contábil", "TJRN (FDJ), Fisco municipal (ISS)"),
    ("Selo digital e fiscalização", "Dados do ato, valores, selo; dados pessoais apenas os exigidos pelo SIEX",
     "Obrigação legal e regulatória (CN Extrajudicial TJRN)", "Conforme TJRN", "SIEX/TJRN, Corregedoria"),
    ("PLD/FTP", "Dados das partes e da operação, PEP, beneficiário final",
     "Obrigação legal (Lei 9.613/1998; Prov. CNJ 149/2023)", "5 anos (mínimo legal)", "COAF (sigilo; sem ciência às partes)"),
    ("Avisos sobre o andamento do serviço", "Telefone, e-mail, WhatsApp", "Consentimento (LGPD art. 7º, I), revogável a qualquer tempo",
     "Até a revogação ou o fim da finalidade", "Nenhum"),
    ("Controle de acesso e segurança", "Login, IP, data/hora, ações no sistema", "Obrigação regulatória (Prov. CNJ 213/2026, art. 10)",
     "Conforme Anexo II do Prov. CNJ 213/2026", "Corregedoria, quando requisitado"),
]


@router.get("/lgpd")
def painel(request: Request):
    con = con_de(request)
    exigir(request, "lgpd.gerir")
    sol = todos(con, "SELECT * FROM lgpd_solicitacoes ORDER BY situacao = 'aberta' DESC, prazo, id DESC LIMIT 100")
    inc = todos(con, "SELECT * FROM lgpd_incidentes ORDER BY id DESC LIMIT 50")
    return pagina(request, "lgpd/painel.html", solicitacoes=sol, incidentes=inc, TIPOS=TIPOS_SOLICITACAO, OPERACOES=OPERACOES,
                  hoje=date.today().isoformat())


@router.get("/lgpd/titular")
def relatorio_titular(request: Request):
    """Relatório de acessos aos dados de um titular (LGPD art. 18, VII; Prov. CNJ 213/2026): quem viu, alterou ou exportou, e quando."""
    import re
    con = con_de(request)
    u = exigir(request, "lgpd.gerir")
    q = (request.query_params.get("q") or "").strip()
    achados, eventos = [], []
    if q:
        digitos = re.sub(r"\D", "", q)
        if digitos:
            achados = todos(con, "SELECT id, nome, documento, anonimizada FROM pessoas WHERE REPLACE(REPLACE(REPLACE(documento,'.',''),'-',''),'/','') = ? LIMIT 20", digitos)
        if not achados:
            achados = todos(con, "SELECT id, nome, documento, anonimizada FROM pessoas WHERE nome LIKE ? ORDER BY nome LIMIT 20", f"%{q}%")
        ids = [str(p["id"]) for p in achados]
        if ids:
            eventos = todos(con, f"SELECT quando, login, acao, detalhes, entidade_id FROM auditoria WHERE entidade = 'pessoa' AND entidade_id IN ({','.join('?' * len(ids))})"
                                 " ORDER BY id DESC LIMIT 500", *ids)
        auditoria.registrar(con, "lgpd.relatorio_titular", u, "pessoa", ",".join(ids) or "-", {"consulta": "documento" if digitos else "nome"}, ip_de(request))
    return pagina(request, "lgpd/titular.html", q=q, achados=achados, eventos=eventos)


@router.post("/lgpd/solicitacoes")
async def nova_solicitacao(request: Request):
    con = con_de(request)
    u = exigir(request, "lgpd.gerir")
    f = await form_de(request)
    if f.get("tipo") not in TIPOS_SOLICITACAO or len((f.get("nome_titular") or "").strip()) < 3:
        return voltar("/lgpd", erro="Informe o titular e o tipo da solicitação")
    prazo = (date.today() + timedelta(days=15)).isoformat()  # LGPD art. 19, II: até 15 dias
    cur = con.execute("INSERT INTO lgpd_solicitacoes(nome_titular, documento, tipo, descricao, recebida_em, prazo, usuario_id) VALUES (?,?,?,?,?,?,?)",
                      (f["nome_titular"].strip()[:200], (f.get("documento") or "")[:20], f["tipo"], (f.get("descricao") or "")[:2000], agora(), prazo, u["id"]))
    auditoria.registrar(con, "lgpd.solicitacao", u, "lgpd_solicitacao", cur.lastrowid, {"tipo": f["tipo"]}, ip_de(request))
    return voltar("/lgpd", ok=f"Solicitação registrada. Prazo de resposta: {prazo[8:10]}/{prazo[5:7]}/{prazo[:4]}.")


@router.post("/lgpd/solicitacoes/{sid}/responder")
async def responder(request: Request, sid: int):
    con = con_de(request)
    u = exigir(request, "lgpd.gerir")
    f = await form_de(request)
    if len((f.get("resposta") or "").strip()) < 10:
        return voltar("/lgpd", erro="Descreva a resposta dada ao titular")
    con.execute("UPDATE lgpd_solicitacoes SET situacao = 'respondida', resposta = ?, respondida_em = ? WHERE id = ?",
                (f["resposta"].strip()[:4000], agora(), sid))
    auditoria.registrar(con, "lgpd.responder", u, "lgpd_solicitacao", sid, None, ip_de(request))
    return voltar("/lgpd", ok="Resposta registrada.")


@router.post("/lgpd/incidentes")
async def incidente(request: Request):
    con = con_de(request)
    u = exigir(request, "lgpd.gerir")
    f = await form_de(request)
    if len((f.get("descricao") or "").strip()) < 10:
        return voltar("/lgpd", erro="Descreva o incidente")
    cur = con.execute("INSERT INTO lgpd_incidentes(descricao, detectado_em, gravidade, dados_afetados, medidas, usuario_id) VALUES (?,?,?,?,?,?)",
                      (f["descricao"].strip()[:4000], agora(), f.get("gravidade", "baixa"), (f.get("dados_afetados") or "")[:2000],
                       (f.get("medidas") or "")[:4000], u["id"]))
    auditoria.registrar(con, "lgpd.incidente", u, "lgpd_incidente", cur.lastrowid, {"gravidade": f.get("gravidade")}, ip_de(request))
    msg = "Incidente registrado."
    if f.get("gravidade") in ("alta", "critica"):
        msg += " Risco relevante: comunique a ANPD e a Corregedoria nos prazos (LGPD art. 48; Prov. CNJ 213/2026, arts. 7º e 11)."
    return voltar("/lgpd", ok=msg)


@router.post("/lgpd/incidentes/{iid}/atualizar")
async def atualizar_incidente(request: Request, iid: int):
    con = con_de(request)
    u = exigir(request, "lgpd.gerir")
    f = await form_de(request)
    campos = {"situacao": f.get("situacao", "aberto")}
    if f.get("anpd") == "1":
        campos["comunicado_anpd"] = agora()
    if f.get("corregedoria") == "1":
        campos["comunicado_corregedoria"] = agora()
    if f.get("medidas"):
        campos["medidas"] = f["medidas"][:4000]
    con.execute(f"UPDATE lgpd_incidentes SET {', '.join(k + ' = ?' for k in campos)} WHERE id = ?", list(campos.values()) + [iid])
    auditoria.registrar(con, "lgpd.incidente_atualizar", u, "lgpd_incidente", iid, campos, ip_de(request))
    return voltar("/lgpd", ok="Incidente atualizado.")


@router.get("/auditoria")
def ver_auditoria(request: Request):
    con = con_de(request)
    exigir(request, "auditoria.ver")
    q = (request.query_params.get("q") or "").strip()
    sql, args = "SELECT * FROM auditoria WHERE 1=1", []
    if q:
        sql += " AND (acao LIKE ? OR login LIKE ? OR entidade_id = ? OR detalhes LIKE ?)"
        args += [f"%{q}%", f"%{q}%", q, f"%{q}%"]
    eventos = todos(con, sql + " ORDER BY id DESC LIMIT 300", *args)
    integra = None
    if request.query_params.get("verificar") == "1":
        integra = auditoria.verificar_cadeia(con)
    return pagina(request, "lgpd/auditoria.html", eventos=eventos, q=q, integra=integra,
                  total=um(con, "SELECT COUNT(*) n FROM auditoria")["n"])
