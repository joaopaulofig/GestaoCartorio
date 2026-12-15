"""Aplicação web (FastAPI): infraestrutura comum a todas as rotas."""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from markupsafe import Markup

from . import catalogo, competencias, selos, seguranca, servicos
from . import validacao as v
from .config import BASE, config
from .db import conectar, um

COOKIE = "cartorio_sessao"
templates = Jinja2Templates(directory=str(BASE / "templates"))
templates.env.globals.update(
    reais=v.reais, data_br=v.data_br, ATRIBUICOES=catalogo.ATRIBUICOES, SITUACOES_ATO=servicos.SITUACOES_ATO,
    PERFIS=seguranca.PERFIS, mascarar=seguranca.mascarar_documento, mascarar_texto=seguranca.mascarar_texto,
)
def nome_ato(codigo: str) -> str:
    t = catalogo.tipo(codigo)
    return t.nome if t else codigo


_CODIGO = __import__("re").compile(r"\b[A-Z]{2,5}-[A-Z0-9]+(?:-[A-Z0-9]+)*\b")


def humanizar(texto: str) -> str:
    """Troca códigos de ato (RI-CERT, NOT-ESC-CV) pelo nome do ato em textos gerados pelo sistema."""
    return _CODIGO.sub(lambda m: nome_ato(m.group(0)) if catalogo.tipo(m.group(0)) else m.group(0), texto or "")


templates.env.globals["nome_ato"] = nome_ato


def identificacao_ato(a) -> str:
    """Como o ato se identifica no acervo: cada livro tem a sua forma (matrícula, R/AV da matrícula, prenotação, livro e folha)."""
    if not a["numero_ato"]:
        return ""
    t = catalogo.tipo(a["tipo"])
    if a["tipo"] == "RI-MAT":
        return f"Matrícula nº {a['numero_ato']} (Livro 2)"
    if t and t.livro == "RI-LIVRO2":
        return f"{'AV' if a['tipo'] == 'RI-AV' else 'R'}-{a['numero_ato']} da matrícula nº {a['folha']} (Livro 2)"
    if a["tipo"] == "RI-PREN":
        return f"Prenotação nº {a['numero_ato']} (Livro 1 – Protocolo)"
    partes = []
    if a["livro"]:
        partes.append(f"Livro {a['livro']}")
    if a["folha"]:
        partes.append(f"folha {a['folha']}")
    partes.append(f"nº {a['numero_ato']}")
    return ", ".join(partes)


templates.env.globals["identificacao_ato"] = identificacao_ato
templates.env.filters["humanizar"] = humanizar
templates.env.filters["data_br"] = v.data_br
templates.env.filters["json"] = lambda s: json.loads(s or "{}")


def qr_selo(codigo: str) -> Markup:
    """QR Code que remete à consulta do ato no portal do TJRN (CN TJRN, arts. 121-G e 121-I)."""
    try:
        import segno
    except ImportError:  # sem a biblioteca, o documento mostra só o endereço de consulta
        return Markup("")
    return Markup(segno.make(selos.url_consulta(codigo), error="m").svg_inline(scale=2, border=1, title=f"Selo {codigo}"))


templates.env.globals.update(qr_selo=qr_selo, url_consulta=selos.url_consulta)


def _requisitos_aplicaveis(etapa, ato) -> int:
    """Conta só os requisitos que se aplicam aos dados do ato (os situacionais, como imóvel rural, ficam de fora)."""
    from .catalogo.base import ativo
    dados = json.loads(ato["dados"] or "{}") if ato is not None and "dados" in ato.keys() else {}
    return sum(1 for r in etapa.requisitos if ativo(r.quando, dados))


templates.env.globals["requisitos_aplicaveis"] = _requisitos_aplicaveis


class Redirecionar(Exception):
    def __init__(self, url: str):
        self.url = url


class Proibido(Exception):
    def __init__(self, msg: str = "Você não tem permissão para esta ação."):
        self.msg = msg


MSG_COMPETENCIA = ("Esta competência não está habilitada nesta serventia. Quem administra pode habilitá-la em "
                   "Administração → Serventia → Competências.")


def ip_de(request: Request) -> str:
    return request.client.host if request.client else ""


def con_de(request: Request):
    return request.state.con


def usuario_de(request: Request):
    u = getattr(request.state, "usuario", None)
    if not u:
        raise Redirecionar("/login?proximo=" + quote(str(request.url.path)))
    return u


def exigir(request: Request, permissao: str, atribuicao: str | None = None):
    u = usuario_de(request)
    if not seguranca.pode(u, permissao):
        raise Proibido(f"Seu perfil não tem a permissão: {seguranca.PERMISSOES.get(permissao, permissao)}.")
    if atribuicao and not seguranca.atua_em(u, atribuicao):
        raise Proibido("Você não está habilitado(a) para esta atribuição.")
    if atribuicao and not competencias.ativa(servicos.serventia(request.state.con), atribuicao):
        raise Proibido(MSG_COMPETENCIA)
    return u


async def form_de(request: Request) -> dict:
    f = await request.form()
    if not request.state.sessao or f.get("csrf") != request.state.sessao["csrf"]:
        raise Proibido("Formulário expirado ou inválido (proteção CSRF). Recarregue a página e tente novamente.")
    return v.normalizar_formulario({k: val for k, val in f.multi_items()})


_migalha_propria: dict[str, bool] = {}


def _tem_migalha_propria(nome: str) -> bool:
    """Páginas que já trazem a própria trilha (class="migalha") não recebem a automática."""
    if nome not in _migalha_propria:
        _migalha_propria[nome] = 'class="migalha"' in templates.env.loader.get_source(templates.env, nome)[0]
    return _migalha_propria[nome]


def pagina(request: Request, nome: str, **ctx) -> HTMLResponse:
    u = getattr(request.state, "usuario", None)
    con = request.state.con
    serv = servicos.serventia(con)
    caminho = request.url.path
    ctx.update(
        request=request, usuario=u, serventia=serv,
        competencias_ativas=competencias.ativas(serv), ATRIBUICOES_ATIVAS={a: catalogo.ATRIBUICOES[a] for a in competencias.ativas(serv)},
        menu=competencias.montar_menu(serv, u, caminho) if u else [],
        migalhas=[] if _tem_migalha_propria(nome) else competencias.migalhas(caminho), pode=lambda p: seguranca.pode(u, p),
        csrf=request.state.sessao["csrf"] if getattr(request.state, "sessao", None) else "",
        ok=mensagem_valida(request, "ok"), erro=ctx.get("erro") or mensagem_valida(request, "erro"),
        tabela_homologada=bool(um(con, "SELECT 1 FROM tabela_emolumentos WHERE homologada = 1 LIMIT 1")),
        modo_integracoes=config.modo_integracoes,
    )
    return templates.TemplateResponse(request, nome, ctx)


_CHAVE_MENSAGEM = secrets.token_bytes(32)  # mensagens de aviso só valem se saíram deste servidor (assinatura), não se digitadas na URL


def _assinar(tipo: str, texto: str) -> str:
    return hmac.new(_CHAVE_MENSAGEM, f"{tipo}\x00{texto}".encode(), hashlib.sha256).hexdigest()[:24]


def mensagem_valida(request: Request, tipo: str) -> str:
    texto = request.query_params.get(tipo, "")
    assinatura = request.query_params.get("sig", "")
    return texto if texto and hmac.compare_digest(assinatura, _assinar(tipo, texto)) else ""


def voltar(url: str, ok: str = "", erro: str = "") -> RedirectResponse:
    url, marca, ancora = url.partition("#")
    sep = "&" if "?" in url else "?"
    if ok:
        url += f"{sep}ok={quote(ok)}&sig={_assinar('ok', ok)}"
    elif erro:
        url += f"{sep}erro={quote(erro)}&sig={_assinar('erro', erro)}"
    return RedirectResponse(url + marca + ancora, status_code=303)


# ------------------------------------------------------------------ limitação de tentativas por IP
_tentativas_ip: dict[str, list[float]] = defaultdict(list)


def ip_bloqueado(ip: str) -> bool:
    agora = time.time()
    _tentativas_ip[ip] = [t for t in _tentativas_ip[ip] if agora - t < 600]
    return len(_tentativas_ip[ip]) >= 20


def falha_ip(ip: str) -> None:
    _tentativas_ip[ip].append(time.time())


ROTAS_PUBLICAS = ("/login", "/static", "/validar", "/andamento", "/privacidade", "/saude")
ROTAS_SEM_TROCA = ("/trocar-senha", "/sair", "/mfa")


def criar_app(caminho_banco: Path | None = None) -> FastAPI:
    from .semente import inicializar

    app = FastAPI(title="Sistema Cartorário RN", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.banco = caminho_banco or config.banco
    con0 = conectar(app.state.banco)
    senha = inicializar(con0)
    con0.close()
    if senha:
        print("=" * 70)
        print("  PRIMEIRO ACESSO – usuário: admin   senha provisória:", senha)
        print("  A troca de senha e o MFA serão exigidos no primeiro login.")
        print("=" * 70)
    app.mount("/static", StaticFiles(directory=str(BASE / "static")), name="static")

    @app.middleware("http")
    async def contexto(request: Request, call_next):
        con = conectar(app.state.banco)
        request.state.con = con
        request.state.usuario = None
        request.state.sessao = None
        try:
            token = request.cookies.get(COOKIE)
            s = seguranca.obter_sessao(con, token)
            if s:
                u = um(con, "SELECT * FROM usuarios WHERE id = ? AND ativo = 1", s["usuario_id"])
                if u:
                    request.state.sessao = s
                    caminho = request.url.path
                    if s["mfa_pendente"] and not caminho.startswith(("/login", "/static", "/sair", "/mfa")):
                        return RedirectResponse("/login/mfa", status_code=303)
                    if not s["mfa_pendente"]:
                        request.state.usuario = u
                        if u["trocar_senha"] and not caminho.startswith(ROTAS_SEM_TROCA + ("/static",)):
                            return RedirectResponse("/trocar-senha", status_code=303)
                        serv = servicos.serventia(con)
                        precisa_mfa = serv["mfa_obrigatorio"] and u["perfil"] in seguranca.PERFIS_MFA_OBRIGATORIO and not u["mfa_ativo"]
                        if precisa_mfa and not u["trocar_senha"] and not caminho.startswith(ROTAS_SEM_TROCA + ("/static",)):
                            return RedirectResponse("/mfa/configurar?obrigatorio=1", status_code=303)
            exigida = competencias.competencia_da_rota(request.url.path) if request.state.usuario else None
            if exigida and not competencias.ativa(servicos.serventia(con), exigida):
                resp = pagina(request, "erro.html", titulo="Competência não habilitada", mensagem=MSG_COMPETENCIA)
                resp.status_code = 403
            else:
                resp = await call_next(request)
        except Redirecionar as r:
            resp = RedirectResponse(r.url, status_code=303)
        finally:
            con.close()
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        resp.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                                                   "script-src 'self'; frame-ancestors 'none'; form-action 'self'")
        if config.cookie_seguro:  # instalação com HTTPS: o navegador passa a exigir HTTPS neste endereço
            resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if not request.url.path.startswith("/static"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.exception_handler(Redirecionar)
    async def _redir(request: Request, exc: Redirecionar):
        return RedirectResponse(exc.url, status_code=303)

    @app.exception_handler(Proibido)
    async def _proibido(request: Request, exc: Proibido):
        r = pagina(request, "erro.html", titulo="Acesso negado", mensagem=exc.msg)
        r.status_code = 403
        return r

    @app.exception_handler(servicos.ErroFluxo)
    async def _fluxo(request: Request, exc: servicos.ErroFluxo):
        ref = request.headers.get("referer") or "/"
        destino = ref.split("?")[0] if ref.startswith(str(request.base_url)) else "/"
        return voltar(destino, erro=str(exc))

    @app.exception_handler(404)
    async def _404(request: Request, exc: HTTPException):
        r = pagina(request, "erro.html", titulo="Página não encontrada", mensagem="O endereço não existe ou foi removido.")
        r.status_code = 404
        return r

    from .rotas import acesso, admin, atos, notas_rotas, balcao_rotas, caixa_rotas, fiscal, justica_aberta_rotas, lgpd_rotas, obrigacoes_rotas, consultas_rotas, painel, pessoas, ondas, procedimentos_rotas, selos_rotas, fluxo_rotas
    for m in (acesso, painel, pessoas, notas_rotas, procedimentos_rotas, ondas, balcao_rotas, atos, caixa_rotas, selos_rotas, fiscal, justica_aberta_rotas, lgpd_rotas, obrigacoes_rotas, consultas_rotas, fluxo_rotas, admin):
        app.include_router(m.router)
    return app
