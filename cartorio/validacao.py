"""Validações e formatações usadas pelos formulários e pelo passo a passo dos atos."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation


def so_digitos(v: str) -> str:
    return re.sub(r"\D", "", v or "")


def cpf_valido(cpf: str) -> bool:
    d = so_digitos(cpf)
    if len(d) != 11 or d == d[0] * 11:
        return False
    for n in (9, 10):
        s = sum(int(d[i]) * (n + 1 - i) for i in range(n))
        dv = (s * 10) % 11 % 10
        if dv != int(d[n]):
            return False
    return True


def cnpj_valido(cnpj: str) -> bool:
    d = so_digitos(cnpj)
    if len(d) != 14 or d == d[0] * 14:
        return False
    pesos1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    pesos2 = [6] + pesos1
    for pesos, pos in ((pesos1, 12), (pesos2, 13)):
        s = sum(int(d[i]) * pesos[i] for i in range(pos))
        dv = 0 if s % 11 < 2 else 11 - s % 11
        if dv != int(d[pos]):
            return False
    return True


def formatar_documento(doc: str) -> str:
    d = so_digitos(doc)
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    return doc or ""


def para_centavos(v) -> int:
    """'1.234,56' | '1234.56' | 1234.56 -> 123456."""
    if v is None or v == "":
        return 0
    if isinstance(v, int):
        return v * 100
    s = str(v).strip().replace("R$", "").replace(" ", "")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return int((Decimal(s) * 100).quantize(Decimal("1")))
    except InvalidOperation:
        raise ValueError(f"valor inválido: {v}")


def reais(centavos: int | None) -> str:
    c = int(centavos or 0)
    sinal = "-" if c < 0 else ""
    c = abs(c)
    inteiro = f"{c // 100:,}".replace(",", ".")
    return f"{sinal}R$ {inteiro},{c % 100:02d}"


def ler_data(v: str) -> date | None:
    if not v:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(v.strip(), fmt).date()
        except ValueError:
            pass
    return None


def data_br(v) -> str:
    if not v:
        return ""
    if isinstance(v, (date, datetime)):
        d = v
    else:
        s = str(v)
        try:
            d = datetime.fromisoformat(s)
        except ValueError:
            return s
    return d.strftime("%d/%m/%Y %H:%M") if isinstance(d, datetime) and (d.hour or d.minute) else d.strftime("%d/%m/%Y")


# Feriados nacionais fixos. Feriados municipais/estaduais e pontos facultativos do TJRN
# devem ser cadastrados pela serventia (ver catálogo de prazos).
FERIADOS_FIXOS = {(1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (11, 20), (12, 25),
                  (10, 3)}  # 3/10: Mártires de Cunhaú e Uruaçu (feriado estadual RN, Lei 8.913/2006)


def dia_util(d: date, extras: set[date] | None = None) -> bool:
    return d.weekday() < 5 and (d.month, d.day) not in FERIADOS_FIXOS and d not in (extras or set())


def somar_dias_uteis(inicio: date, n: int, extras: set[date] | None = None) -> date:
    d = inicio
    contados = 0
    while contados < n:
        d += timedelta(days=1)
        if dia_util(d, extras):
            contados += 1
    return d


# ------------------------------------------------------------------ CNPJ alfanumérico (IN RFB 2.229/2024; NT 009 da NFS-e)

def _valor_cnpj(c: str) -> int:
    return ord(c) - 48  # '0'-'9' -> 0-9 e 'A'-'Z' -> 17-42


def cnpj_normalizar(v: str) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", v or "").upper()


def cnpj_alfa_valido(v: str) -> bool:
    """Valida CNPJ numérico ou alfanumérico: 12 posições (raiz+ordem) + 2 dígitos verificadores (módulo 11, pesos 2 a 9)."""
    d = cnpj_normalizar(v)
    if len(d) != 14 or not re.fullmatch(r"[0-9A-Z]{12}[0-9]{2}", d) or d == d[0] * 14:
        return False
    for pos in (12, 13):
        pesos = [(i % 8) + 2 for i in range(pos)][::-1]
        s = sum(_valor_cnpj(d[i]) * pesos[i] for i in range(pos))
        dv = 0 if s % 11 < 2 else 11 - s % 11
        if dv != int(d[pos]):
            return False
    return True


def cnpj_alfa_formatar(v: str) -> str:
    d = cnpj_normalizar(v)
    return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}" if len(d) == 14 else v
