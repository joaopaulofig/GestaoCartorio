"""Leitura automática (OCR) do escaneado — opcional, sem serviço externo.

Usa o programa `tesseract` (idioma por) se estiver instalado no computador; para PDF também o `pdftoppm`
(poppler). Sem eles, `texto()` devolve None e o sistema continua pedindo a última linha ao operador.
Instalação no Windows: UB-Mannheim/tesseract + poppler no PATH. Nenhum dado sai da máquina.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path


def disponivel() -> bool:
    return shutil.which("tesseract") is not None


def texto(conteudo: bytes, tipo: str) -> str | None:
    if not disponivel():
        return None
    ext = {"application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg", "image/tiff": "tif"}.get(tipo)
    if not ext:
        return None
    try:
        with tempfile.TemporaryDirectory() as d:
            origem = Path(d) / f"in.{ext}"
            origem.write_bytes(conteudo)
            imagens = [origem]
            if ext == "pdf":
                if not shutil.which("pdftoppm"):
                    return None
                subprocess.run(["pdftoppm", "-r", "200", "-png", str(origem), str(Path(d) / "p")], check=True, timeout=120)
                imagens = sorted(Path(d).glob("p*.png"))
            partes = []
            for img in imagens:
                r = subprocess.run(["tesseract", str(img), "-", "-l", "por", "--psm", "6"], capture_output=True, text=True, timeout=120)
                partes.append(r.stdout)
            return "\n".join(partes)
    except (OSError, subprocess.SubprocessError):
        return None


def ultima_linha_numerada(txt: str | None, maximo: int) -> int | None:
    """Maior número de linha (1..maximo) que inicia uma linha do texto lido; None se não achar."""
    if not txt:
        return None
    nums = [int(m.group(1)) for m in re.finditer(r"^\s*(\d{1,3})[\s.\-)]", txt, re.M) if 1 <= int(m.group(1)) <= maximo]
    return max(nums) if nums else None
