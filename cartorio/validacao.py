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
    if "," not in s and re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")  # "1.500" é mil e quinhentos reais, não R$ 1,50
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


# ------------------------------------------------------------------ normalização de campos (um só lugar para o cliente e o servidor)

def formatar_cep(v: str) -> str:
    d = so_digitos(v)
    return f"{d[:5]}-{d[5:]}" if len(d) == 8 else (v or "").strip()


def formatar_telefone(v: str) -> str:
    d = so_digitos(v)
    if d.startswith("55") and len(d) in (12, 13):
        d = d[2:]
    if len(d) == 11:
        return f"({d[:2]}) {d[2:7]}-{d[7:]}"
    if len(d) == 10:
        return f"({d[:2]}) {d[2:6]}-{d[6:]}"
    return (v or "").strip()


def telefone_valido(v: str) -> bool:
    d = so_digitos(v)
    if d.startswith("55") and len(d) in (12, 13):
        d = d[2:]
    return len(d) in (10, 11) and d[0] != "0" and (len(d) == 10 or d[2] == "9")


def formatar_hora(v: str) -> str | None:
    """'930', '9h30', '9:5', '09:30' -> '09:30'; None quando não for uma hora válida."""
    s = (v or "").strip().lower().replace("h", ":").replace("min", "").strip(": ")
    if re.fullmatch(r"\d{1,2}", s):
        h, m = int(s), 0
    elif re.fullmatch(r"\d{1,2}:\d{1,2}(:\d{1,2})?", s):
        h, m = (int(x) for x in s.split(":")[:2])
    elif re.fullmatch(r"\d{3,4}", s):
        h, m = int(s[:-2]), int(s[-2:])
    else:
        return None
    return f"{h:02d}:{m:02d}" if h < 24 and m < 60 else None


def normalizar_data(v: str) -> str:
    """'05/12/2026', '05122026', '5/12/26' -> '2026-12-05' (ISO, como o sistema grava); texto inválido volta como veio."""
    s = (v or "").strip()
    if not s:
        return ""
    d = ler_data(s)
    if not d:
        dig = so_digitos(s)
        m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2}|\d{4})", s)
        try:
            if m:
                a = int(m.group(3))
                d = date(a + (2000 if a < 100 and a <= date.today().year % 100 else 1900 if a < 100 else 0), int(m.group(2)), int(m.group(1)))
            elif len(dig) == 8 and dig == s:
                d = date(int(dig[4:]), int(dig[2:4]), int(dig[:2]))
        except ValueError:
            d = None
    return d.isoformat() if d else s


def formatar_dinheiro(v: str) -> str:
    """'1234,5' | '1.234,50' | 'R$ 1234.5' -> '1.234,50'; texto inválido volta como veio."""
    s = (v or "").strip()
    if not s:
        return ""
    try:
        c = para_centavos(s)
    except ValueError:
        return s
    return reais(c).replace("R$ ", "")


def normalizar(tipo: str, valor) -> str:
    """Forma padrão gravada para cada tipo de campo. Nunca descarta o que não entende (a validação acusa depois)."""
    s = re.sub(r"\s+", " ", str(valor or "")).strip() if tipo != "area" else str(valor or "").strip()
    if not s:
        return ""
    if tipo in ("cpf", "cnpj", "doc"):
        return formatar_documento(s)
    if tipo == "data":
        return normalizar_data(s)
    if tipo == "hora":
        return formatar_hora(s) or s
    if tipo == "cep":
        return formatar_cep(s)
    if tipo == "telefone":
        return formatar_telefone(s)
    if tipo == "dinheiro":
        return formatar_dinheiro(s)
    if tipo in ("numero", "matricula"):
        return so_digitos(s) if re.fullmatch(r"[\d.\s]+", s) else s
    if tipo == "email":
        return s.lower()
    if tipo == "uf":
        return s.upper()
    return s


# ------------------------------------------------------------------ formulários avulsos (fora do passo a passo dos atos)

def tipo_pelo_nome(nome: str) -> str | None:
    """Tipo de máscara de um campo de formulário pelo nome. O mesmo critério vale no navegador (app.js, MASCARA_POR_NOME)."""
    n = nome.lower()
    if n == "cep" or n.endswith("_cep"):
        return "cep"
    if n in ("telefone", "celular", "whatsapp") or n.endswith("_telefone"):
        return "telefone"
    if n == "cpf" or n.endswith("_cpf"):
        return "cpf"
    if n in ("documento", "cpf_cnpj", "doc") or n.endswith("_doc_pessoa"):
        return "doc"
    if n == "cnpj" or n.endswith("_cnpj"):
        return "cnpj"
    if n in ("nascimento", "rg_emissao", "doc_emissao", "validade", "data") or n.startswith("data_") or n.endswith("_data"):
        return "data"
    if n == "hora" or n.startswith("hora_"):
        return "hora"
    if n in ("valor", "troco", "recebido") or n.startswith("valor_") or n.endswith("_valor"):
        return "dinheiro"
    if n == "email" or n.endswith("_email"):
        return "email"
    if n == "uf":
        return "uf"
    return None


def normalizar_formulario(f: dict) -> dict:
    """Aplica a forma padrão aos campos reconhecidos pelo nome. O que não for compatível (ex.: 'documento' com texto livre) fica como veio."""
    for nome, val in list(f.items()):
        if not isinstance(val, str) or not val.strip():
            continue
        tipo = tipo_pelo_nome(nome)
        if not tipo:
            continue
        s = val.strip()
        if tipo in ("cpf", "doc", "cep", "telefone") and not re.fullmatch(r"[\d.\-/()\s+]+", s):
            continue
        if tipo == "cnpj":
            f[nome] = cnpj_alfa_formatar(s) if cnpj_alfa_valido(s) else formatar_documento(s) if re.fullmatch(r"[\d.\-/\s]+", s) else s
            continue
        f[nome] = normalizar(tipo, s)
    return f


# ------------------------------------------------------------------ filiação: sempre pai e mãe, em campos separados

NAO_CONSTA = "Não consta"


def dividir_filiacao(texto: str) -> tuple[str, str]:
    """Migração do campo único antigo: devolve (pai, mãe). Aceita 'Pai: X; Mãe: Y', 'X e Y' (ordem pai e mãe, como na certidão) ou
    'Mãe e Pai'. Com um só nome (ou mais de dois), tudo vai para a mãe, que sempre consta, e o pai fica em branco para ser completado."""
    t = re.sub(r"\s+", " ", texto or "").strip()
    if not t:
        return "", ""
    rot = re.findall(r"(?i)\b(pai|m[ãa]e)\s*[:\-–]\s*([^;/|]+?)(?=\s*(?:[;/|]|\be\s+(?:pai|m[ãa]e)\b|$))", t)
    if rot:
        d = {("mae" if k.lower().startswith("m") else "pai"): n.strip(" ,.") for k, n in rot}
        return d.get("pai", ""), d.get("mae", "")
    partes = [p.strip(" ,.") for p in re.split(r"\s*(?:;|/|\||\s+e\s+)\s*", t) if p.strip(" ,.")]
    if len(partes) == 2:
        a, b = partes
        if re.fullmatch(r"(?i)m[ãa]e", a) or re.fullmatch(r"(?i)pai", b):
            return b, a
        return a, b
    return "", t


def validar_filiacao(pai: str, mae: str, rotulo_pai: str = "Nome do pai", rotulo_mae: str = "Nome da mãe") -> list[str]:
    """Nunca um campo só: mãe e pai separados e diferentes ('Não consta' é aceito para o pai não declarado)."""
    erros = []
    if len((mae or "").strip()) < 3:
        erros.append(f"{rotulo_mae}: informe (ou escreva “{NAO_CONSTA}”)")
    if len((pai or "").strip()) < 3:
        erros.append(f"{rotulo_pai}: informe (ou escreva “{NAO_CONSTA}”)")
    if pai and mae and pai.strip().lower() == mae.strip().lower() != NAO_CONSTA.lower():
        erros.append("Pai e mãe não podem ter o mesmo nome: preencha cada um no seu campo")
    return erros


# ------------------------------------------------------------------ conteúdo real dos arquivos digitalizados
_ASSINATURAS = {
    "application/pdf": (b"%PDF-",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/tiff": (b"II*\x00", b"MM\x00*"),
}


def conteudo_confere(tipo: str, conteudo: bytes) -> bool:
    """O arquivo tem a assinatura do formato declarado (não basta a extensão ou o tipo informado pelo navegador)."""
    marcas = _ASSINATURAS.get(tipo)
    return bool(marcas) and any(conteudo[:8].startswith(m) for m in marcas) if tipo != "application/pdf" else b"%PDF-" in conteudo[:1024]


def filtro_pessoas(q: str) -> tuple[str, tuple]:
    """Condição SQL para buscar pessoa por nome ou documento: CPF/CNPJ vale com ou sem máscara, inteiro ou parcial."""
    q = (q or "").strip()
    dig = so_digitos(q)
    sem_mascara = "replace(replace(replace(documento, '.', ''), '-', ''), '/', '')"
    if dig and not any(ch.isalpha() for ch in q):
        if len(dig) in (11, 14):
            return f"{sem_mascara} = ?", (dig,)
        return f"{sem_mascara} LIKE ?", (f"%{dig}%",)
    return "nome LIKE ?", (f"%{q}%",)
