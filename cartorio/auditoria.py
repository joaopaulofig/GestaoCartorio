"""Trilha de auditoria encadeada por hash (append-only).

Cada evento guarda o hash do anterior. Qualquer alteração direta no arquivo do banco quebra a
cadeia e é apontada por verificar_cadeia(). Atende ao Prov. CNJ 213/2026, art. 10 (logs com usuário,
data/hora até o segundo, ação e resultado, protegidos contra alteração e exclusão).
"""
from __future__ import annotations

import hashlib
import json

from .db import agora, transacao, um

GENESIS = "0" * 64


def _calc(anterior: str, quando: str, login: str, acao: str, entidade: str, entidade_id: str, detalhes: str, resultado: str) -> str:
    base = "|".join([anterior, quando, login or "", acao, entidade or "", entidade_id or "", detalhes or "", resultado])
    return hashlib.sha256(base.encode()).hexdigest()


def registrar(con, acao: str, usuario=None, entidade: str = "", entidade_id="", detalhes: dict | str | None = None,
              ip: str = "", resultado: str = "ok") -> None:
    if isinstance(detalhes, dict):
        detalhes = json.dumps(detalhes, ensure_ascii=False, sort_keys=True, default=str)
    detalhes = detalhes or ""
    with transacao(con):  # sem isto, dois pedidos simultâneos leem o mesmo último hash e a cadeia bifurca
        _incluir(con, acao, usuario, entidade, entidade_id, detalhes, ip, resultado)


def _incluir(con, acao, usuario, entidade, entidade_id, detalhes: str, ip: str, resultado: str) -> None:
    ult = um(con, "SELECT hash FROM auditoria ORDER BY id DESC LIMIT 1")
    anterior = ult["hash"] if ult else GENESIS
    quando = agora()
    login = usuario["login"] if usuario else ""
    h = _calc(anterior, quando, login, acao, entidade, str(entidade_id), detalhes, resultado)
    con.execute(
        "INSERT INTO auditoria(quando, usuario_id, login, acao, entidade, entidade_id, detalhes, ip, resultado, hash_anterior, hash)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (quando, usuario["id"] if usuario else None, login, acao, entidade, str(entidade_id), detalhes, ip, resultado, anterior, h),
    )


def verificar_cadeia(con) -> tuple[bool, int, int | None]:
    """Retorna (íntegra, eventos conferidos, id do primeiro evento com problema)."""
    anterior = GENESIS
    n = 0
    for r in con.execute("SELECT * FROM auditoria ORDER BY id"):
        esperado = _calc(anterior, r["quando"], r["login"], r["acao"], r["entidade"], r["entidade_id"], r["detalhes"], r["resultado"])
        if r["hash_anterior"] != anterior or r["hash"] != esperado:
            return False, n, r["id"]
        anterior = r["hash"]
        n += 1
    return True, n, None
