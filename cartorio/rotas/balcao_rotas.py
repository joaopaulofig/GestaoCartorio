"""Balcão de firmas e autenticações: telas do atendimento."""
from __future__ import annotations

import json

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse

from .. import auditoria, balcao, caixa, catalogo, servicos
from .. import validacao as v
from ..catalogo import balcao as cb
from ..db import todos, um
from ..seguranca import pode
from ..web import Proibido, con_de, exigir, form_de, ip_de, pagina, voltar

router = APIRouter()


def _ctx():
    return {"SIT": balcao.SITUACOES, "ESPECIES": cb.ESPECIES, "ESPECIES_AUT": cb.ESPECIES_AUTENTICACAO, "SERVICOS": balcao.SERVICOS_PEDIDO,
            "UFS": balcao.UFS, "COM_TERMO": cb.ESPECIES_COM_TERMO, "MAX_PARTES": cb.MAX_PARTES_POR_SELO}


async def _arquivos(request: Request, campo: str) -> list[tuple[bytes, str, str]]:
    form = await request.form()
    lista = []
    for arq in form.getlist(campo):
        if hasattr(arq, "read") and getattr(arq, "filename", ""):
            conteudo = await arq.read(balcao.MAX_DIGITALIZACAO + 1)
            if conteudo:
                lista.append((conteudo, arq.filename, arq.content_type or ""))
    for conteudo, _, tipo in lista:
        if len(conteudo) > balcao.MAX_DIGITALIZACAO:
            raise servicos.ErroFluxo("Arquivo maior que 15 MB")
        if tipo not in balcao.TIPOS_DIGITALIZACAO:
            raise servicos.ErroFluxo("Digitalize em PDF, JPG, PNG ou TIFF")
    return lista


@router.get("/balcao")
def inicio(request: Request):
    con = con_de(request)
    exigir(request, "protocolo.criar", "notas")
    q = (request.query_params.get("q") or "").strip()
    pessoas = balcao.buscar_pessoas(con, q) if q else []
    return pagina(request, "balcao/inicio.html", q=q, pessoas=pessoas, faltando=balcao.faltando_nf, atendimentos=balcao.lista(con),
                  doc_digitado=v.so_digitos(q) if len(v.so_digitos(q)) in (11, 14) else "", **_ctx())


@router.get("/balcao/cliente")
def cliente_form(request: Request):
    con = con_de(request)
    exigir(request, "pessoa.editar")
    pid = request.query_params.get("pessoa_id", "")
    q = (request.query_params.get("q") or "").strip()
    p = dict(um(con, "SELECT * FROM pessoas WHERE id = ?", int(pid))) if pid.isdigit() else {}
    if not p:
        dig = v.so_digitos(q)
        p = {"tipo": "PJ" if len(dig) == 14 else "PF", "documento": v.formatar_documento(dig) if len(dig) in (11, 14) else "",
             "nome": "" if dig and len(dig) >= 11 else q, "uf": "RN", "municipio": servicos.serventia(con)["municipio"]}
    return pagina(request, "balcao/cliente.html", p=p, faltando=balcao.faltando_nf(p) if p.get("id") else [], **_ctx())


@router.post("/balcao/cliente")
async def cliente_salvar(request: Request):
    con = con_de(request)
    u = exigir(request, "protocolo.criar", "notas")
    exigir(request, "pessoa.editar")
    f = await form_de(request)
    pid = int(f["pessoa_id"]) if str(f.get("pessoa_id") or "").isdigit() else None
    try:
        pid = balcao.salvar_pessoa(con, u, f, pid, ip=ip_de(request))
    except servicos.ErroFluxo as e:
        r = pagina(request, "balcao/cliente.html", p={**f, "id": pid}, erro=str(e), faltando=[], **_ctx())
        r.status_code = 422
        return r
    aid = balcao.abrir(con, u, pid, ip_de(request))
    return voltar(f"/balcao/{aid}", ok="Atendimento aberto. Escolha os serviços e as quantidades.")


@router.post("/balcao/abrir")
async def abrir(request: Request):
    con = con_de(request)
    u = exigir(request, "protocolo.criar", "notas")
    f = await form_de(request)
    pid = int(f.get("pessoa_id") or 0)
    p = um(con, "SELECT * FROM pessoas WHERE id = ?", pid)
    if balcao.faltando_nf(p):
        return voltar(f"/balcao/cliente?pessoa_id={pid}", erro="Complete os dados obrigatórios para a nota fiscal")
    aid = balcao.abrir(con, u, pid, ip_de(request))
    return voltar(f"/balcao/{aid}", ok="Atendimento aberto. Escolha os serviços e as quantidades.")


def _tela(request: Request, aid: int, **extra):
    con = con_de(request)
    u = exigir(request, "protocolo.ver", "notas")
    balcao.atualizar_situacao(con, aid)
    a = balcao.ler(con, aid)
    cliente = um(con, "SELECT * FROM pessoas WHERE id = ?", a["pessoa_id"])
    r = balcao.rascunho(a)
    cq = (request.query_params.get("cq") or "").strip()
    cartoes = balcao.buscar_cartoes(con, cq) if cq else []
    termos = {t["id"]: t for t in todos(con, "SELECT * FROM termos_comparecimento WHERE atendimento_id = ?", aid)}
    itens = balcao.itens(con, aid)
    selos_por_ato = {}
    for s in todos(con, "SELECT s.*, (SELECT origem LIKE 'SIMULADO%' FROM selos_lotes l WHERE l.id = s.lote_id) AS lote_simulado FROM selos s"
                        " WHERE s.protocolo_id = ? ORDER BY s.ato_id, s.ordem", a["protocolo_id"]):
        selos_por_ato.setdefault(s["ato_id"], []).append(s)
    pedido = json.loads(a["pedido"] or "{}")
    sq = (request.query_params.get("sq") or "").strip()
    sigs = balcao.signatarios(con, a)
    ja = {x["pessoa"]["id"] for x in sigs}
    achados = [p for p in balcao.buscar_pessoas(con, sq) if p["id"] not in ja] if sq else []
    saldo = caixa.saldo_protocolo(con, a["protocolo_id"])
    sessao = caixa.sessao_aberta(con, u["id"]) if pode(u, "caixa.operar") else None
    return pagina(request, "balcao/atendimento.html", a=a, cliente=cliente, r=r, cq=cq, cartoes=cartoes, termos=termos, itens=itens,
                  sigs=sigs, sq=sq, pend_dig=balcao.pendentes_digitalizacao(con, aid), achados=achados, restante=balcao.restante(con, a), doc_sq=v.so_digitos(sq) if len(v.so_digitos(sq)) == 11 else "",
                  selos_por_ato=selos_por_ato, pedido=pedido, realizados=balcao.realizados(con, aid), total=balcao.total(con, aid),
                  saldo=saldo, sessao=sessao, MEIOS=caixa.MEIOS, catalogo=catalogo, dados=servicos.dados_de,
                  digitalizacoes=todos(con, "SELECT * FROM digitalizacoes WHERE atendimento_id = ? ORDER BY id", aid),
                  outra=request.query_params.get("outra") == "1", etiqueta=request.query_params.get("etiqueta", ""), **_ctx(), **extra)


@router.get("/balcao/{aid}")
def atendimento(request: Request, aid: int):
    return _tela(request, aid)


@router.post("/balcao/{aid}/previa")
async def previa(request: Request, aid: int):
    con = con_de(request)
    exigir(request, "protocolo.criar", "notas")
    f = await form_de(request)
    a = balcao.ler(con, aid)
    pedido = balcao.pedido_com_ficha(con, a, balcao.ler_pedido(f))
    try:
        balcao.exigir_pessoas(a, pedido)
        pv = balcao.previa(con, pedido)
    except servicos.ErroFluxo as e:
        return voltar(f"/balcao/{aid}#pessoas", erro=str(e))
    return _tela(request, aid, previa=pv, pedido_novo=pedido)


@router.get("/balcao/{aid}/previa")
def previa_get(request: Request, aid: int):
    return voltar(f"/balcao/{aid}")


@router.post("/balcao/{aid}/signatario")
async def incluir_signatario(request: Request, aid: int):
    con = con_de(request)
    u = exigir(request, "protocolo.criar", "notas")
    f = await form_de(request)
    pid = int(f["pessoa_id"]) if str(f.get("pessoa_id") or "").isdigit() else None
    try:
        balcao.incluir_signatario(con, u, aid, pid, f.get("nome", ""), f.get("documento", ""), ip_de(request))
    except servicos.ErroFluxo as e:
        return voltar(f"/balcao/{aid}", erro=str(e))
    return voltar(f"/balcao/{aid}#pessoas", ok="Pessoa incluída. Veja se ela já tem cartão de autógrafo e escolha os serviços.")


@router.post("/balcao/{aid}/signatario/{pid}/remover")
async def retirar_signatario(request: Request, aid: int, pid: int):
    con = con_de(request)
    u = exigir(request, "protocolo.criar", "notas")
    await form_de(request)
    try:
        balcao.retirar_signatario(con, u, aid, pid, ip_de(request))
    except servicos.ErroFluxo as e:
        return voltar(f"/balcao/{aid}", erro=str(e))
    return voltar(f"/balcao/{aid}#pessoas", ok="Pessoa retirada da lista.")


@router.post("/balcao/{aid}/reconhecer")
async def reconhecer(request: Request, aid: int):
    con = con_de(request)
    u = exigir(request, "ato.editar", "notas")
    f = await form_de(request)
    pid = int(f["pessoa_id"]) if str(f.get("pessoa_id") or "").isdigit() else 0
    especie = f.get("especie", "")
    try:
        balcao.reconhecer(con, u, aid, pid, especie, f, ip_de(request))
    except servicos.ErroFluxo as e:
        return voltar(f"/balcao/{aid}#reconhecimento", erro=str(e))
    msg = "Firma vinculada ao selo."
    if especie in cb.ESPECIES_COM_TERMO:
        msg += " Imprima o termo de comparecimento e colha a assinatura da parte."
    return voltar(f"/balcao/{aid}#reconhecimento", ok=msg)


@router.post("/balcao/{aid}/confirmar")
async def confirmar(request: Request, aid: int):
    con = con_de(request)
    u = exigir(request, "protocolo.criar", "notas")
    f = await form_de(request)
    if f.get("cliente_confirmou") != "1":
        return voltar(f"/balcao/{aid}", erro="Marque que o cliente conferiu e aceitou a prévia dos valores")
    try:
        balcao.confirmar_previa(con, u, aid, balcao.ler_pedido(f), ip_de(request))
    except servicos.ErroFluxo as e:
        return voltar(f"/balcao/{aid}#pessoas", erro=str(e))
    return voltar(f"/balcao/{aid}", ok="Prévia confirmada pelo cliente. Realize os serviços.")


@router.post("/balcao/{aid}/reconhecimento")
async def iniciar_reconhecimento(request: Request, aid: int):
    con = con_de(request)
    u = exigir(request, "ato.editar", "notas")
    f = await form_de(request)
    balcao.iniciar_reconhecimento(con, u, aid, f.get("especie", ""))
    return voltar(f"/balcao/{aid}#reconhecimento", ok=f"{cb.ESPECIES[f['especie']]}: consulte o cartão de autógrafo do signatário.")


@router.post("/balcao/{aid}/parte")
async def parte(request: Request, aid: int):
    con = con_de(request)
    u = exigir(request, "ato.editar", "notas")
    f = await form_de(request)
    balcao.adicionar_parte(con, u, aid, int(f.get("cartao_id") or 0), f, ip_de(request))
    a = balcao.ler(con, aid)
    r = balcao.rascunho(a)
    msg = "Firma vinculada ao selo."
    if r["especie"] in cb.ESPECIES_COM_TERMO:
        msg += " Imprima o termo de comparecimento e colha a assinatura da parte."
    return voltar(f"/balcao/{aid}#reconhecimento", ok=msg)


@router.post("/balcao/{aid}/termo/{tid}/assinado")
async def termo_assinado(request: Request, aid: int, tid: int):
    con = con_de(request)
    u = exigir(request, "ato.editar", "notas")
    await form_de(request)
    balcao.assinar_termo(con, u, aid, tid, ip_de(request))
    return voltar(f"/balcao/{aid}#reconhecimento", ok="Assinatura do termo de comparecimento registrada.")


@router.post("/balcao/{aid}/parte/{indice}/remover")
async def remover_parte(request: Request, aid: int, indice: int):
    con = con_de(request)
    u = exigir(request, "ato.editar", "notas")
    await form_de(request)
    balcao.remover_parte(con, u, aid, indice, ip_de(request))
    return voltar(f"/balcao/{aid}#reconhecimento", ok="Parte retirada do selo.")


@router.post("/balcao/{aid}/reconhecimento/descartar")
async def descartar(request: Request, aid: int):
    con = con_de(request)
    u = exigir(request, "ato.editar", "notas")
    await form_de(request)
    balcao.descartar_reconhecimento(con, u, aid, ip_de(request))
    return voltar(f"/balcao/{aid}", ok="Reconhecimento descartado.")


@router.post("/balcao/{aid}/reconhecimento/concluir")
async def concluir(request: Request, aid: int):
    con = con_de(request)
    u = exigir(request, "ato.selar", "notas")
    f = await form_de(request)
    arquivos = await _arquivos(request, "digitalizacao")
    ato_id = balcao.concluir_reconhecimento(con, u, aid, f, arquivos, ip_de(request))
    return voltar(f"/balcao/{aid}?etiqueta={ato_id}", ok="Reconhecimento selado e incluído na lista de serviços. Imprima a etiqueta.")


@router.post("/balcao/{aid}/item/{ato_id}/digitalizar")
async def digitalizar_documento(request: Request, aid: int, ato_id: int):
    con = con_de(request)
    u = exigir(request, "ato.editar", "notas")
    await form_de(request)
    try:
        balcao.digitalizar_documento(con, u, aid, ato_id, await _arquivos(request, "digitalizacao"), ip_de(request))
    except servicos.ErroFluxo as e:
        return voltar(f"/balcao/{aid}#digitalizacao", erro=str(e))
    return voltar(f"/balcao/{aid}#digitalizacao", ok="Documento digitalizado e vinculado ao serviço.")


@router.post("/balcao/{aid}/autenticar")
async def autenticar(request: Request, aid: int):
    con = con_de(request)
    u = exigir(request, "ato.selar", "notas")
    f = await form_de(request)
    try:
        qtd, faces = int(f.get("quantidade") or 0), int(f.get("faces") or 1)
    except ValueError:
        return voltar(f"/balcao/{aid}", erro="Quantidade inválida")
    ato_id = balcao.autenticar(con, u, aid, qtd, faces, f.get("especie_aut", ""), ip_de(request))
    return voltar(f"/balcao/{aid}?etiqueta={ato_id}", ok=f"{qtd} autenticação(ões) selada(s) e incluída(s) na lista de serviços. Imprima as etiquetas.")


@router.post("/balcao/{aid}/item/{ato_id}/remover")
async def remover_item(request: Request, aid: int, ato_id: int):
    con = con_de(request)
    u = exigir(request, "ato.cancelar", "notas")
    f = await form_de(request)
    com_selo = bool(um(con, "SELECT 1 FROM selos WHERE ato_id = ? AND situacao IN ('utilizado','cancelado')", ato_id))
    balcao.remover_item(con, u, aid, ato_id, ip_de(request), f.get("motivo", ""))
    return voltar(f"/balcao/{aid}", ok="Serviço retirado do atendimento" + (" e selo cancelado." if com_selo else "."))


@router.post("/balcao/{aid}/encerrar")
async def encerrar(request: Request, aid: int):
    con = con_de(request)
    u = exigir(request, "protocolo.criar", "notas")
    await form_de(request)
    balcao.encerrar(con, u, aid, ip_de(request))
    a = balcao.ler(con, aid)
    if a["situacao"] == "cancelado":
        return voltar("/balcao", ok="Atendimento encerrado sem serviços.")
    return voltar(f"/balcao/{aid}", ok=f"Atendimento encerrado. Cobrança de {v.reais(balcao.total(con, aid))} enviada ao caixa (protocolo {a['protocolo_numero']}).")


@router.post("/balcao/{aid}/receber")
async def receber(request: Request, aid: int):
    con = con_de(request)
    u = exigir(request, "caixa.operar")
    f = await form_de(request)
    try:
        valor = v.para_centavos(f.get("valor", ""))
    except ValueError:
        return voltar(f"/balcao/{aid}", erro="Valor inválido")
    try:
        recebido = v.para_centavos(f["recebido"]) if (f.get("recebido") or "").strip() else 0
    except ValueError:
        return voltar(f"/balcao/{aid}", erro="Valor recebido inválido")
    troco = max(0, recebido - valor) if f.get("meio") == "dinheiro" else 0
    balcao.receber(con, u, aid, valor, f.get("meio", ""), f.get("comprovante", ""), ip_de(request), recebido)
    return voltar(f"/balcao/{aid}", ok=f"Pagamento de {v.reais(valor)} registrado." + (f" TROCO a devolver ao cliente: {v.reais(troco)}." if troco else ""))


@router.post("/balcao/{aid}/selar")
async def selar(request: Request, aid: int):
    con = con_de(request)
    u = exigir(request, "ato.selar", "notas")
    await form_de(request)
    usados = balcao.emitir_selos(con, u, aid, ip_de(request))
    return voltar(f"/balcao/{aid}/etiquetas", ok=f"{len(usados)} selo(s) emitido(s). Imprima as etiquetas.")


@router.get("/balcao/{aid}/etiquetas")
def etiquetas(request: Request, aid: int):
    con = con_de(request)
    exigir(request, "protocolo.ver", "notas")
    a = balcao.ler(con, aid)
    so = request.query_params.get("ato", "")
    itens = [i for i in balcao.itens(con, aid) if i["situacao"] == "selado" and (not so.isdigit() or i["id"] == int(so))]
    selos_ = todos(con, "SELECT s.*, u.nome AS escrevente, (SELECT origem LIKE 'SIMULADO%' FROM selos_lotes l WHERE l.id = s.lote_id) AS lote_simulado"
                        " FROM selos s LEFT JOIN usuarios u ON u.id = s.usuario_id WHERE s.protocolo_id = ? ORDER BY s.ato_id, s.ordem", a["protocolo_id"])
    por_ato = {}
    for s in selos_:
        por_ato.setdefault(s["ato_id"], []).append(s)
    return pagina(request, "balcao/etiquetas.html", a=a, itens=itens, por_ato=por_ato, dados=servicos.dados_de, catalogo=catalogo, **_ctx())


@router.get("/balcao/{aid}/cartao/novo")
def cartao_form(request: Request, aid: int):
    con = con_de(request)
    exigir(request, "ato.editar", "notas")
    a = balcao.ler(con, aid)
    pid = request.query_params.get("pessoa_id", "")
    q = (request.query_params.get("q") or "").strip()
    p = dict(um(con, "SELECT * FROM pessoas WHERE id = ?", int(pid))) if pid.isdigit() else {}
    if not p:
        dig = v.so_digitos(q)
        achada = um(con, "SELECT * FROM pessoas WHERE documento = ?", v.formatar_documento(dig)) if len(dig) == 11 else None
        p = dict(achada) if achada else {"documento": v.formatar_documento(dig) if len(dig) == 11 else "", "nome": "" if len(dig) == 11 else q,
                                         "nacionalidade": "Brasileira", "uf": "RN"}
    return pagina(request, "balcao/cartao.html", a=a, p=p, REQ=balcao.REQUISITOS_CARTAO, **_ctx())


@router.post("/balcao/{aid}/cartao/novo")
async def cartao_salvar(request: Request, aid: int):
    con = con_de(request)
    u = exigir(request, "ato.selar", "notas")
    f = await form_de(request)
    try:
        fotos = await _arquivos(request, "foto")
        cid = balcao.abrir_cartao(con, u, aid, f, fotos[0] if fotos else None, ip_de(request))
    except servicos.ErroFluxo as e:
        r = pagina(request, "balcao/cartao.html", a=balcao.ler(con, aid), p=f, REQ=balcao.REQUISITOS_CARTAO, erro=str(e), marcados=f, **_ctx())
        r.status_code = 422
        return r
    c = balcao.cartao(con, cid)
    return voltar(f"/balcao/cartoes/{cid}", ok=f"Cartão nº {c['numero']} cadastrado. Gere o cartão, imprima para o signatário assinar e anexe o digitalizado: o selo do registro de firma sai ao anexar.")


@router.post("/balcao/cartoes/{cid}/foto")
async def foto(request: Request, cid: int):
    con = con_de(request)
    u = exigir(request, "ato.editar", "notas")
    await form_de(request)
    c = balcao.cartao(con, cid)
    destino = f"/balcao/{c['atendimento_id']}#pessoas" if c["atendimento_id"] and request.query_params.get("volta") else f"/balcao/cartoes/{cid}"
    try:
        arquivos = await _arquivos(request, "foto")
        if not arquivos:
            raise servicos.ErroFluxo("Escolha ou tire a foto")
        balcao.guardar_foto(con, u, cid, *arquivos[0], ip=ip_de(request))
    except servicos.ErroFluxo as e:
        return voltar(destino, erro=str(e))
    return voltar(destino, ok="Foto da pessoa registrada.")


@router.get("/balcao/cartoes/{cid}/modelo")
def modelo_cartao(request: Request, cid: int):
    con = con_de(request)
    u = exigir(request, "protocolo.ver", "notas")
    c = balcao.cartao(con, cid)
    auditoria.registrar(con, "balcao.cartao_imprimir", u, "cartao", cid, None, ip_de(request))
    return pagina(request, "balcao/cartao_modelo.html", c=c, **_ctx())


@router.post("/balcao/cartoes/{cid}/digitalizar")
async def digitalizar(request: Request, cid: int):
    con = con_de(request)
    u = exigir(request, "ato.selar", "notas")
    await form_de(request)
    try:
        arquivos = await _arquivos(request, "digitalizacao")
        balcao.digitalizar_cartao(con, u, cid, arquivos, ip_de(request))
    except servicos.ErroFluxo as e:
        return voltar(f"/balcao/cartoes/{cid}", erro=str(e))
    c = balcao.cartao(con, cid)
    return voltar(f"/balcao/{c['atendimento_id']}?etiqueta={c['ato_id']}#pessoas",
                  ok=f"Cartão nº {c['numero']} ativo e selo do registro de firma emitido. Escolha o serviço a realizar para esta pessoa.")


@router.get("/balcao/cartoes/{cid}")
def ver_cartao(request: Request, cid: int):
    con = con_de(request)
    u = exigir(request, "protocolo.ver", "notas")
    c = balcao.cartao(con, cid)
    auditoria.registrar(con, "balcao.cartao_ver", u, "cartao", cid, None, ip_de(request))
    return pagina(request, "balcao/cartao_ver.html", c=c, req=json.loads(c["requisitos"] or "{}"), REQ=balcao.REQUISITOS_CARTAO,
                  digitalizacoes=todos(con, "SELECT * FROM digitalizacoes WHERE cartao_id = ? ORDER BY id", cid),
                  atend=um(con, "SELECT a.id, a.situacao, p.numero protocolo FROM atendimentos a JOIN protocolos p ON p.id = a.protocolo_id WHERE a.id = ?", c["atendimento_id"]),
                  termos=todos(con, "SELECT * FROM termos_comparecimento WHERE cartao_id = ? ORDER BY id DESC LIMIT 20", cid), **_ctx())


@router.get("/balcao/termos/{tid}")
def termo(request: Request, tid: int):
    con = con_de(request)
    u = exigir(request, "protocolo.ver", "notas")
    t = um(con, "SELECT t.*, u.nome AS escrevente FROM termos_comparecimento t LEFT JOIN usuarios u ON u.id = t.usuario_id WHERE t.id = ?", tid)
    if not t:
        return voltar("/balcao", erro="Termo não encontrado")
    c = balcao.cartao(con, t["cartao_id"])
    p = um(con, "SELECT * FROM pessoas WHERE id = ?", t["pessoa_id"])
    a = balcao.ler(con, t["atendimento_id"])
    auditoria.registrar(con, "balcao.termo_imprimir", u, "termo", tid, None, ip_de(request))
    return pagina(request, "balcao/termo.html", t=t, c=c, p=p, a=a, extra=json.loads(t["dados"] or "{}"), **_ctx())


@router.get("/balcao/digitalizacoes/{did}")
def baixar(request: Request, did: int):
    con = con_de(request)
    u = exigir(request, "protocolo.ver", "notas")
    d = um(con, "SELECT * FROM digitalizacoes WHERE id = ?", did)
    if not d:
        raise Proibido("Digitalização não encontrada")
    auditoria.registrar(con, "balcao.digitalizacao_ver", u, "digitalizacao", did, None, ip_de(request))
    return FileResponse(d["caminho"], media_type=d["tipo"], filename=d["nome"])
