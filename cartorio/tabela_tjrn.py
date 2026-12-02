"""Leitura da Tabela de Custas e Emolumentos do TJRN (Lei Estadual 11.038/2021, Anexo II).

A tabela oficial é publicada em PDF. Este módulo lê o texto extraído do PDF (``pdftotext -layout``)
e devolve os itens com código de serviço, descrição, faixa de valores e as parcelas da lei:
emolumentos, FDJ, FRMP, FCRCPN e FUNAF. O ISS não faz parte da tabela: é calculado pelo sistema
sobre os emolumentos, com a alíquota do município informada no cadastro da serventia.

Uso pela linha de comando (para uma tabela nova):
    pdftotext -layout Tabela-de-Custas-2027.pdf tabela.txt
    python -m cartorio importar-tabela tabela.txt --versao TJRN-2027 --vigencia 2027-01-01
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

ARQUIVO_2026 = Path(__file__).resolve().parent / "dados" / "tabela_tjrn_2026.json"
VERSAO_2026 = "TJRN-2026"
VIGENCIA_2026 = "2026-03-19"
FONTE_2026 = ("Lei Estadual nº 11.038/2021 – Anexo II (Serviços Extrajudiciais), valores atualizados pelo índice 1,0521, "
              "publicada em 19/03/2026 (Tabela de Custas TJRN 2026, versão 1.0)")

_MON = r"R\$\s*-?[\d\.]*\d,\d{2}"
_LINHA = re.compile(r"^\s*(\d{7})\s+(.*?)\s*((?:" + _MON + r"\s*){6})\s*$")
_VAL = re.compile(_MON)
_FX = re.compile(r"^(de|até|ate|acima|por cada|mais de|valor máximo|\d)", re.I)

ATRIBUICAO_POR_PREFIXO = {"21": "protesto", "22": "notas", "23": "rcpn", "24": "rcpj", "25": "rtd", "26": "ri"}

_NUM_EXTENSO = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "três": 3, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7,
                "oito": 8, "nove": 9, "dez": 10, "onze": 11, "doze": 12, "quinze": 15, "vinte": 20, "trinta": 30, "cinquenta": 50}


def _centavos(s: str) -> int:
    s = s.replace("R$", "").strip().replace(".", "").replace(",", ".")
    return round(float(s) * 100)


def _numero(s: str) -> int:
    """Número da faixa em centésimos (R$ em centavos; m², ha e folhas multiplicados por 100)."""
    s = s.strip().lower()
    if s in _NUM_EXTENSO:
        return _NUM_EXTENSO[s] * 100
    if "," in s:
        return round(float(s.replace(".", "").replace(",", ".")) * 100)
    return int(s.replace(".", "")) * 100


def unidade_de(texto: str) -> str:
    t = texto.lower()
    if "m²" in t or " m2" in t:
        return "m2"
    if re.search(r"\bha\b|hectare", t):
        return "ha"
    if "folha" in t:
        return "folhas"
    if "ano" in t:
        return "anos"
    return "R$"


def faixa_de(item: str) -> tuple[int | None, int | None]:
    """Extrai (mínimo, máximo) da discriminação da faixa. Sem faixa: (None, None)."""
    t = re.sub(r"\([^)]*\)", " ", item.lower())
    t = t.replace("r$", " ").replace("m²", " ").replace("hectares", " ").replace(" ha", " ")
    num = r"(\d[\d\.]*(?:,\d+)?|" + "|".join(_NUM_EXTENSO) + r")"
    m = re.search(r"\bde\s+" + num + r"\s*(?:[a-zç]+\s+)?(?:a|até|ate)\s+" + num, t)
    if m:
        return _numero(m.group(1)), _numero(m.group(2))
    m = re.search(r"\b(?:até|ate)\s+" + num, t)
    if m:
        return 0, _numero(m.group(1))
    m = re.search(r"\b(?:acima de|mais de)\s+" + num, t)
    if m:
        mn = _numero(m.group(1))
        return (mn if "," in m.group(1) else mn + 1), None
    return None, None


def ler_texto(texto: str) -> list[dict]:
    tabela = subtabela = grupo = ""
    pend: list[str] = []
    em_notas = False
    itens: list[dict] = []
    for linha in texto.splitlines():
        t = linha.strip()
        if (not t or "Lumera" in t or t.startswith("CÓDIGO") or re.match(r"^\d{1,3}$", t) or t.startswith("Índice")
                or t.startswith("ANEXO II")):
            continue
        if re.match(r"^TABELA\s", t):
            tabela, subtabela, grupo, pend, em_notas = re.sub(r"\s+", " ", t), "", "", [], False
            continue
        if re.match(r"^[A-H] [–-] ", t):
            subtabela, grupo, pend, em_notas = t, "", [], False
            continue
        if t.startswith("NOTAS EXPLICATIVAS") or t.startswith("NOTA EXPLICATIVA"):
            pend, em_notas = [], True
            continue
        m = _LINHA.match(linha)
        if not m:
            if not em_notas:
                pend.append(t)
            continue
        em_notas = False
        cod, desc, vals = m.groups()
        v = [_centavos(x) for x in _VAL.findall(vals)]
        desc = desc.strip()
        if _FX.match(desc):
            if pend:
                grupo = " ".join(p for p in pend if p not in ("Outros",))
                pend = []
            completo = (grupo + " — " if grupo else "") + desc
        else:
            pre = [p for p in pend if p not in ("Outros", "Certidões")]
            completo = " ".join(pre + [desc]) if pre else desc
            pend = []
        bmin, bmax = faixa_de(desc)
        itens.append({
            "codigo": cod, "atribuicao": ATRIBUICAO_POR_PREFIXO.get(cod[:2], "outros"),
            "tabela": tabela, "subtabela": subtabela, "descricao": re.sub(r"\s+", " ", completo).strip(), "item": desc,
            "emolumento": v[0], "fdj": v[1], "frmp": v[2], "fcrcpn": v[3], "funaf": v[4], "total_publicado": v[5],
            "base_min": bmin, "base_max": bmax, "unidade": unidade_de(completo) if bmin is not None else "",
        })
    return itens


def carregar_2026() -> list[dict]:
    return json.loads(ARQUIVO_2026.read_text(encoding="utf-8"))


def normalizar(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
