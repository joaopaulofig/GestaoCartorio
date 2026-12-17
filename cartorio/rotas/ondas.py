"""Ondas 0 a 7: ações por procedimento, livros, acervo, painéis por especialidade, relatórios e centrais."""
from __future__ import annotations

import csv
import io
from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, Response

from .. import acervo, auditoria, catalogo, competencias, servicos, outros_motores as om, procedimentos as pr, ri_motor as ri, seguranca
from ..db import agora, todos, um
from ..web import con_de, exigir, form_de, ip_de, pagina, voltar

router = APIRouter()


def _int(v, padrao=0):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return padrao


def _centavos(v) -> int:
    t = str(v or "0").strip().replace("R$", "").replace(".", "").replace(",", ".")
    try:
        return round(float(t) * 100)
    except ValueError:
        return 0


# Cada ação: (permissão, função(con, u, proc_id, f, ip), mensagem de sucesso)
ACOES = {
    "apto": ("ato.conferir", lambda c, u, p, f, ip: ri.declarar_apto(c, u, p, ip), "Título declarado apto."),
    "duvida": ("ato.conferir", lambda c, u, p, f, ip: ri.suscitar_duvida(c, u, p, f.get("juizo", ""), ip), "Dúvida suscitada."),
    "desistencia": ("ato.conferir", lambda c, u, p, f, ip: ri.desistencia_com_devolucao(c, u, p, _centavos(f.get("valor")), f.get("motivo", ""), ip), "Desistência registrada."),
    "encerrar": ("ato.conferir", lambda c, u, p, f, ip: pr.encerrar(c, u, p, f.get("causa", ""), f.get("texto", ""), ip), "Procedimento encerrado sem ato."),
    "avisar": ("ato.editar", lambda c, u, p, f, ip: pr.avisar_cliente(c, u, p, f.get("canal", ""), ip), "Aviso ao cliente registrado."),
    "participante": ("ato.editar", lambda c, u, p, f, ip: acervo.adicionar_participante(c, u, p, _int(f.get("pessoa_id")), f.get("papel", ""), _int(f.get("representante_id")) or None, ip), "Participante adicionado."),
    "minuta": ("ato.editar", lambda c, u, p, f, ip: acervo.salvar_minuta(c, u, p, f.get("texto", ""), ip), "Minuta salva (nova versão)."),
    "intimacao": ("ato.editar", lambda c, u, p, f, ip: om.registrar_intimacao(c, u, p, f.get("tipo", ""), f.get("rastreio", ""), f.get("motivo_edital", ""), ip), "Intimação registrada."),
    "sustacao": ("ato.conferir", lambda c, u, p, f, ip: om.registrar_sustacao(c, u, p, f.get("ordem", ""), ip), "Sustação registrada."),
    "repasse": ("caixa.operar", lambda c, u, p, f, ip: om.criar_repasse(c, u, p, f.get("credor", ""), _centavos(f.get("valor")), ip), "Repasse criado."),
    "verificacao": ("ato.editar", lambda c, u, p, f, ip: om.criar_verificacao(c, u, p, f.get("tipo", "")), "Verificação criada."),
    "pld": ("ato.editar", lambda c, u, p, f, ip: om.registrar_pld(c, u, p, f.get("beneficiario", ""), f.get("pep") == "1", f.get("risco", "baixo"), f.get("meio", ""), f.get("comunicar") == "1", ip), "Avaliação PLD registrada."),
    "pld_aprovar": ("ato.conferir", lambda c, u, p, f, ip: om.aprovar_pld(c, u, p, ip), "PLD aprovado."),
    "coaf": ("ato.conferir", lambda c, u, p, f, ip: om.registrar_coaf(c, u, p, f.get("protocolo", "")), "Comunicação ao COAF registrada."),
    "traslado": ("ato.editar", lambda c, u, p, f, ip: om.emitir_traslado(c, u, p, f.get("tipo", "traslado"), f.get("entregue_a", "")), "Traslado/certidão emitido."),
    "habilitacao": ("ato.editar", lambda c, u, p, f, ip: om.abrir_habilitacao(c, u, p, f.get("n1", ""), f.get("n2", ""), f.get("gratuita") == "1", ip), "Habilitação aberta."),
    "edital": ("ato.editar", lambda c, u, p, f, ip: om.publicar_edital(c, u, p), "Edital publicado."),
    "oposicao": ("ato.editar", lambda c, u, p, f, ip: om.registrar_oposicao(c, u, p, f.get("texto", "")), "Oposição registrada."),
    "oposicao_decidir": ("ato.conferir", lambda c, u, p, f, ip: om.decidir_oposicao(c, u, p, f.get("decisao", ""), f.get("obs", "")), "Oposição decidida."),
    "certidao_habilitacao": ("ato.conferir", lambda c, u, p, f, ip: om.emitir_certidao_habilitacao(c, u, p), "Certidão de habilitação emitida."),
    "diligencia": ("ato.editar", lambda c, u, p, f, ip: om.registrar_diligencia(c, u, p, f.get("endereco", ""), f.get("resultado", ""), f.get("obs", ""), ip), "Diligência registrada."),
    "assinar": ("ato.conferir", lambda c, u, p, f, ip: om.assinar_documento(c, u, p, f.get("nome", "documento"), f.get("conteudo", "")), "Documento assinado (simulado)."),
}

# Ações sobre um registro específico (id do registro): (permissão, função(con, u, rid, f, ip), mensagem)
ACOES_REG = {
    "duvida_remessa": ("ato.conferir", lambda c, u, r, f, ip: ri.remessa_duvida(c, u, r), "Remessa ao juízo registrada."),
    "duvida_decidir": ("ato.conferir", lambda c, u, r, f, ip: ri.decidir_duvida(c, u, r, f.get("decisao", ""), f.get("obs", ""), ip), "Decisão da dúvida registrada."),
    "devolucao_pagar": ("caixa.operar", lambda c, u, r, f, ip: ri.pagar_devolucao(c, u, r), "Devolução paga."),
    "intimacao_retorno": ("ato.editar", lambda c, u, r, f, ip: om.retorno_intimacao(c, u, r, f.get("retorno", "")), "Retorno da intimação registrado."),
    "sustacao_encerrar": ("ato.conferir", lambda c, u, r, f, ip: om.encerrar_sustacao(c, u, r, f.get("resultado", ""), ip), "Sustação encerrada."),
    "repasse_pagar": ("caixa.operar", lambda c, u, r, f, ip: om.registrar_repasse(c, u, r, f.get("comprovante", "")), "Repasse registrado."),
    "verificacao_registrar": ("ato.editar", lambda c, u, r, f, ip: om.registrar_verificacao(c, u, r, f.get("resultado", ""), f.get("validade", "")), "Verificação registrada."),
    "anotacao_concluir": ("ato.editar", lambda c, u, r, f, ip: om.concluir_anotacao(c, u, r), "Anotação concluída."),
    "documento_conferir": ("ato.conferir", lambda c, u, r, f, ip: acervo.conferir_documento(c, u, r, f.get("grau", "")), "Documento conferido."),
    "minuta_aprovar": ("ato.conferir", None, "Minuta aprovada."),
    "tarefa_atribuir": ("ato.conferir", lambda c, u, r, f, ip: pr.atribuir_tarefa(c, u, r, _int(f.get("pessoa_id")) or None, ip), "Tarefa atribuída."),
}

_TABELA_PROC = {  # tabela do registro -> coluna que leva ao procedimento
    "duvida": "duvidas", "devolucao": "devolucoes", "intimacao": "intimacoes", "sustacao": "sustacoes", "repasse": "repasses",
    "verificacao": "verificacoes", "documento": "documentos", "tarefa": "tarefas",
}


def _proc_do_registro(con, nome: str, rid: int):
    tab = _TABELA_PROC.get(nome.split("_")[0])
    if not tab:
        return None
    r = um(con, f"SELECT procedimento_id FROM {tab} WHERE id = ?", rid)
    return r["procedimento_id"] if r else None


@router.post("/procedimentos/{proc_id}/acao/{nome}")
async def acao_proc(request: Request, proc_id: int, nome: str):
    con = con_de(request)
    if nome not in ACOES:
        return voltar(f"/procedimentos/{proc_id}", erro="Ação desconhecida.")
    perm, fn, msg = ACOES[nome]
    u = exigir(request, perm)
    f = await form_de(request)
    try:
        fn(con, u, proc_id, f, ip_de(request))
    except ValueError as e:
        return voltar(f"/procedimentos/{proc_id}", erro=str(e))
    return voltar(f"/procedimentos/{proc_id}", ok=msg)


@router.post("/registro/{nome}/{rid}")
async def acao_registro(request: Request, nome: str, rid: int):
    con = con_de(request)
    if nome not in ACOES_REG:
        return voltar("/tarefas", erro="Ação desconhecida.")
    perm, fn, msg = ACOES_REG[nome]
    u = exigir(request, perm)
    f = await form_de(request)
    proc = _proc_do_registro(con, nome, rid) or _int(f.get("proc"))
    destino = f"/procedimentos/{proc}" if proc else (request.headers.get("referer") or "/tarefas")
    try:
        if nome == "minuta_aprovar":
            acervo.aprovar_minuta(con, u, _int(f.get("proc")), rid, ip_de(request))  # rid = versão
        else:
            fn(con, u, rid, f, ip_de(request))
    except ValueError as e:
        return voltar(destino, erro=str(e))
    return voltar(destino, ok=msg)


# ---------------------------------------------------------------- documentos
@router.post("/procedimentos/{proc_id}/documento")
async def documento_enviar(request: Request, proc_id: int):
    con = con_de(request)
    u = exigir(request, "ato.editar")
    f = await form_de(request)
    arq = f.get("arquivo")
    try:
        if not hasattr(arq, "read"):
            raise acervo.ErroAcervo("Escolha um arquivo.")
        acervo.guardar_documento(con, u, proc_id, _int(f.get("pessoa_id")) or None, await arq.read(), arq.filename or "documento",
                                 getattr(arq, "content_type", "") or "", f.get("face", "unica"), ip_de(request))
    except ValueError as e:
        return voltar(f"/procedimentos/{proc_id}", erro=str(e))
    return voltar(f"/procedimentos/{proc_id}", ok="Documento guardado com hash SHA-256.")


@router.get("/documentos/{doc_id}")
def documento_baixar(request: Request, doc_id: int):
    con = con_de(request)
    exigir(request, "protocolo.ver")
    d = um(con, "SELECT * FROM documentos WHERE id = ?", doc_id)
    if not d:
        return voltar("/tarefas", erro="Documento não encontrado.")
    if not acervo.verificar_integridade(con, doc_id):
        return voltar("/tarefas", erro="Integridade do arquivo falhou (hash diferente do registrado).")
    return FileResponse(d["caminho"], filename=d["nome"])


# ---------------------------------------------------------------- representações
@router.post("/pessoas/{pid}/representacao")
async def representacao(request: Request, pid: int):
    con = con_de(request)
    u = exigir(request, "pessoa.editar")
    f = await form_de(request)
    try:
        acervo.criar_representacao(con, u, pid, _int(f.get("representante_id")), f.get("tipo", ""), f.get("poderes", ""), f.get("documento", ""), f.get("validade", ""), ip_de(request))
    except ValueError as e:
        return voltar(f"/pessoas/{pid}", erro=str(e))
    return voltar(f"/pessoas/{pid}", ok="Representação registrada.")


@router.post("/pessoas/{pid}/representacao/{rid}/revogar")
async def representacao_revogar(request: Request, pid: int, rid: int):
    con = con_de(request)
    u = exigir(request, "pessoa.editar")
    await form_de(request)
    acervo.revogar_representacao(con, u, rid, ip_de(request))
    return voltar(f"/pessoas/{pid}", ok="Representação revogada.")


# ---------------------------------------------------------------- livros
@router.get("/livros")
def livros(request: Request):
    con = con_de(request)
    exigir(request, "protocolo.ver")
    ativas = competencias.ativas(servicos.serventia(con))
    return pagina(request, "ondas/livros.html", livros=[l for l in acervo.livros(con) if competencias.do_livro(l["chave"]) in (None, *ativas)],
                  dias=ri.dias_sem_encerramento(con) if "ri" in ativas else [])


@router.post("/livros/termo")
async def livro_termo(request: Request):
    con = con_de(request)
    u = exigir(request, "ato.conferir")
    f = await form_de(request)
    try:
        acervo.lavrar_termo_volume(con, u, f.get("chave", ""), _int(f.get("volume"), 1), f.get("tipo", "abertura"), _int(f.get("folhas")), ip_de(request))
    except ValueError as e:
        return voltar("/livros", erro=str(e))
    return voltar("/livros", ok="Termo lavrado.")


# ---------------------------------------------------------------- fluxo configurável e tarefas
@router.get("/admin/fluxos")
def fluxos(request: Request):
    con = con_de(request)
    exigir(request, "admin.config")
    return pagina(request, "ondas/fluxos.html", fluxos={a: pr.fluxo_da(con, a) for a in competencias.ativas(servicos.serventia(con))}, FASES=pr.FASES, OBRIG=pr.FASES_OBRIGATORIAS)


@router.post("/admin/fluxos/{atribuicao}")
async def fluxo_salvar(request: Request, atribuicao: str):
    con = con_de(request)
    u = exigir(request, "admin.config", atribuicao)
    f = await form_de(request)
    try:
        pr.salvar_fluxo(con, u, atribuicao, [k for k in pr.FASES if f.get(f"fase_{k}") == "1"])
    except ValueError as e:
        return voltar("/admin/fluxos", erro=str(e))
    return voltar("/admin/fluxos", ok="Fluxo salvo.")


# ---------------------------------------------------------------- RI
@router.get("/ri/encerramento")
def ri_encerramento(request: Request):
    con = con_de(request)
    exigir(request, "protocolo.ver", "ri")
    dia = request.query_params.get("dia") or date.today().isoformat()
    return pagina(request, "ondas/ri_encerramento.html", dia=dia, titulos=ri.titulo_do_dia(con, dia), pendentes=ri.dias_sem_encerramento(con),
                  feitos=todos(con, "SELECT * FROM encerramentos_diarios ORDER BY data DESC LIMIT 30"))


@router.post("/ri/encerramento")
async def ri_encerrar(request: Request):
    con = con_de(request)
    u = exigir(request, "ato.conferir", "ri")
    f = await form_de(request)
    try:
        ri.encerrar_dia(con, u, f.get("dia", ""), ip_de(request))
    except ValueError as e:
        return voltar("/ri/encerramento", erro=str(e))
    return voltar("/ri/encerramento", ok="Termo de encerramento do dia lavrado.")


@router.get("/ri/indicadores")
def ri_indicadores(request: Request):
    con = con_de(request)
    exigir(request, "protocolo.ver", "ri")
    q = request.query_params.get("q", "")
    return pagina(request, "ondas/indicadores.html", q=q, reais_=ri.indicador_real(con, q), pessoais=ri.indicador_pessoal(con, q))


# ---------------------------------------------------------------- Protesto
@router.get("/protesto/painel")
def protesto_painel(request: Request):
    con = con_de(request)
    exigir(request, "protocolo.ver", "protesto")
    return pagina(request, "ondas/protesto.html", painel=om.painel_protesto(con),
                  lotes=todos(con, "SELECT * FROM lotes_titulos ORDER BY id DESC LIMIT 20"),
                  repasses=todos(con, "SELECT r.*, p.numero_juridico FROM repasses r JOIN procedimentos p ON p.id = r.procedimento_id WHERE r.repassado_em IS NULL ORDER BY r.prazo_ate"))


@router.post("/protesto/lote")
async def protesto_lote(request: Request):
    con = con_de(request)
    u = exigir(request, "protocolo.criar", "protesto")
    f = await form_de(request)
    arq = f.get("arquivo")
    try:
        if not hasattr(arq, "read"):
            raise om.Erro("Escolha o arquivo CSV.")
        lote = om.importar_lote(con, u, arq.filename or "lote.csv", await arq.read(), ip_de(request))
    except ValueError as e:
        return voltar("/protesto/painel", erro=str(e))
    return voltar(f"/protesto/lote/{lote}", ok="Lote importado e validado.")


@router.get("/protesto/lote/{lote_id}")
def protesto_lote_ver(request: Request, lote_id: int):
    con = con_de(request)
    exigir(request, "protocolo.ver", "protesto")
    return pagina(request, "ondas/lote.html", lote=um(con, "SELECT * FROM lotes_titulos WHERE id = ?", lote_id),
                  itens=todos(con, "SELECT * FROM lote_itens WHERE lote_id = ? ORDER BY linha", lote_id))


@router.post("/protesto/lote/{lote_id}/gerar")
async def protesto_lote_gerar(request: Request, lote_id: int):
    con = con_de(request)
    u = exigir(request, "protocolo.criar", "protesto")
    await form_de(request)
    try:
        n = om.gerar_apontamentos(con, u, lote_id, ip_de(request))
    except ValueError as e:
        return voltar(f"/protesto/lote/{lote_id}", erro=str(e))
    return voltar(f"/protesto/lote/{lote_id}", ok=f"{n} apontamento(s) gerado(s).")


# ---------------------------------------------------------------- Notas
@router.get("/notas/agenda")
def notas_agenda(request: Request):
    con = con_de(request)
    exigir(request, "protocolo.ver", "notas")
    return pagina(request, "ondas/agenda.html", itens=todos(con, "SELECT a.*, u.nome AS resp FROM agenda a JOIN usuarios u ON u.id = a.responsavel_id WHERE substr(a.inicio,1,10) >= ? ORDER BY a.inicio", date.today().isoformat()),
                  usuarios=todos(con, "SELECT id, nome FROM usuarios WHERE ativo = 1 ORDER BY nome"))


@router.post("/notas/agenda")
async def notas_agendar(request: Request):
    con = con_de(request)
    u = exigir(request, "protocolo.criar", "notas")
    f = await form_de(request)
    try:
        om.agendar(con, u, f.get("inicio", ""), _int(f.get("duracao"), 60), _int(f.get("responsavel")) or u["id"], f.get("titulo", ""), f.get("pessoa", ""), _int(f.get("proc")) or None)
    except ValueError as e:
        return voltar("/notas/agenda", erro=str(e))
    return voltar("/notas/agenda", ok="Horário agendado.")


# ---------------------------------------------------------------- RCPN, RCPJ, índices
@router.get("/rcpn/anotacoes")
def rcpn_anotacoes(request: Request):
    con = con_de(request)
    exigir(request, "protocolo.ver", "rcpn")
    return pagina(request, "ondas/anotacoes.html", itens=om.anotacoes_pendentes(con))


@router.get("/rcpj/entidades")
def rcpj_entidades(request: Request):
    con = con_de(request)
    exigir(request, "protocolo.ver", "rcpj")
    ents = []
    for e in todos(con, "SELECT * FROM entidades ORDER BY nome"):
        ents.append({**dict(e), "diretoria": om.diretoria_vigente(con, e["id"]), "todos": todos(con, "SELECT * FROM diretoria WHERE entidade_id = ? ORDER BY fim DESC", e["id"])})
    return pagina(request, "ondas/entidades.html", entidades=ents, hoje=date.today().isoformat())


@router.post("/rcpj/entidades")
async def rcpj_criar(request: Request):
    con = con_de(request)
    u = exigir(request, "ato.editar", "rcpj")
    f = await form_de(request)
    try:
        om.criar_entidade(con, u, f.get("nome", ""), f.get("cnpj", ""), f.get("sede", ""), f.get("finalidade", ""))
    except ValueError as e:
        return voltar("/rcpj/entidades", erro=str(e))
    return voltar("/rcpj/entidades", ok="Entidade cadastrada.")


@router.post("/rcpj/entidades/{eid}/diretor")
async def rcpj_diretor(request: Request, eid: int):
    con = con_de(request)
    u = exigir(request, "ato.editar", "rcpj")
    f = await form_de(request)
    try:
        om.adicionar_diretor(con, u, eid, f.get("nome", ""), f.get("documento", ""), f.get("cargo", ""), f.get("inicio", ""), f.get("fim", ""))
    except ValueError as e:
        return voltar("/rcpj/entidades", erro=str(e))
    return voltar("/rcpj/entidades", ok="Diretor registrado.")


@router.get("/indices")
def indices(request: Request):
    con = con_de(request)
    exigir(request, "protocolo.ver")
    q = request.query_params.get("q", "")
    atr = request.query_params.get("atr", "")
    res = []
    ativas = competencias.ativas(servicos.serventia(con))
    if atr and atr not in ativas:
        atr = ""
    if q:
        res = ri.indicador_pessoal(con, q, atr) if atr else sum((ri.indicador_pessoal(con, q, a) for a in ativas), [])
    return pagina(request, "ondas/indices.html", q=q, atr=atr, res=res)


# ---------------------------------------------------------------- Onda 7
@router.get("/relatorios/mensal")
def relatorio(request: Request):
    con = con_de(request)
    exigir(request, "caixa.relatorios")
    hoje = date.today()
    ano, mes = _int(request.query_params.get("ano"), hoje.year), _int(request.query_params.get("mes"), hoje.month)
    r = om.relatorio_mensal(con, ano, mes)
    ativas = competencias.ativas(servicos.serventia(con))
    r["por_atribuicao"] = {k: d for k, d in r["por_atribuicao"].items() if k in ativas}
    if request.query_params.get("csv") == "1":
        return Response(om.csv_relatorio(r), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f"attachment; filename=relatorio-{ano}-{mes:02d}.csv"})
    return pagina(request, "ondas/relatorio.html", r=r, ano=ano, mes=mes)


@router.get("/admin/centrais")
def centrais(request: Request):
    con = con_de(request)
    exigir(request, "admin.config")
    cfg = {c["sigla"]: c for c in todos(con, "SELECT * FROM centrais_config")}
    from ..integracoes.adaptadores import FICHAS, adaptador
    falta = {s: {a: adaptador(s).faltando(a) for a in ("homologacao", "producao")} for s in om.CENTRAIS}
    cred: dict = {}
    for r in todos(con, "SELECT sigla, campo, valor FROM credenciais_centrais"):
        cred.setdefault(r["sigla"], {})[r["campo"]] = r["valor"] if r["campo"] == "_OBS" else bool(r["valor"])
    return pagina(request, "ondas/centrais.html", centrais=[s for s in om.CENTRAIS if competencias.central_ativa(servicos.serventia(con), s)], cfg=cfg, fichas=FICHAS, falta=falta, cred=cred)


@router.post("/admin/centrais/{sigla}/credenciais")
async def central_credenciais(request: Request, sigla: str):
    """Cadastro das credenciais da central na própria tela (cifradas com a chave local). Campo em branco mantém o valor atual."""
    from ..integracoes.adaptadores import FICHAS
    from ..integracoes.siex import cifrar_senha
    con = con_de(request)
    u = exigir(request, "admin.config")
    f = await form_de(request)
    ficha = FICHAS.get(sigla)
    if not ficha or sigla == "SIEX":
        return voltar("/admin/centrais", erro="Central inválida (o SIEX é cadastrado em Administração > Serventia).")
    mudou = []
    for campo in [*ficha.campos, "URL", "HML_URL", *["HML_" + c for c in ficha.campos]]:
        valor = (f.get("cred_" + campo) or "").strip()[:500]
        if valor:
            con.execute("INSERT INTO credenciais_centrais(sigla, campo, valor, atualizado_em) VALUES (?,?,?,?)"
                        " ON CONFLICT(sigla, campo) DO UPDATE SET valor = excluded.valor, atualizado_em = excluded.atualizado_em",
                        (sigla, campo, cifrar_senha(valor), agora()))
            mudou.append(campo)
        elif f.get("apagar_" + campo) == "1":
            con.execute("DELETE FROM credenciais_centrais WHERE sigla = ? AND campo = ?", (sigla, campo))
            mudou.append(campo + " (apagado)")
    obs = (f.get("cred__OBS") or "").strip()[:1000]
    con.execute("INSERT INTO credenciais_centrais(sigla, campo, valor, atualizado_em) VALUES (?, '_OBS', ?, ?)"
                " ON CONFLICT(sigla, campo) DO UPDATE SET valor = excluded.valor, atualizado_em = excluded.atualizado_em", (sigla, obs, agora()))
    auditoria.registrar(con, "admin.central_credenciais", u, "central", sigla, {"campos": mudou, "observacao": bool(obs)}, ip_de(request))
    return voltar("/admin/centrais", ok=f"Credenciais de {sigla} salvas (valores não são exibidos de volta).")


@router.post("/admin/centrais/{sigla}")
async def central_salvar(request: Request, sigla: str):
    con = con_de(request)
    u = exigir(request, "admin.config")
    f = await form_de(request)
    try:
        if f.get("teste") == "1":
            om.registrar_teste_homologacao(con, u, sigla)
        else:
            om.definir_ambiente_central(con, u, sigla, f.get("ambiente", "simulado"), f.get("credencial") == "1")
    except ValueError as e:
        return voltar("/admin/centrais", erro=str(e))
    return voltar("/admin/centrais", ok="Central atualizada.")


@router.get("/andamento")
def andamento(request: Request):
    """Consulta pública de andamento por número jurídico: só fase e situação, sem dados pessoais."""
    con = con_de(request)
    n = (request.query_params.get("numero") or "").strip()
    p = um(con, "SELECT * FROM procedimentos WHERE numero_juridico = ?", n) if n else None
    info = None
    if p:
        ato = um(con, "SELECT * FROM atos WHERE id = ?", p["ato_id"])
        e = pr.eixos(con, p, ato)
        info = {"numero": p["numero_juridico"], "fase": pr.FASES.get(p["fase"], p["fase"]), "entrega": e.get("entrega")}
    return pagina(request, "ondas/andamento.html", n=n, info=info)


def contexto_extra(con, p) -> dict:
    """Dados das ondas 0-7 para a tela do procedimento."""
    pid = p["id"]
    q = lambda sql, *a: todos(con, sql, *a)  # noqa: E731
    ult = um(con, "SELECT MAX(versao) AS v FROM minutas WHERE procedimento_id = ?", pid)
    return {
        "documentos": q("SELECT * FROM documentos WHERE procedimento_id = ? ORDER BY id", pid),
        "participantes": q("SELECT pa.*, pe.nome FROM participacoes pa JOIN pessoas pe ON pe.id = pa.pessoa_id WHERE pa.procedimento_id = ? ORDER BY pa.id", pid),
        "minutas": q("SELECT m.*, u.nome AS autor FROM minutas m LEFT JOIN usuarios u ON u.id = m.autor_id WHERE m.procedimento_id = ? ORDER BY m.versao DESC", pid),
        "minuta_desatualizada": bool(ult and ult["v"] and acervo.minuta_desatualizada(con, p)),
        "modelos": q("SELECT id, nome FROM modelos_minuta WHERE atribuicao = ? AND nome NOT LIKE '\\_\\_%' ESCAPE '\\' ORDER BY nome", p["atribuicao"]),
        "duvidas": q("SELECT * FROM duvidas WHERE procedimento_id = ? ORDER BY id", pid),
        "devolucoes": q("SELECT * FROM devolucoes WHERE procedimento_id = ? ORDER BY id", pid),
        "contraditorios": ri.contraditorios(con, p) if p["atribuicao"] == "ri" else [],
        "intimacoes": q("SELECT * FROM intimacoes WHERE procedimento_id = ? ORDER BY id", pid),
        "sustacoes": q("SELECT * FROM sustacoes WHERE procedimento_id = ? ORDER BY id", pid),
        "repasses": q("SELECT * FROM repasses WHERE procedimento_id = ? ORDER BY id", pid),
        "verificacoes": q("SELECT * FROM verificacoes WHERE procedimento_id = ? ORDER BY id", pid),
        "pld": um(con, "SELECT * FROM pld WHERE procedimento_id = ?", pid),
        "traslados": q("SELECT * FROM traslados WHERE procedimento_id = ? ORDER BY id", pid),
        "habilitacao": um(con, "SELECT * FROM habilitacoes WHERE procedimento_id = ?", pid),
        "diligencias": q("SELECT * FROM diligencias WHERE procedimento_id = ? ORDER BY tentativa", pid),
        "situacao_notificacao": om.situacao_notificacao(con, pid) if p["atribuicao"] == "rtd" else "",
        "assinaturas": q("SELECT * FROM assinaturas WHERE procedimento_id = ? ORDER BY id", pid),
        "VERIFICACOES": om.VERIFICACOES, "TIPOS_INTIMACAO": om.TIPOS_INTIMACAO, "HIPOTESES_EDITAL": om.HIPOTESES_EDITAL,
        "RESULTADOS_DILIGENCIA": om.RESULTADOS_DILIGENCIA, "CAUSAS": pr.CAUSAS_ENCERRAMENTO, "CONFERENCIA": acervo.CONFERENCIA, "FACES": acervo.FACES,
        "TIPOS_REPRESENTACAO": acervo.TIPOS_REPRESENTACAO,
    }
