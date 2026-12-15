"""Tabela de emolumentos do TJRN e motor de cálculo com memória.

A tabela oficial (Lei Estadual nº 11.038/2021, Anexo II, publicada em 19/03/2026) vem instalada.
Cada serviço tem o código da lei (o mesmo usado pelo SIEX na tag <referenciaDeCustas>) e as parcelas:
emolumentos, FDJ (taxa de fiscalização, tag <valorTjrn>), FRMP, FCRCPN (tag <valorFundo>) e FUNAF
(tag <valorfpge>). O ISS não vem da tabela: é calculado sobre os emolumentos com a alíquota do
município informada no cadastro da serventia (tag <valorissqn>).

Regras do SIEX 2.7 aplicadas aqui:
- um lançamento por serviço, com a quantidade de atos idênticos (Tabela 23 do manual);
- redutores tributários do Anexo XIII (valores "corrigidos");
- cortesia: o tabelião abre mão de parte dos emolumentos (tag <valorcortesia>);
- arredondamento matemático na segunda casa decimal (item 2.4 do manual).
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from . import tabela_tjrn
from .db import todos, um

PARCELAS = ("emolumento", "fdj", "frmp", "fcrcpn", "funaf")
ROTULOS = {"emolumento": "Emolumentos", "fdj": "FDJ (taxa de fiscalização)", "frmp": "FRMP", "fcrcpn": "FCRCPN", "funaf": "FUNAF",
           "iss": "ISS municipal"}

# Tabela 13 do manual SIEX 2.7 (redutores tributários) e Anexo XIII (regras de cálculo)
REDUTORES = {
    1: ("Programa Minha Casa, Minha Vida (PMCMV) – 50%", ["2600101-2600103", "2600104-2600244", "2600670-2600816", "2600960-2600961",
                                                          "2600962-2601243", "2601437-2601577", "2601578-2601584"]),
    2: ("Programa Minha Casa, Minha Vida (PMCMV FAR/FDS) – 75%", ["2600101-2600103", "2600104-2600244", "2600670-2600816",
                                                                  "2600960-2600961", "2600962-2601243", "2601437-2601577", "2601578-2601584"]),
    3: ("Sistema Financeiro Habitacional (art. 290 da Lei 6.015/73)", ["2600101-2600103", "2600104-2600244", "2601437-2601577",
                                                                      "2601578-2601584"]),
    4: ("Protesto de título de ME ou EPP (art. 73 da LC 123/2006)", ["2100101-2100211"]),
    5: ("Financiamento Rural (Lei 13.986/2020) – Prenotação", ["2600103"]),
    6: ("Financiamento Rural (Lei 13.986/2020) – Registro Livro 2 (cédulas hipotecárias)", ["2600104-2600244"]),
    7: ("Financiamento Rural (Lei 13.986/2020) – Averbação", ["2601437-2601577"]),
    8: ("Financiamento Rural (Lei 13.986/2020) – Cancelamento", ["2601437-2601577"]),
    9: ("Certidão de inteiro teor de matrícula eletrônica (Prov. CNJ 127/2022)", ["2601584"]),
    10: ("Financiamento Rural (Lei 13.986/2020) – Registro Livro 3 (cédulas pignoratícias)", ["2600817-2600957"]),
    11: ("Carta de Crédito Imobiliário (art. 18 da Lei 10.931/2004)", ["2600104-2600244", "2600960", "2601437-2601577"]),
    12: ("Replicação de atos em matrículas recipiendárias (art. 273-A da Lei 6.015/73)", ["2600101-2601600"]),
    13: ("Monitor Registral (art. 6º, nota 13, Lei 11.304/2022)", ["2601578"]),
    14: ("Averbação por meio do Sistema de Consórcios (art. 45 da Lei 11.795/2008)", ["2600960"]),
    15: ("Financiamento Rural (Lei 13.986/2020) – Registro Livro 3 (cédulas hipotecárias e pignoratícias)", ["2600817-2600957"]),
    16: ("Retificação de serviços isentos", ["2100101-2699999"]),
}

# Tabela 10 do manual SIEX 2.7 (motivo da isenção)
MOTIVOS_ISENCAO = {
    1: "Órgãos Públicos",
    2: "Justiça Gratuita",
    3: "Gratuidade Registro Civil (Lei nº 9.534/1997)",
    4: "Retificação por erro do Cartório (art. 3º, IV, Lei Federal 10.169/2000)",
    5: "Regularização Fundiária Urbana e Rural (REURB-S)",
    6: "Deslocamento de competência por criação de nova serventia (art. 299 do Código de Normas – Prov. 156/2016)",
    7: "Declaração de pobreza (art. 3º da Lei 11.441/2007 e art. 6º da Res. CNJ 35/2007) em inventário, partilha, separação e divórcio",
    8: "Outros casos autorizados pela Corregedoria",
}


def _q(valor) -> int:
    """Arredonda centavos (Decimal) pela regra matemática (meio para cima)."""
    return int(Decimal(valor).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def no_intervalo(servico: str, faixas: list[str]) -> bool:
    for f in faixas:
        a, _, b = f.partition("-")
        if (b and a <= servico <= b) or servico == a:
            return True
    return False


# ------------------------------------------------------------------ carga da tabela

def importar(con, itens: list[dict], versao: str, vigencia: str, fonte: str, homologada: bool = True) -> int:
    """Grava uma versão da tabela. Itens repetidos (mesmo código e faixa) recebem variante."""
    vistos: dict[tuple, int] = defaultdict(int)
    n = 0
    for it in itens:
        chave = (it["codigo"], it.get("base_min"), it.get("base_max"))
        vistos[chave] += 1
        variante = it.get("variante") or ""
        if vistos[chave] > 1 and not variante:
            variante = "comercial" if "omercial" in it["descricao"] else f"v{vistos[chave]}"
        elif not variante and "Residencial" in it["descricao"]:
            variante = "residencial"
        cod = it["codigo"]
        if it.get("base_min") is not None:
            cod += f"#{it['base_min']}"
        if variante:
            cod += f"#{variante}"
        con.execute(
            "INSERT INTO tabela_emolumentos(versao, codigo, servico, atribuicao, descricao, item, tabela, emolumento, fdj, frmp, fcrcpn, funaf,"
            " selo, tipo_selo, base_min, base_max, unidade, variante, vigencia_inicio, fonte, homologada)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,0,'',?,?,?,?,?,?,?)"
            " ON CONFLICT(versao, codigo) DO UPDATE SET emolumento = excluded.emolumento, fdj = excluded.fdj, frmp = excluded.frmp,"
            " fcrcpn = excluded.fcrcpn, funaf = excluded.funaf, descricao = excluded.descricao",
            (versao, cod, it["codigo"], it.get("atribuicao", ""), it["descricao"], it.get("item", ""), it.get("tabela", ""), it["emolumento"],
             it["fdj"], it["frmp"], it["fcrcpn"], it.get("funaf", 0), it.get("base_min"), it.get("base_max"), it.get("unidade", ""), variante,
             vigencia, fonte, int(homologada)))
        n += 1
    return n


def semear_oficial(con) -> None:
    """Instala a tabela TJRN 2026 e encerra a tabela de exemplo da versão 1, se existir."""
    itens = tabela_tjrn.carregar_2026()
    if (um(con, "SELECT COUNT(*) n FROM tabela_emolumentos WHERE versao = ?", tabela_tjrn.VERSAO_2026)["n"] or 0) != len(itens):  # inclui códigos acrescentados depois
        importar(con, itens, tabela_tjrn.VERSAO_2026, tabela_tjrn.VIGENCIA_2026, tabela_tjrn.FONTE_2026)
    con.execute("UPDATE tabela_emolumentos SET vigencia_fim = '2026-03-18' WHERE versao = 'EXEMPLO-2026' AND vigencia_fim IS NULL")


# ------------------------------------------------------------------ consulta

def localizar(con, servico: str, base: int | None = None, variante: str = "", referencia: date | None = None):
    """Encontra o item vigente. `servico` é um código ("2200569") ou um intervalo ("2200101-2200241")."""
    ref = (referencia or date.today()).isoformat()
    a, _, b = servico.partition("-")
    b = b or a
    linhas = todos(con, "SELECT * FROM tabela_emolumentos WHERE servico BETWEEN ? AND ? AND vigencia_inicio <= ?"
                        " AND (vigencia_fim IS NULL OR vigencia_fim >= ?) ORDER BY homologada DESC, vigencia_inicio DESC, servico, base_min",
                   a, b, ref, ref)
    if not linhas:
        return None
    versao = linhas[0]["versao"]
    linhas = [r for r in linhas if r["versao"] == versao]
    # Itens sem variante valem para todos; com variante, a pedida (residencial é o padrão).
    preferida = variante or "residencial"
    com_var = [r for r in linhas if r["variante"] in ("", preferida)] or linhas
    if variante:  # a variante pedida vence o item sem variante da mesma faixa (ex.: construção comercial x residencial, 2600962)
        pedidas = {(r["servico"], r["base_min"]) for r in com_var if r["variante"] == variante}
        com_var = [r for r in com_var if r["variante"] == variante or (r["servico"], r["base_min"]) not in pedidas]
    for r in com_var:
        if r["base_min"] is None:
            if a == b or len(com_var) == 1:
                return r
            continue
        bb = base or 0
        if bb >= r["base_min"] and (r["base_max"] is None or bb <= r["base_max"]):
            return r
    sem_faixa = [r for r in com_var if r["base_min"] is None]
    return sem_faixa[0] if sem_faixa else None


def item(con, servico: str):
    return localizar(con, servico)


# ------------------------------------------------------------------ cálculo

def _corrigir(redutor: int | None, v: dict, conteudo: int | None, extra: dict) -> dict | None:
    """Anexo XIII do manual SIEX 2.7. Valores em centavos."""
    if not redutor:
        return None
    e, t, f, m, p = (Decimal(v[k]) for k in ("emolumento", "fdj", "fcrcpn", "frmp", "funaf"))
    zero = Decimal(0)
    c = Decimal(conteudo or 0)
    vcr = Decimal(extra.get("valorcreditorural") or 0)
    bcr = Decimal(extra.get("benscreditorural") or 0) or Decimal(1)
    sup = Decimal(extra.get("suplementarcreditorural") or 0)
    if redutor == 1:
        r = (e * Decimal("0.5"), t * Decimal("0.5"), f * Decimal("0.5"), m * Decimal("0.5"), p * Decimal("0.5"))
    elif redutor == 2:
        r = (e * Decimal("0.25"), t * Decimal("0.25"), f * Decimal("0.25"), m * Decimal("0.25"), p * Decimal("0.25"))
    elif redutor == 3:
        r = (e * Decimal("0.5"), t, f, m, p)
    elif redutor == 4:
        r = (e, zero, zero, zero, zero)
    elif redutor in (6, 8):
        fator = Decimal("0.003") if redutor == 6 else Decimal("0.001")
        b = c if (vcr / bcr) > c else (vcr / bcr)
        r = (Decimal("0.95") * fator * b, Decimal("0.05") * fator * b, zero, zero, zero)
    elif redutor == 7:
        r = (Decimal("0.95") * Decimal("0.003") * sup, Decimal("0.05") * Decimal("0.003") * sup, zero, zero, zero)
    elif redutor == 9:
        r = (Decimal(11155), zero, zero, zero, zero)
    elif redutor == 10:
        r = (Decimal("0.95") * Decimal("0.003") * vcr, Decimal("0.05") * Decimal("0.003") * vcr, zero, zero, zero)
    elif redutor == 13:
        r = (e / 3, t / 3, f / 3, m / 3, p / 3)
    else:  # 5, 11, 12, 14, 15, 16
        r = (zero,) * 5
    return dict(zip(("emolumento", "fdj", "fcrcpn", "frmp", "funaf"), (_q(x) for x in r)))


def lancamento(con, iss_percentual: float, servico: str, base: int | None = None, quantidade: int = 1, variante: str = "",
               gratuito: bool = False, redutor: int | None = None, cortesia_pct: float = 0, extra: dict | None = None,
               status: int | None = None, rotulo: str = "") -> dict:
    linha = localizar(con, servico, base, variante)
    if not linha:
        raise ValueError(f"Não há item vigente na tabela de custas para o serviço {servico}"
                         + (f" com o valor/medida informado ({base / 100:.2f})" if base is not None else ""))
    if redutor and not no_intervalo(linha["servico"], REDUTORES.get(redutor, ("", []))[1]):
        raise ValueError(f"O redutor tributário {redutor} não se aplica ao serviço {linha['servico']} (Tabela 13 do manual SIEX)")
    q = max(1, int(quantidade or 1))
    tab = {k: linha[k] * q for k in PARCELAS}
    corr = _corrigir(redutor, tab, base, extra or {})
    efetivo = dict(corr) if corr else dict(tab)
    cortesia = 0
    if cortesia_pct and not gratuito:
        cortesia = _q(Decimal(efetivo["emolumento"]) * Decimal(str(cortesia_pct)) / 100)
        efetivo["emolumento"] -= cortesia
    if gratuito:
        efetivo = {k: 0 for k in PARCELAS}
    iss_tab = _q(Decimal(tab["emolumento"]) * Decimal(str(iss_percentual)) / 100)
    iss = 0 if gratuito else _q(Decimal(efetivo["emolumento"]) * Decimal(str(iss_percentual)) / 100)
    efetivo["iss"] = iss
    return {
        "tabela_id": linha["id"], "versao": linha["versao"], "servico": linha["servico"], "descricao": linha["descricao"],
        "item": linha["item"] or "", "rotulo": rotulo, "unidade": linha["unidade"], "conteudo": base, "quantidade": q, "variante": linha["variante"],
        "tabelado": {**tab, "iss": iss_tab}, "valores": efetivo, "total": sum(efetivo.values()),
        "redutor": redutor, "corrigido": bool(corr) or gratuito or bool(cortesia), "cortesia": cortesia, "gratuito": gratuito,
        "status": status, "fonte": linha["fonte"], "homologada": bool(linha["homologada"]),
    }


def calcular(con, iss_percentual: float, servicos: list[dict], gratuito: bool = False, redutor: int | None = None,
             cortesia_pct: float = 0, extra: dict | None = None, adicionais: list[dict] | None = None,
             postergado: bool = False) -> dict:
    """Memória de cálculo de um ato: um lançamento por serviço e o total."""
    lancs = []
    for s in servicos:
        if s.get("origem_selo"):  # lançamento já calculado que pertence ao selo de outro ato (ex.: postergação no protesto)
            lancs.append(s)
            continue
        linha = localizar(con, s["servico"], s.get("base"), s.get("variante", ""))
        red = redutor if redutor and linha and no_intervalo(linha["servico"], REDUTORES.get(redutor, ("", []))[1]) else None
        l = lancamento(con, iss_percentual, s["servico"], s.get("base"), s.get("quantidade", 1), s.get("variante", ""),
                       gratuito, red, cortesia_pct, extra, s.get("status"), s.get("rotulo", ""))
        l["extra"] = s.get("extra") or {}
        l["ref_primeiro"] = bool(s.get("ref_primeiro"))
        lancs.append(l)
    comp = {k: 0 for k in (*PARCELAS, "iss")}
    for l in lancs:
        for k in comp:
            comp[k] += l["valores"].get(k, 0)
    ad = [{"descricao": a["descricao"][:120], "valor": int(a["valor"])} for a in (adicionais or []) if int(a.get("valor") or 0) > 0]
    total = sum(comp.values()) + sum(a["valor"] for a in ad)
    primeira = lancs[0] if lancs else {}
    return {
        "versao": primeira.get("versao", ""), "homologada": all(l.get("homologada", True) for l in lancs), "fonte": primeira.get("fonte", ""),
        "descricao": "; ".join(f"{l['servico']}" for l in lancs), "lancamentos": lancs, "adicionais": ad, "componentes": comp,
        "iss_percentual": iss_percentual, "gratuito": gratuito, "redutor": redutor, "cortesia_pct": cortesia_pct,
        "postergado": postergado, "total": 0 if postergado else total, "total_devido": total,
        "quantidade_selos": sum(1 for l in lancs if not l.get("origem_selo")),
    }


def memoria_json(m: dict) -> str:
    return json.dumps(m, ensure_ascii=False, sort_keys=True)
