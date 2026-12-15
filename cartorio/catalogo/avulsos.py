"""Serviços avulsos da Tabela de Custas do TJRN 2026 (Notas, Protesto, RCPN, RTD e RCPJ).

Cada grupo da tabela (uma descrição com sua faixa de códigos) vira uma opção; o escrevente escolhe o serviço, informa a base (valor, área, folhas)
quando a tabela cobra por faixa e a quantidade. Os valores vêm da tabela instalada; o ISS é calculado pelo motor sobre os emolumentos.
É o caminho para os itens da tabela que ainda não têm tela própria com passo a passo (escrituras específicas, certidões, averbações etc.).
"""
from __future__ import annotations

import re
from functools import lru_cache

from .. import tabela_tjrn
from .base import Campo, Etapa, Requisito, S, TipoAto, centavos, inteiro, medida

CN_RN = "CN Extrajudicial TJRN (Prov. CGJ 156/2016)"
NOMES = {"notas": ("NOT-TAB", "Tabelionato de Notas"), "protesto": ("PROT-TAB", "Tabelionato de Protesto"), "rcpn": ("RCPN-TAB", "Registro Civil das Pessoas Naturais"),
         "rtd": ("RTD-TAB", "Registro de Títulos e Documentos"), "rcpj": ("RCPJ-TAB", "Registro Civil de Pessoas Jurídicas")}


@lru_cache(maxsize=1)
def grupos() -> dict[str, dict[str, dict]]:
    """{atribuição: {rótulo: {"faixa", "unidade", "com_base", "variantes"}}} a partir da tabela instalada."""
    brutos: dict[tuple, dict] = {}
    for x in tabela_tjrn.carregar_2026():
        a = x["atribuicao"]
        if a not in NOMES:
            continue
        titulo = re.sub(r"\s+", " ", x["descricao"].split(" — ")[0]).strip(" :.")
        chave = (a, titulo, x["codigo"] if x["base_min"] is None else "")
        g = brutos.setdefault(chave, {"a": a, "titulo": titulo, "min": x["codigo"], "max": x["codigo"], "com_base": x["base_min"] is not None,
                                                                       "unidade": "un" if x["unidade"] == "R$" and "R$" not in x["item"] else x["unidade"]})  # "até 2 outorgantes", "até 10 títulos"
        g["min"], g["max"] = min(g["min"], x["codigo"]), max(g["max"], x["codigo"])
    out: dict[str, dict[str, dict]] = {a: {} for a in NOMES}
    for g in brutos.values():
        faixa = g["min"] if g["min"] == g["max"] else f"{g['min']}-{g['max']}"
        out[g["a"]][f"{faixa} – {g['titulo'][:110]}"] = {"faixa": faixa, "unidade": g["unidade"] if g["com_base"] else "", "com_base": g["com_base"]}
    return out


def _servicos(atribuicao: str):
    def f(d: dict) -> list[dict]:
        g = grupos()[atribuicao].get(d.get("servico_tabela", ""))
        if not g:
            return []
        base = None
        if g["com_base"]:
            base = centavos(d, "base_tabela") if g["unidade"] in ("R$", "") else medida(d, "base_tabela")
        return [S(g["faixa"], base, quantidade=inteiro(d, "quantidade_tabela", 1), status=9, rotulo=d["servico_tabela"].split(" – ", 1)[-1][:90])]
    return f


def _regra(atribuicao: str):
    def r(d: dict) -> list[str]:
        g = grupos()[atribuicao].get(d.get("servico_tabela", ""))
        if g and g["com_base"] and not (d.get("base_tabela") or "").strip():
            un = {"R$": "o valor (R$)", "m2": "a área (m²)", "ha": "a área (hectares)", "folhas": "o número de folhas", "anos": "o número de anos", "un": "a quantidade da faixa (outorgantes, títulos)"}.get(g["unidade"], "a base")
            return [f"Este item da tabela é cobrado por faixa: informe {un}"]
        return []
    return r


def _tipo(atribuicao: str) -> TipoAto:
    codigo, nome_atr = NOMES[atribuicao]
    return TipoAto(
        codigo=codigo, atribuicao=atribuicao, nome=f"Outros serviços da tabela de custas ({nome_atr})",
        descricao="Qualquer item da Tabela de Custas do TJRN 2026 desta especialidade, escolhido pela descrição e cobrado pela faixa informada.",
        fundamento=f"{CN_RN}; Lei Estadual 11.038/2021, Anexo II (Tabela de Custas TJRN 2026, versão 1.0)",
        emolumento="", servicos=_servicos(atribuicao), regra_final=_regra(atribuicao), partes=("requerente_doc",), gratuidades=[5],
        objeto="{servico_tabela}; requerente: {requerente}",
        etapas=[Etapa("Serviço", "O sistema cobra o item escolhido na faixa da base informada.", [
            Campo("servico_tabela", "Serviço da tabela", "opcoes", opcoes=list(grupos()[atribuicao]), largura="inteira"),
            Campo("base_tabela", "Base da faixa (valor em R$, área ou folhas, conforme o item)", obrigatorio=False,
                  ajuda="Obrigatório nos itens cobrados por faixa; deixe em branco nos itens de valor fixo"),
            Campo("quantidade_tabela", "Quantidade", "numero"),
            Campo("requerente", "Requerente", largura="inteira"),
            Campo("requerente_doc", "CPF/CNPJ do requerente", "doc", pessoal=True),
            Campo("descricao_servico", "Descrição do que foi solicitado ou lavrado", "area", largura="inteira"),
        ], [Requisito("conferido", "Serviço, base e quantidade conferidos com o pedido e a tabela de custas", "Lei Estadual 11.038/2021, Anexo II")])],
        titulo_documento="Comprovante do serviço",
        documento="{servico_tabela}. Requerente: {requerente}. {descricao_servico}",
    )


TIPOS = [_tipo(a) for a in NOMES]
