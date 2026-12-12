"""Certificado HTTPS autoassinado para a rede interna da serventia."""
from __future__ import annotations

import ipaddress
import socket
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import config


def gerar_autoassinado(nome: str = "", dias: int = 825, pasta: Path | None = None) -> tuple[Path, Path]:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    nome = nome or socket.gethostname()
    pasta = Path(pasta or config.banco.parent / "tls")
    pasta.mkdir(parents=True, exist_ok=True)
    chave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    sujeito = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, nome), x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Sistema Cartorario RN")])
    nomes = [x509.DNSName(nome), x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
    try:
        nomes.append(x509.IPAddress(ipaddress.ip_address(socket.gethostbyname(nome))))
    except (OSError, ValueError):
        pass
    agora = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(sujeito).issuer_name(sujeito).public_key(chave.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(agora - timedelta(minutes=5))
            .not_valid_after(agora + timedelta(days=dias))
            .add_extension(x509.SubjectAlternativeName(nomes), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .sign(chave, hashes.SHA256()))
    arq_cert, arq_chave = pasta / "cartorio.crt", pasta / "cartorio.key"
    arq_cert.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    arq_chave.write_bytes(chave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    try:
        arq_chave.chmod(0o600)
    except OSError:
        pass
    return arq_cert, arq_chave
