"""Senhas, sessões, CSRF, MFA (TOTP) e permissões por perfil.

- Senhas com scrypt (hashlib, sem dependência externa), sal aleatório por usuário.
- Sessão: token aleatório no cookie HttpOnly/SameSite=Strict; no banco fica só o SHA-256 do token.
- MFA por TOTP (RFC 6238), compatível com Google Authenticator, Microsoft Authenticator etc.
  O Prov. CNJ 213/2026, art. 5º, exige contas individuais e MFA como regra em sistemas críticos.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from datetime import datetime, timedelta

from .config import config
from .db import agora, um

# ------------------------------------------------------------------ senhas

def hash_senha(senha: str) -> str:
    sal = secrets.token_bytes(16)
    dk = hashlib.scrypt(senha.encode(), salt=sal, n=2**14, r=8, p=1, dklen=32)
    return "scrypt$16384$8$1$" + base64.b64encode(sal).decode() + "$" + base64.b64encode(dk).decode()


def conferir_senha(senha: str, guardado: str) -> bool:
    try:
        _, n, r, p, sal, dk = guardado.split("$")
        calc = hashlib.scrypt(senha.encode(), salt=base64.b64decode(sal), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(calc, base64.b64decode(dk))
    except Exception:
        return False


SENHAS_FRACAS = {"cartorio123", "1234567890", "senha12345", "cartorio@1", "admin12345", "mudar@1234"}


def problemas_senha(senha: str, login: str = "") -> list[str]:
    p = []
    if len(senha) < config.senha_min:
        p.append(f"ter pelo menos {config.senha_min} caracteres")
    if not any(c.isupper() for c in senha) or not any(c.islower() for c in senha):
        p.append("misturar letras maiúsculas e minúsculas")
    if not any(c.isdigit() for c in senha):
        p.append("ter pelo menos um número")
    if senha.isalnum():
        p.append("ter pelo menos um símbolo (por exemplo ! @ # $ %)")
    if login and login.lower() in senha.lower():
        p.append("não conter o seu login")
    if senha.lower() in SENHAS_FRACAS:
        p.append("não ser uma senha comum")
    return p


# ------------------------------------------------------------------ TOTP

def novo_segredo_totp() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _totp(segredo: str, contador: int) -> str:
    chave = base64.b32decode(segredo + "=" * (-len(segredo) % 8))
    h = hmac.new(chave, struct.pack(">Q", contador), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    codigo = (struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 1_000_000
    return f"{codigo:06d}"


def codigo_totp(segredo: str, instante: float | None = None) -> str:
    return _totp(segredo, int((instante or time.time()) // 30))


def conferir_totp(segredo: str, codigo: str, janela: int = 1) -> bool:
    codigo = (codigo or "").strip().replace(" ", "")
    if not codigo.isdigit() or len(codigo) != 6:
        return False
    passo = int(time.time() // 30)
    return any(hmac.compare_digest(_totp(segredo, passo + d), codigo) for d in range(-janela, janela + 1))


def uri_totp(segredo: str, login: str, emissor: str = "Sistema Cartorario RN") -> str:
    from urllib.parse import quote
    return f"otpauth://totp/{quote(emissor)}:{quote(login)}?secret={segredo}&issuer={quote(emissor)}&digits=6&period=30"


# ------------------------------------------------------------------ sessões

def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def criar_sessao(con, usuario_id: int, ip: str, agente: str, mfa_pendente: bool) -> str:
    token = secrets.token_urlsafe(32)
    expira = datetime.now() + timedelta(minutes=config.sessao_minutos)
    con.execute(
        "INSERT INTO sessoes(token_hash, usuario_id, csrf, criado_em, expira_em, ip, agente, mfa_pendente) VALUES (?,?,?,?,?,?,?,?)",
        (_h(token), usuario_id, secrets.token_urlsafe(24), agora(), expira.isoformat(sep=" ", timespec="seconds"), ip, agente[:200], int(mfa_pendente)),
    )
    return token


def obter_sessao(con, token: str | None):
    if not token:
        return None
    s = um(con, "SELECT * FROM sessoes WHERE token_hash = ?", _h(token))
    if not s:
        return None
    if s["expira_em"] < agora():
        con.execute("DELETE FROM sessoes WHERE token_hash = ?", (_h(token),))
        return None
    # expiração deslizante por inatividade
    expira = datetime.now() + timedelta(minutes=config.sessao_minutos)
    con.execute("UPDATE sessoes SET expira_em = ? WHERE token_hash = ?", (expira.isoformat(sep=" ", timespec="seconds"), _h(token)))
    return s


def encerrar_sessao(con, token: str | None) -> None:
    if token:
        con.execute("DELETE FROM sessoes WHERE token_hash = ?", (_h(token),))


def liberar_mfa(con, token: str) -> None:
    con.execute("UPDATE sessoes SET mfa_pendente = 0 WHERE token_hash = ?", (_h(token),))


# ------------------------------------------------------------------ permissões

PERMISSOES = {
    "protocolo.criar": "Abrir protocolos e cadastrar atos",
    "protocolo.ver": "Consultar protocolos e atos",
    "ato.editar": "Preencher o passo a passo dos atos",
    "ato.conferir": "Conferir e aprovar atos para selagem",
    "ato.selar": "Emitir o selo digital do ato",
    "ato.cancelar": "Cancelar atos e selos (com motivo)",
    "pessoa.ver": "Consultar pessoas (dados mascarados)",
    "pessoa.editar": "Cadastrar e corrigir pessoas",
    "pessoa.revelar": "Ver CPF/CNPJ e contatos completos (registrado na auditoria)",
    "caixa.operar": "Abrir/fechar caixa e receber pagamentos",
    "caixa.estornar": "Estornar pagamentos",
    "caixa.relatorios": "Relatórios de caixa e conciliação selos × caixa",
    "nfse.ver": "Consultar notas fiscais de serviço (NFS-e)",
    "nfse.emitir": "Emitir e cancelar NFS-e",
    "livro.ver": "Consultar o Livro Diário Auxiliar da Receita e da Despesa",
    "livro.lancar": "Lançar despesas no Livro Diário Auxiliar",
    "selo.ver": "Consultar selos e rastreabilidade",
    "selo.gerir": "Cadastrar lotes de selos e cancelar selos",
    "integracao.ver": "Consultar fila das centrais",
    "integracao.gerir": "Reprocessar e registrar envio manual às centrais",
    "auditoria.ver": "Consultar trilha de auditoria",
    "lgpd.gerir": "Solicitações de titulares, incidentes e consentimentos",
    "admin.usuarios": "Gerir usuários e perfis",
    "admin.config": "Configurar a serventia",
    "admin.tabela": "Gerir tabela de emolumentos",
    "admin.backup": "Gerar e conferir backups",
}

_OPERACAO = {"protocolo.criar", "protocolo.ver", "ato.editar", "pessoa.ver", "pessoa.editar"}

PERFIS = {
    "admin": ("Administrador da serventia", set(PERMISSOES)),
    "oficial": ("Tabelião / Registrador / Substituto", set(PERMISSOES) - {"admin.usuarios", "admin.backup"}),
    "escrevente": ("Escrevente autorizado", _OPERACAO | {"nfse.ver", "ato.conferir", "ato.selar", "selo.ver", "integracao.ver", "pessoa.revelar"}),
    "atendente": ("Atendente / auxiliar", _OPERACAO | {"selo.ver"}),
    "caixa": ("Caixa", {"protocolo.ver", "pessoa.ver", "caixa.operar", "caixa.relatorios", "selo.ver", "nfse.ver", "nfse.emitir"}),
    "auditor": ("Auditor / correição (somente leitura)", {"protocolo.ver", "pessoa.ver", "selo.ver", "caixa.relatorios", "integracao.ver", "auditoria.ver", "nfse.ver", "livro.ver"}),
    "encarregado": ("Encarregado de dados (DPO)", {"pessoa.ver", "pessoa.revelar", "lgpd.gerir", "auditoria.ver"}),
}

# MFA obrigatório para todos os perfis em instalação real (Prov. CNJ 213/2026, art. 5º); a demonstração o desliga.
PERFIS_MFA_OBRIGATORIO = set(PERFIS)  # decisão do oficial (12/12/2026): MFA para todos os usuários


def pode(usuario, permissao: str) -> bool:
    if not usuario:
        return False
    perfil = PERFIS.get(usuario["perfil"])
    if not perfil:
        return False
    chaves = usuario.keys() if hasattr(usuario, "keys") else []
    mais = set(filter(None, (usuario["permissoes_mais"] if "permissoes_mais" in chaves else "").split(",")))
    menos = set(filter(None, (usuario["permissoes_menos"] if "permissoes_menos" in chaves else "").split(",")))
    return permissao in ((perfil[1] | mais) - menos)


def atua_em(usuario, atribuicao: str) -> bool:
    lista = [a for a in (usuario["atribuicoes"] or "").split(",") if a]
    return not lista or atribuicao in lista


def mascarar_documento(doc: str) -> str:
    d = "".join(c for c in (doc or "") if c.isdigit())
    if len(d) == 11:
        return f"***.{d[3:6]}.{d[6:9]}-**"
    if len(d) == 14:
        return f"**.***.{d[5:8]}/{d[8:12]}-**"
    return "***" if d else ""


def mascarar_texto(t: str) -> str:
    t = t or ""
    if "@" in t:
        u, _, dom = t.partition("@")
        return (u[:2] + "***@" + dom) if u else "***"
    if len(t) <= 4:
        return "***" if t else ""
    return t[:2] + "*" * (len(t) - 4) + t[-2:]
