"""Carrega certificado ICP-Brasil A1 (.pfx/.p12) num contexto TLS (autenticação mútua).

Requer o pacote opcional `cryptography` (pip install cryptography). Certificado A3 (token/cartão) não é
suportado no servidor: use o portal da central com a pessoa autenticada.
"""
from __future__ import annotations

import os
import tempfile


def carregar_pfx_em_contexto(ctx, caminho: str, senha: str) -> None:
    try:
        from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, pkcs12
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("Instale 'cryptography' para usar certificado A1 (pip install cryptography).") from e
    with open(caminho, "rb") as f:
        chave, cert, cadeia = pkcs12.load_key_and_certificates(f.read(), senha.encode() if senha else None)
    pem = chave.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()) + cert.public_bytes(Encoding.PEM)
    for c in cadeia or []:
        pem += c.public_bytes(Encoding.PEM)
    fd, tmp = tempfile.mkstemp(suffix=".pem")
    try:
        os.write(fd, pem)
        os.close(fd)
        ctx.load_cert_chain(tmp)
    finally:
        os.remove(tmp)
