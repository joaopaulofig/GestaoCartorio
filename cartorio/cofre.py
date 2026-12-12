"""Criptografia dos anexos em repouso (LGPD art. 46: medidas técnicas de segurança).

Os arquivos digitalizados (documentos, anexos dos atos, digitalizações do balcão) são gravados
cifrados (Fernet: AES-128-CBC + HMAC-SHA256). O hash SHA-256 registrado no banco continua sendo o
do conteúdo original, então a verificação de integridade não muda.

- Chave: variável CARTORIO_CHAVE_ANEXOS (chave Fernet) ou, na falta dela, `dados/.chave-anexos`,
  criada na primeira gravação. **Guarde a chave na cópia de segurança, separada dos arquivos**:
  sem ela os anexos cifrados não podem ser lidos.
- Desligar (não recomendado): CARTORIO_CRIPTOGRAFAR_ANEXOS=0. Arquivos antigos em texto claro
  continuam legíveis; `python -m cartorio criptografar-anexos` cifra os que já existem.
- Não substitui a criptografia do disco (BitLocker): protege contra cópia dos arquivos soltos.
"""
from __future__ import annotations

import os
from pathlib import Path

from .config import config

MAGIA = b"CARTORIO-ENC1\n"


def _ativo() -> bool:
    return os.environ.get("CARTORIO_CRIPTOGRAFAR_ANEXOS", "1").strip().lower() not in {"0", "false", "nao", "não", "no", "off"}


def _fernet():
    from cryptography.fernet import Fernet
    chave = os.environ.get("CARTORIO_CHAVE_ANEXOS", "").strip()
    if not chave:
        arq = config.banco.parent / ".chave-anexos"
        if arq.exists():
            chave = arq.read_text().strip()
        else:
            arq.parent.mkdir(parents=True, exist_ok=True)
            chave = Fernet.generate_key().decode()
            arq.write_text(chave)
            try:
                arq.chmod(0o600)
            except OSError:
                pass
    return Fernet(chave.encode())


def cifrado(conteudo: bytes) -> bool:
    return conteudo.startswith(MAGIA)


def gravar(destino: Path, conteudo: bytes) -> None:
    destino = Path(destino)
    destino.write_bytes(MAGIA + _fernet().encrypt(conteudo) if _ativo() else conteudo)


def ler(caminho) -> bytes:
    bruto = Path(caminho).read_bytes()
    if not cifrado(bruto):
        return bruto  # arquivo anterior à criptografia
    return _fernet().decrypt(bruto[len(MAGIA):])


def resposta(caminho, tipo: str | None, nome: str):
    """Resposta HTTP com o conteúdo decifrado (sem gravar arquivo temporário)."""
    from urllib.parse import quote

    from fastapi.responses import Response
    return Response(ler(caminho), media_type=tipo or "application/octet-stream",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(nome)}"})


def criptografar_existentes(con) -> dict:
    """Cifra os arquivos antigos (texto claro). Retorna contagens."""
    total = feitos = ausentes = 0
    for tabela in ("documentos", "anexos", "digitalizacoes"):
        for r in con.execute(f"SELECT caminho FROM {tabela}").fetchall():
            total += 1
            p = Path(r["caminho"])
            if not p.exists():
                ausentes += 1
                continue
            bruto = p.read_bytes()
            if not cifrado(bruto):
                gravar(p, bruto)
                feitos += 1
    return {"total": total, "cifrados_agora": feitos, "ausentes": ausentes}
