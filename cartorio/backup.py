"""Cópia externa, retenção e restauração de backups (Prov. CNJ 213/2026, art. 12)."""
from __future__ import annotations

import hashlib
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

from .config import config


class ErroRestauracao(Exception):
    pass


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def copiar_externo(arquivo: Path, pasta: str) -> Path:
    """Copia o backup para outra pasta (outro disco, rede ou nuvem sincronizada) e confere o hash da cópia."""
    dest = Path(pasta)
    dest.mkdir(parents=True, exist_ok=True)
    alvo = dest / arquivo.name
    shutil.copy2(arquivo, alvo)
    if _sha(alvo) != _sha(arquivo):
        raise ErroRestauracao("A cópia externa não confere com o original")
    return alvo


def podar(pasta: Path, manter: int) -> int:
    """Remove os backups mais antigos, mantendo os `manter` mais recentes."""
    arqs = sorted(Path(pasta).glob("cartorio-*.db"), key=lambda p: p.name, reverse=True)
    for a in arqs[manter:]:
        a.unlink()
    return max(0, len(arqs) - manter)


def verificar_arquivo(arquivo: Path) -> None:
    """Integridade do SQLite e da cadeia de auditoria; levanta ErroRestauracao se algo não confere."""
    from .auditoria import verificar_cadeia
    try:
        con = sqlite3.connect(f"file:{arquivo}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        ok = con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        cadeia = verificar_cadeia(con) if ok else (False, 0, None)
        con.close()
    except sqlite3.DatabaseError as e:
        raise ErroRestauracao(f"o arquivo não é um banco válido ({e})") from e
    if not ok:
        raise ErroRestauracao("falha na verificação de integridade do banco")
    if not cadeia[0]:
        raise ErroRestauracao(f"a cadeia de auditoria está quebrada no evento {cadeia[2]}")


def restaurar(arquivo: str) -> Path:
    """Substitui o banco atual pelo backup, depois de verificá-lo. O banco atual é guardado ao lado, nunca apagado.
    O sistema deve estar fechado."""
    origem = Path(arquivo)
    if not origem.is_file():
        raise ErroRestauracao("arquivo de backup não encontrado")
    verificar_arquivo(origem)
    banco = Path(config.banco)
    guarda = banco.with_name(f"{banco.stem}-antes-da-restauracao-{datetime.now():%Y%m%d-%H%M%S}{banco.suffix}")
    if banco.exists():
        shutil.copy2(banco, guarda)
    for suf in ("-wal", "-shm"):
        outro = Path(str(banco) + suf)
        if outro.exists():
            outro.unlink()
    banco.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(origem, banco)
    return guarda
