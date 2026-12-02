"""Configuração lida de variáveis de ambiente (nunca de constantes com segredos)."""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

BASE = Path(__file__).resolve().parent


def _bool(nome: str, padrao: bool) -> bool:
    v = os.environ.get(nome)
    if v is None:
        return padrao
    return v.strip().lower() in {"1", "true", "sim", "yes", "on"}


@dataclass
class Config:
    banco: Path = field(default_factory=lambda: Path(os.environ.get("CARTORIO_BANCO", BASE.parent / "dados" / "cartorio.db")))
    pasta_backup: Path = field(default_factory=lambda: Path(os.environ.get("CARTORIO_BACKUP", BASE.parent / "dados" / "backups")))
    # Cookie "Secure" exige HTTPS. Em produção, publique atrás de HTTPS e deixe ligado.
    cookie_seguro: bool = field(default_factory=lambda: _bool("CARTORIO_COOKIE_SEGURO", False))
    sessao_minutos: int = field(default_factory=lambda: int(os.environ.get("CARTORIO_SESSAO_MINUTOS", "30")))
    max_tentativas_login: int = 5
    bloqueio_minutos: int = 15
    senha_min: int = 10
    # Modo das integrações: "simulado" (padrão) ou "producao" (exige credenciais de cada central).
    modo_integracoes: str = field(default_factory=lambda: os.environ.get("CARTORIO_INTEGRACOES", "simulado"))
    chave_segredo: str = field(default_factory=lambda: os.environ.get("CARTORIO_CHAVE", ""))

    def __post_init__(self) -> None:
        self.banco = Path(self.banco)
        self.pasta_backup = Path(self.pasta_backup)
        if not self.chave_segredo:
            # Sem CARTORIO_CHAVE, gera uma chave e a guarda ao lado do banco (fora do Git).
            arq = self.banco.parent / ".chave"
            try:
                if arq.exists():
                    self.chave_segredo = arq.read_text().strip()
                else:
                    arq.parent.mkdir(parents=True, exist_ok=True)
                    self.chave_segredo = secrets.token_hex(32)
                    arq.write_text(self.chave_segredo)
                    arq.chmod(0o600)
            except OSError:
                self.chave_segredo = secrets.token_hex(32)


config = Config()
