"""Login, MFA, troca de senha e páginas públicas."""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse

from .. import auditoria, seguranca
from ..config import config
from ..db import agora, um
from ..web import COOKIE, con_de, falha_ip, form_de, ip_bloqueado, ip_de, pagina, usuario_de, voltar

router = APIRouter()


def _cookie(resp, token: str) -> None:
    resp.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=config.cookie_seguro, max_age=config.sessao_minutos * 60 * 16)


@router.get("/saude")
def saude():
    return JSONResponse({"ok": True})


@router.get("/login")
def login_form(request: Request):
    return pagina(request, "login.html", proximo=request.query_params.get("proximo", "/"))


@router.post("/login")
async def login(request: Request):
    con = con_de(request)
    f = await request.form()
    login_ = (f.get("login") or "").strip()
    senha = f.get("senha") or ""
    proximo = f.get("proximo") or "/"
    if not proximo.startswith("/") or proximo.startswith("//"):
        proximo = "/"
    ip = ip_de(request)
    erro = "Login ou senha incorretos."
    if ip_bloqueado(ip):
        return pagina(request, "login.html", erro="Muitas tentativas a partir deste computador. Aguarde 10 minutos.", proximo=proximo)
    u = um(con, "SELECT * FROM usuarios WHERE login = ?", login_)
    if u and u["bloqueado_ate"] and u["bloqueado_ate"] > agora():
        auditoria.registrar(con, "login", u, "usuario", u["id"], "conta bloqueada", ip, "negado")
        return pagina(request, "login.html", erro=f"Conta bloqueada temporariamente por tentativas inválidas. Tente após {u['bloqueado_ate'][11:16]}.", proximo=proximo)
    if not u or not u["ativo"] or not seguranca.conferir_senha(senha, u["senha_hash"]):
        falha_ip(ip)
        if u:
            t = u["tentativas"] + 1
            bloqueio = (datetime.now() + timedelta(minutes=config.bloqueio_minutos)).isoformat(sep=" ", timespec="seconds") if t >= config.max_tentativas_login else None
            con.execute("UPDATE usuarios SET tentativas = ?, bloqueado_ate = ? WHERE id = ?", (0 if bloqueio else t, bloqueio, u["id"]))
        auditoria.registrar(con, "login", u, "usuario", u["id"] if u else "", {"login_informado": login_[:60]}, ip, "negado")
        return pagina(request, "login.html", erro=erro, proximo=proximo)
    con.execute("UPDATE usuarios SET tentativas = 0, bloqueado_ate = NULL, ultimo_login = ? WHERE id = ?", (agora(), u["id"]))
    token = seguranca.criar_sessao(con, u["id"], ip, request.headers.get("user-agent", ""), mfa_pendente=bool(u["mfa_ativo"]))
    auditoria.registrar(con, "login", u, "usuario", u["id"], {"mfa": bool(u["mfa_ativo"])}, ip)
    resp = RedirectResponse("/login/mfa?proximo=" + proximo if u["mfa_ativo"] else proximo, status_code=303)
    _cookie(resp, token)
    return resp


@router.get("/login/mfa")
def mfa_form(request: Request):
    if not request.state.sessao:
        return RedirectResponse("/login", status_code=303)
    return pagina(request, "mfa.html", proximo=request.query_params.get("proximo", "/"))


@router.post("/login/mfa")
async def mfa(request: Request):
    con = con_de(request)
    f = await form_de(request)
    s = request.state.sessao
    u = um(con, "SELECT * FROM usuarios WHERE id = ?", s["usuario_id"])
    passo = seguranca.passo_totp(u["mfa_segredo"] or "", f.get("codigo", ""))
    if passo is None or passo <= (u["mfa_ultimo_passo"] or 0):
        # código errado, ou já usado (um código só vale uma vez)
        falha_ip(ip_de(request))
        auditoria.registrar(con, "login.mfa", u, "usuario", u["id"], None, ip_de(request), "negado")
        con.execute("UPDATE sessoes SET mfa_falhas = mfa_falhas + 1 WHERE token_hash = ?", (seguranca._h(request.cookies.get(COOKIE, "")),))
        falhas = um(con, "SELECT mfa_falhas FROM sessoes WHERE token_hash = ?", seguranca._h(request.cookies.get(COOKIE, "")))
        if falhas and falhas["mfa_falhas"] >= seguranca.MFA_MAX_FALHAS:
            con.execute("DELETE FROM sessoes WHERE usuario_id = ?", (u["id"],))
            auditoria.registrar(con, "login.mfa_bloqueio", u, "usuario", u["id"], {"falhas": falhas["mfa_falhas"]}, ip_de(request), "negado")
            resp = RedirectResponse("/login", status_code=303)
            resp.delete_cookie(COOKIE)
            return resp
        return pagina(request, "mfa.html", erro="Código inválido ou expirado.", proximo=f.get("proximo", "/"))
    con.execute("UPDATE usuarios SET mfa_ultimo_passo = ? WHERE id = ?", (passo, u["id"]))
    seguranca.liberar_mfa(con, request.cookies.get(COOKIE))
    auditoria.registrar(con, "login.mfa", u, "usuario", u["id"], None, ip_de(request))
    proximo = f.get("proximo") or "/"
    return RedirectResponse(proximo if proximo.startswith("/") and not proximo.startswith("//") else "/", status_code=303)


@router.post("/sair")
async def sair(request: Request):
    con = con_de(request)
    u = getattr(request.state, "usuario", None)
    seguranca.encerrar_sessao(con, request.cookies.get(COOKIE))
    if u:
        auditoria.registrar(con, "logout", u, "usuario", u["id"], None, ip_de(request))
    resp = voltar("/login", ok="Sessão encerrada.")
    resp.delete_cookie(COOKIE)
    return resp


@router.get("/trocar-senha")
def trocar_form(request: Request):
    usuario_de(request)
    return pagina(request, "trocar_senha.html")


@router.post("/trocar-senha")
async def trocar(request: Request):
    con = con_de(request)
    u = usuario_de(request)
    f = await form_de(request)
    if not seguranca.conferir_senha(f.get("atual", ""), u["senha_hash"]):
        return pagina(request, "trocar_senha.html", erro="Senha atual incorreta.")
    nova = f.get("nova", "")
    if nova != f.get("confirmacao", ""):
        return pagina(request, "trocar_senha.html", erro="A confirmação não confere com a nova senha.")
    prob = seguranca.problemas_senha(nova, u["login"])
    if seguranca.conferir_senha(nova, u["senha_hash"]):
        prob.append("ser diferente da senha atual")
    if prob:
        return pagina(request, "trocar_senha.html", erro="A nova senha precisa " + "; ".join(prob) + ".")
    con.execute("UPDATE usuarios SET senha_hash = ?, trocar_senha = 0 WHERE id = ?", (seguranca.hash_senha(nova), u["id"]))
    # encerra as demais sessões do usuário
    con.execute("DELETE FROM sessoes WHERE usuario_id = ? AND token_hash != ?", (u["id"], request.state.sessao["token_hash"]))
    auditoria.registrar(con, "usuario.trocar_senha", u, "usuario", u["id"], None, ip_de(request))
    return voltar("/", ok="Senha alterada.")


@router.get("/mfa/configurar")
def mfa_config_form(request: Request):
    con = con_de(request)
    u = usuario_de(request)
    segredo = u["mfa_segredo"] if u["mfa_segredo"] and not u["mfa_ativo"] else seguranca.novo_segredo_totp()
    if not u["mfa_ativo"]:
        con.execute("UPDATE usuarios SET mfa_segredo = ? WHERE id = ?", (segredo, u["id"]))
    return pagina(request, "mfa_configurar.html", segredo=segredo, uri=seguranca.uri_totp(segredo, u["login"]),
                  obrigatorio=request.query_params.get("obrigatorio") == "1")


@router.post("/mfa/configurar")
async def mfa_config(request: Request):
    con = con_de(request)
    u = usuario_de(request)
    f = await form_de(request)
    u = um(con, "SELECT * FROM usuarios WHERE id = ?", u["id"])
    if u["mfa_ativo"]:
        return voltar("/", ok="MFA já está ativo.")
    if not seguranca.conferir_totp(u["mfa_segredo"] or "", f.get("codigo", "")):
        return pagina(request, "mfa_configurar.html", segredo=u["mfa_segredo"], uri=seguranca.uri_totp(u["mfa_segredo"], u["login"]),
                      erro="Código não confere. Verifique a hora do celular e digite o código atual.", obrigatorio=True)
    con.execute("UPDATE usuarios SET mfa_ativo = 1 WHERE id = ?", (u["id"],))
    auditoria.registrar(con, "usuario.mfa_ativar", u, "usuario", u["id"], None, ip_de(request))
    return voltar("/", ok="Autenticação em dois fatores ativada.")


@router.get("/privacidade")
def privacidade(request: Request):
    return pagina(request, "privacidade.html")
