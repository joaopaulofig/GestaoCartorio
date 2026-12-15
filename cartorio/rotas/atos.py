"""Protocolos e o passo a passo dos atos."""
from __future__ import annotations

import hashlib
import json
import re

from fastapi import APIRouter, Request, UploadFile
from fastapi.responses import FileResponse

from .. import seguranca, competencias, qualificacao, notas, auditoria, caixa, catalogo, certidoes, emolumentos, nfse, selos, servicos, vinculos
from .. import validacao as v
from ..catalogo.base import ESTADOS_REQUISITO, MOTIVOS_GERAIS, ativo, preencher_modelo, validar_etapa
from ..config import config
from ..db import agora, todos, um
from ..seguranca import atua_em, pode
from ..web import MSG_COMPETENCIA, Proibido, con_de, exigir, form_de, ip_de, pagina, voltar

router = APIRouter()

TIPOS_ANEXO = {"application/pdf", "image/jpeg", "image/png", "image/tiff"}
MAX_ANEXO = 15 * 1024 * 1024


def _ato_e_tipo(request, ato_id: int, permissao: str = "protocolo.ver"):
    con = con_de(request)
    ato = servicos.ler_ato(con, ato_id)
    u = exigir(request, permissao, ato["atribuicao"])
    return con, u, ato, catalogo.tipo(ato["tipo"])


# ------------------------------------------------------------------ protocolos

@router.get("/protocolos")
def protocolos(request: Request):
    con = con_de(request)
    u = exigir(request, "protocolo.ver")
    sit = request.query_params.get("situacao", "aberto")
    atr = request.query_params.get("atribuicao", "")
    sql = "SELECT p.*, pe.nome AS apresentante, (SELECT COUNT(*) FROM atos a WHERE a.protocolo_id = p.id) AS n_atos FROM protocolos p LEFT JOIN pessoas pe ON pe.id = p.apresentante_id WHERE 1=1"
    args: list = []
    if sit:
        sql += " AND p.situacao = ?"
        args.append(sit)
    if atr:
        sql += " AND p.atribuicao = ?"
        args.append(atr)
    ativas = [a for a in competencias.ativas(servicos.serventia(con)) if seguranca.atua_em(u, a)]
    sql += f" AND p.atribuicao IN ({','.join('?' * len(ativas))})"
    args += ativas
    lista = todos(con, sql + " ORDER BY p.id DESC LIMIT 200", *args)
    return pagina(request, "protocolos/lista.html", lista=lista, sit=sit, atr=atr)


@router.get("/protocolos/novo")
def novo_protocolo_form(request: Request):
    exigir(request, "protocolo.criar")
    atr = request.query_params.get("atribuicao", "")
    if atr and not competencias.ativa(servicos.serventia(con_de(request)), atr):
        raise Proibido(MSG_COMPETENCIA)
    return pagina(request, "protocolos/novo.html", atribuicao=request.query_params.get("atribuicao", ""),
                  tipo=request.query_params.get("tipo", ""), catalogo=catalogo)


@router.post("/protocolos/novo")
async def novo_protocolo(request: Request):
    con = con_de(request)
    u = exigir(request, "protocolo.criar")
    f = await form_de(request)
    atr = f.get("atribuicao", "")
    if not atua_em(u, atr):
        raise Proibido("Você não está habilitado(a) para esta atribuição.")
    tipo_pedido = f.get("tipo", "")
    if tipo_pedido and (not catalogo.tipo(tipo_pedido) or catalogo.tipo(tipo_pedido).atribuicao != atr):
        return voltar("/protocolos/novo?atribuicao=" + atr, erro="O ato escolhido não é da competência selecionada. Escolha um ato da lista.")
    apres = int(f["apresentante_id"]) if (f.get("apresentante_id") or "").isdigit() else None
    if not apres:
        return voltar("/protocolos/novo?atribuicao=" + atr, erro="Selecione o apresentante (busque pelo nome ou CPF/CNPJ, ou cadastre).")
    pid = servicos.abrir_protocolo(con, u, atr, apres, f.get("descricao", ""), ip_de(request))
    tipo = f.get("tipo", "")
    if tipo and catalogo.tipo(tipo):
        aid = servicos.criar_ato(con, u, pid, tipo, ip_de(request))
        return voltar(_inicio_do_fluxo(con, aid), ok="Protocolo aberto. Siga as 7 etapas do serviço.")
    return voltar(f"/protocolos/{pid}", ok="Protocolo aberto.")


@router.get("/protocolos/{pid}")
def protocolo(request: Request, pid: int):
    con = con_de(request)
    p = um(con, "SELECT p.*, pe.nome AS apresentante, pe.documento AS apresentante_doc FROM protocolos p LEFT JOIN pessoas pe ON pe.id = p.apresentante_id WHERE p.id = ?", pid)
    if not p:
        return voltar("/protocolos", erro="Protocolo não encontrado")
    exigir(request, "protocolo.ver", p["atribuicao"])
    atos = todos(con, "SELECT * FROM atos WHERE protocolo_id = ? ORDER BY id", pid)
    selos_ = todos(con, "SELECT * FROM selos WHERE protocolo_id = ? ORDER BY codigo", pid)
    cobs = todos(con, "SELECT * FROM cobrancas WHERE protocolo_id = ? ORDER BY id", pid)
    pags = todos(con, "SELECT pg.*, u.nome AS operador FROM pagamentos pg LEFT JOIN usuarios u ON u.id = pg.usuario_id WHERE protocolo_id = ? ORDER BY pg.id", pid)
    integ = todos(con, "SELECT * FROM integracoes WHERE protocolo_id = ? ORDER BY id", pid)
    prazos = {a["id"]: servicos.prazos_ri(a, con) for a in atos if a["tipo"] == "RI-PREN"}
    return pagina(request, "protocolos/detalhe.html", p=p, atos=atos, selos=selos_, cobrancas=cobs, pagamentos=pags, integracoes=integ,
                  saldo=caixa.saldo_protocolo(con, pid), tipos=catalogo.por_atribuicao(p["atribuicao"]), catalogo=catalogo, prazos=prazos,
                  notas_pendentes=len(nfse.atos_emitiveis(con, pid)),
                  documentos=todos(con, "SELECT an.*, a.tipo AS ato_tipo, u.nome AS enviado_nome FROM anexos an JOIN atos a ON a.id = an.ato_id"
                                        " LEFT JOIN usuarios u ON u.id = an.enviado_por WHERE a.protocolo_id = ? ORDER BY an.id", pid)
                  + todos(con, "SELECT d.id, d.nome, d.sha256, d.tamanho, d.enviado_em, 'Procedimento' AS item, pr.tipo AS ato_tipo, u.nome AS enviado_nome,"
                               " 1 AS do_procedimento FROM documentos d JOIN procedimentos pr ON pr.id = d.procedimento_id JOIN atos a ON a.id = pr.ato_id"
                               " LEFT JOIN usuarios u ON u.id = d.enviado_por WHERE a.protocolo_id = ? ORDER BY d.id", pid),
                  pago_de=lambda cid: caixa.pago_da_cobranca(con, cid))


@router.post("/protocolos/{pid}/atos")
async def adicionar_ato(request: Request, pid: int):
    con = con_de(request)
    u = exigir(request, "protocolo.criar")
    f = await form_de(request)
    aid = servicos.criar_ato(con, u, pid, f.get("tipo", ""), ip_de(request))
    return voltar(_inicio_do_fluxo(con, aid))


@router.get("/protocolos/{pid}/recibo")
def recibo(request: Request, pid: int):
    con = con_de(request)
    p = um(con, "SELECT p.*, pe.nome AS apresentante, pe.documento AS apresentante_doc FROM protocolos p LEFT JOIN pessoas pe ON pe.id = p.apresentante_id WHERE p.id = ?", pid)
    if not p:
        return voltar("/protocolos", erro="Protocolo não encontrado")
    exigir(request, "protocolo.ver", p["atribuicao"])
    cobs = todos(con, "SELECT * FROM cobrancas WHERE protocolo_id = ? AND situacao IN ('pendente','paga') ORDER BY id", pid)
    memorias = [(c, json.loads(c["memoria"])) for c in cobs]
    pags = todos(con, "SELECT * FROM pagamentos WHERE protocolo_id = ? ORDER BY id", pid)
    selos_ = todos(con, "SELECT s.*, a.tipo AS ato_tipo, (SELECT origem LIKE 'SIMULADO%' FROM selos_lotes l WHERE l.id = s.lote_id) AS lote_simulado FROM selos s JOIN atos a ON a.id = s.ato_id WHERE s.protocolo_id = ? ORDER BY s.ato_id, s.ordem", pid)
    atos = todos(con, "SELECT * FROM atos WHERE protocolo_id = ? ORDER BY id", pid)
    return pagina(request, "docs/recibo.html", p=p, memorias=memorias, pagamentos=pags, selos=selos_, atos=atos,
                  saldo=caixa.saldo_protocolo(con, pid), catalogo=catalogo)


# ------------------------------------------------------------------ passo a passo

def _inicio_do_fluxo(con, aid: int) -> str:
    """Todo serviço (menos o balcão) começa e segue pelo fluxo de 7 etapas; o passo a passo do ato é só um formulário dentro dele."""
    from .. import fluxo
    p = fluxo.proc_do_ato(con, aid)
    return f"/procedimentos/{p['id']}/fluxo/1" if p else f"/atos/{aid}/revisao"


def _do_balcao(con, a):
    if a["tipo"] in catalogo.TIPOS_BALCAO:
        at = um(con, "SELECT id FROM atendimentos WHERE protocolo_id = ?", a["protocolo_id"])
        return voltar(f"/balcao/{at['id']}" if at else "/balcao")
    return None


@router.get("/atos/{aid}")
def ato(request: Request, aid: int):
    con, u, a, t = _ato_e_tipo(request, aid)
    if (r := _do_balcao(con, a)) is not None:
        return r
    return voltar(_inicio_do_fluxo(con, aid))


def _ctx_etapa(con, a, t, idx: int, erros=None):
    dados = servicos.dados_de(a)
    check = servicos.checklist_de(a)
    status = []
    for i in range(len(t.etapas)):
        if i < a["etapa"]:
            status.append("ok" if not validar_etapa(t, i, dados, check) else "pendente")
        else:
            status.append("atual" if i == idx else "futura")
    anexos = todos(con, "SELECT * FROM anexos WHERE ato_id = ? ORDER BY id", a["id"])
    from .. import fluxo
    proc = fluxo.proc_do_ato(con, a["id"])
    fase = fluxo.fase_da_etapa(t, idx)
    flow = dict(p=proc, st=fluxo.situacao(con, proc), n=fase, fase=fase, telas=fluxo.telas_da_fase(t, fase)) if proc else dict(p=None, st=None, n=2, fase=2, telas=[])
    return dict(**flow, a=a, t=t, idx=idx, etapa=t.etapas[idx], dados=dados, check=check, erros=erros or [], status=status,
                ESTADOS=ESTADOS_REQUISITO, ativo=ativo, anexos=anexos, importar=notas.aplica(t.codigo),
                automaticos=vinculos.automaticos(t.codigo))


@router.get("/atos/{aid}/etapa/{idx}")
def etapa_form(request: Request, aid: int, idx: int):
    con, u, a, t = _ato_e_tipo(request, aid)
    if not 0 <= idx < len(t.etapas):
        return voltar(f"/atos/{aid}/revisao")
    if idx > a["etapa"]:
        return voltar(f"/atos/{aid}/etapa/{a['etapa']}", erro="Conclua as etapas anteriores primeiro.")
    erros = validar_etapa(t, idx, servicos.dados_de(a), servicos.checklist_de(a)) if idx < a["etapa"] else []
    return pagina(request, "atos/etapa.html", editavel=a["situacao"] == "rascunho" and pode(u, "ato.editar"),
                  **_ctx_etapa(con, a, t, idx, erros))


@router.post("/atos/{aid}/etapa/{idx}")
async def etapa_salvar(request: Request, aid: int, idx: int):
    con, u, a, t = _ato_e_tipo(request, aid, "ato.editar")
    f = await form_de(request)
    erros = servicos.salvar_etapa(con, u, aid, idx, f, ip_de(request))
    a = servicos.ler_ato(con, aid)
    if erros:
        return pagina(request, "atos/etapa.html", editavel=True, **_ctx_etapa(con, a, t, idx, erros))
    if f.get("acao") == "salvar":
        return voltar(f"/atos/{aid}/etapa/{idx}", ok="Etapa salva.")
    from .. import fluxo
    fase = fluxo.fase_da_etapa(t, idx)
    if idx + 1 < len(t.etapas) and fluxo.fase_da_etapa(t, idx + 1) == fase:
        return voltar(f"/atos/{aid}/etapa/{idx + 1}", ok=f"“{t.etapas[idx].titulo}” concluído.")
    proc = fluxo.proc_do_ato(con, aid)
    return voltar(f"/procedimentos/{proc['id']}/fluxo/{fase}" if proc else f"/atos/{aid}/revisao", ok=f"“{t.etapas[idx].titulo}” concluído.")


@router.post("/atos/{aid}/anexos")
async def anexar(request: Request, aid: int, arquivo: UploadFile):
    con, u, a, t = _ato_e_tipo(request, aid, "ato.editar")
    form = await request.form()
    if form.get("csrf") != request.state.sessao["csrf"]:
        raise Proibido("Formulário expirado (CSRF).")
    conteudo = await arquivo.read(MAX_ANEXO + 1)
    volta = request.headers.get("referer", f"/atos/{aid}/revisao").split("?")[0]
    if len(conteudo) > MAX_ANEXO:
        return voltar(volta, erro="Arquivo maior que 15 MB.")
    tipo = arquivo.content_type or ""
    if tipo not in TIPOS_ANEXO:
        return voltar(volta, erro="Envie PDF, JPG, PNG ou TIFF.")
    if not v.conteudo_confere(tipo, conteudo):
        return voltar(volta, erro="O conteúdo do arquivo não corresponde ao formato informado (PDF, JPG, PNG ou TIFF).")
    sha = hashlib.sha256(conteudo).hexdigest()
    pasta = config.banco.parent / "anexos" / str(aid)
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / f"{sha}.{tipo.split('/')[-1]}"
    destino.write_bytes(conteudo)
    nome = re.sub(r"[^\w.\- ]", "_", arquivo.filename or "documento")[:120]
    con.execute("INSERT INTO anexos(ato_id, item, nome, sha256, tamanho, tipo, caminho, enviado_por, enviado_em) VALUES (?,?,?,?,?,?,?,?,?)",
                (aid, str(form.get("item", ""))[:60], nome, sha, len(conteudo), tipo, str(destino), u["id"], agora()))
    servicos.evento(con, aid, u, "anexo", f"{nome} (SHA-256 {sha[:16]}…)")
    auditoria.registrar(con, "ato.anexo", u, "ato", aid, {"nome": nome, "sha256": sha}, ip_de(request))
    return voltar(volta, ok="Documento anexado com registro de integridade (SHA-256).")


@router.get("/anexos/{anexo_id}")
def baixar_anexo(request: Request, anexo_id: int):
    con = con_de(request)
    an = um(con, "SELECT * FROM anexos WHERE id = ?", anexo_id)
    if not an:
        return voltar("/", erro="Anexo não encontrado")
    a = servicos.ler_ato(con, an["ato_id"])
    u = exigir(request, "protocolo.ver", a["atribuicao"])
    auditoria.registrar(con, "ato.anexo_baixar", u, "anexo", anexo_id, None, ip_de(request))
    return FileResponse(an["caminho"], media_type=an["tipo"], filename=an["nome"])


@router.get("/atos/{aid}/revisao")
def revisao(request: Request, aid: int):
    con, u, a, t = _ato_e_tipo(request, aid)
    if (r := _do_balcao(con, a)) is not None:
        return r
    dados = servicos.dados_de(a)
    check = servicos.checklist_de(a)
    pend = servicos.pendencias(a)
    memoria, erro_calculo = None, ""
    try:
        memoria = json.loads(a["memoria"]) if a["memoria"] else servicos.calcular(con, a)
    except ValueError as e:
        erro_calculo = str(e)
        if a["situacao"] == "rascunho":
            pend.setdefault(len(t.etapas) - 1, []).append(str(e))
    servicos_tab = {l["servico"] for l in (memoria or {}).get("lancamentos", [])}
    redutores = [(k, nome) for k, (nome, faixas) in emolumentos.REDUTORES.items()
                 if k != 16 and any(emolumentos.no_intervalo(sv, faixas) for sv in servicos_tab)]
    motivos = sorted(set(MOTIVOS_GERAIS + list(t.gratuidades)))
    cob = um(con, "SELECT * FROM cobrancas WHERE ato_id = ? AND situacao IN ('pendente','paga')", aid)
    eventos = todos(con, "SELECT e.*, us.nome FROM ato_eventos e LEFT JOIN usuarios us ON us.id = e.usuario_id WHERE ato_id = ? ORDER BY e.id", aid)
    selos_ = todos(con, "SELECT * FROM selos WHERE ato_id = ? ORDER BY codigo", aid)
    integ = todos(con, "SELECT * FROM integracoes WHERE ato_id = ? ORDER BY id", aid)
    conferente = um(con, "SELECT nome FROM usuarios WHERE id = ?", a["conferido_por"]) if a["conferido_por"] else None
    p = um(con, "SELECT * FROM protocolos WHERE id = ?", a["protocolo_id"])
    if notas.aplica(t.codigo):
        lav_ = notas.lavratura(con, aid)
        minuta = lav_["texto"] if lav_ else notas.texto_minuta(con, a, dados)
    else:
        minuta = preencher_modelo(certidoes.modelo(t.codigo, dados, t.documento), certidoes.preparar_dados(dados, servicos.serventia(con))) if t.documento else ""
    return pagina(request, "atos/revisao.html", a=a, t=t, dados=dados, check=check, pend=pend, memoria=memoria, cob=cob,
                  pago=caixa.pago_da_cobranca(con, cob["id"]) if cob else 0, eventos=eventos, selos=selos_, integracoes=integ,
                  conferente=conferente, p=p, minuta=minuta, ESTADOS=ESTADOS_REQUISITO, ativo=ativo, erro_calculo=erro_calculo,
                  redutores=redutores, motivos=motivos, MOTIVOS_ISENCAO=emolumentos.MOTIVOS_ISENCAO, TRANS=selos.TRANSMISSAO,
                  serventia=servicos.serventia(con), notas_tipo=notas.aplica(t.codigo),
                  verificacao=notas.verificar(con, a) if notas.aplica(t.codigo) and a["situacao"] != "selado" else [],
                  lavratura=notas.lavratura(con, aid), TIPOS_TRASLADO=notas.TIPOS_TRASLADO,
                  traslados=todos(con, "SELECT * FROM notas_traslados WHERE ato_id = ? ORDER BY id", aid),
                  anexos=todos(con, "SELECT * FROM anexos WHERE ato_id = ?", aid),
                  qualif=qualificacao.pendencias(con, a) if a["situacao"] == "rascunho" else [],
                  proc_qualif=um(con, "SELECT id FROM procedimentos WHERE ato_id = ?", aid))


@router.post("/atos/{aid}/enviar")
async def enviar(request: Request, aid: int):
    con, u, a, t = _ato_e_tipo(request, aid, "ato.editar")
    await form_de(request)
    servicos.enviar_conferencia(con, u, aid, ip_de(request))
    return voltar(f"/atos/{aid}/revisao", ok="Enviado para conferência.")


@router.post("/atos/{aid}/conferir")
async def conferir(request: Request, aid: int):
    con, u, a, t = _ato_e_tipo(request, aid, "ato.conferir")
    f = await form_de(request)
    if f.get("confirmo") != "1":
        return voltar(f"/atos/{aid}/revisao", erro="Marque a declaração de conferência para aprovar.")
    opcoes = {"redutor": f.get("redutor") or None, "redutor_fundamento": f.get("redutor_fundamento", ""), "adicionais": []}
    try:
        opcoes["cortesia_pct"] = float((f.get("cortesia_pct") or "0").replace(",", "."))
        if (f.get("adicional_valor") or "").strip():
            opcoes["adicionais"] = [{"descricao": (f.get("adicional_descricao") or "Despesa adicional").strip(),
                                     "valor": v.para_centavos(f.get("adicional_valor"))}]
    except ValueError:
        return voltar(f"/atos/{aid}/revisao", erro="Valor de cortesia ou de despesa adicional inválido")
    servicos.conferir(con, u, aid, f.get("motivo_isencao") or None, f.get("fundamento", ""), ip_de(request), opcoes)
    a = servicos.ler_ato(con, aid)
    msg = "Conferido. Cobrança enviada ao caixa." if a["situacao"] == "aguardando_pagamento" else "Conferido. Ato gratuito pronto para selar."
    return voltar(f"/atos/{aid}/revisao", ok=msg)


@router.post("/atos/{aid}/devolver")
async def devolver(request: Request, aid: int):
    con, u, a, t = _ato_e_tipo(request, aid, "ato.conferir")
    f = await form_de(request)
    servicos.devolver(con, u, aid, f.get("motivo", ""), ip_de(request))
    return voltar(f"/atos/{aid}/revisao", ok="Ato devolvido para correção.")


@router.post("/atos/{aid}/selar")
async def selar(request: Request, aid: int):
    con, u, a, t = _ato_e_tipo(request, aid, "ato.selar")
    f = await form_de(request)
    usados = servicos.selar(con, u, aid, ip_de(request), leitura_confirmada=f.get("leitura") == "1")
    return voltar(f"/atos/{aid}/revisao", ok=("Ato selado: " + ", ".join(usados)) if usados else "Ato concluído.")


@router.post("/atos/{aid}/cancelar")
async def cancelar(request: Request, aid: int):
    con, u, a, t = _ato_e_tipo(request, aid, "ato.cancelar")
    f = await form_de(request)
    tinha_selo = con.execute("SELECT 1 FROM selos WHERE ato_id = ? AND situacao = 'utilizado'", (aid,)).fetchone()
    servicos.cancelar(con, u, aid, f.get("motivo", ""), ip_de(request), int(f.get("motivo_siex") or 2))
    return voltar(f"/atos/{aid}/revisao", ok="Ato cancelado." + (" Os selos foram cancelados e comunicados ao SIEX." if tinha_selo else ""))


@router.get("/atos/{aid}/documento")
def documento(request: Request, aid: int):
    con, u, a, t = _ato_e_tipo(request, aid)
    if a["situacao"] != "selado":
        return voltar(f"/atos/{aid}/revisao", erro="O documento definitivo só é emitido após a selagem. Use a minuta na revisão.")
    dados = servicos.dados_de(a)
    selos_ = todos(con, "SELECT s.*, (SELECT origem LIKE 'SIMULADO%' FROM selos_lotes l WHERE l.id = s.lote_id) AS lote_simulado FROM selos s WHERE ato_id = ? ORDER BY ordem, id", aid)
    memoria = json.loads(a["memoria"]) if a["memoria"] else None
    auditoria.registrar(con, "ato.documento", u, "ato", aid, None, ip_de(request))
    return pagina(request, "docs/documento.html", a=a, t=t, texto=(notas.lavratura(con, aid)["texto"] if notas.aplica(t.codigo) and notas.lavratura(con, aid) else preencher_modelo(certidoes.modelo(t.codigo, dados, t.documento), certidoes.preparar_dados(dados, servicos.serventia(con)))), selos=selos_, memoria=memoria,
                  p=um(con, "SELECT * FROM protocolos WHERE id = ?", a["protocolo_id"]),
                  conferente=um(con, "SELECT nome FROM usuarios WHERE id = ?", a["conferido_por"]))
