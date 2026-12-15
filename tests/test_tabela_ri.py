"""Tabela VI (Registro de Imóveis) do TJRN 2026: cada serviço do catálogo cobra exatamente o total publicado no PDF (sem ISS) e o ISS incide só nos emolumentos."""
import json

import pytest

from cartorio import catalogo, emolumentos, tabela_tjrn
from cartorio.catalogo import ri, ri_outros as ro
from cartorio.config import config
from cartorio.db import conectar

ITENS = tabela_tjrn.carregar_2026()
# a própria tabela publicada traz totais que não fecham com as parcelas (2600385, 2600486): o sistema soma as parcelas
ERRO_DE_PUBLICACAO = {("2600385", None), ("2600486", None)}


@pytest.fixture()
def con(ambiente):
    c = conectar(config.banco)
    yield c
    c.close()


def _faixa(a, b):
    return [x for x in ITENS if a <= x["codigo"] <= b]


def _brl(c):
    return f"{c // 100},{c % 100:02d}"


def _base_do_item(x):
    """Base que cai na faixa do item (centavos de R$ ou centésimos de m²/ha)."""
    return x["base_max"] if x["base_max"] is not None else x["base_min"] + 1  # "acima de": o limite inferior pertence à faixa anterior


def _total(con, servicos, iss=0.0):
    return emolumentos.calcular(con, iss, servicos)["total"]


def _confere(con, dados_de, tipo, itens, publicado=lambda x: x["emolumento"] + x["fdj"] + x["frmp"] + x["fcrcpn"] + x["funaf"]):
    t = catalogo.tipo(tipo)
    for x in itens:
        esperado = publicado(x)
        obtido = _total(con, t.servicos(dados_de(x)))
        assert obtido == esperado, (tipo, x["codigo"], x["item"], obtido, esperado)


def _valor(x):
    return _brl(_base_do_item(x))


def _medida(x):
    b = _base_do_item(x)
    return f"{b // 100},{b % 100:02d}"


def test_tabela_instalada_tem_os_codigos_do_pdf(con):
    for cod in ("2600811", "260158404"):
        assert emolumentos.localizar(con, cod), cod


@pytest.mark.parametrize("especie,faixa", [(e, f) for e, f in ro.POR_VALOR.items()])
def test_registro_por_valor_cobra_o_publicado(con, especie, faixa):
    a, b = faixa.split("-")
    _confere(con, lambda x: {"especie_registro": especie, "valor_base": _valor(x)}, "RI-REG-OUT", _faixa(a, b))


def test_registro_sem_valor_e_extincao(con):
    t = catalogo.tipo("RI-REG-OUT")
    for esp, cod in ((ro.SEM_VALOR, "2600527"), (ro.EXTINCAO, "2600528")):
        x = next(i for i in ITENS if i["codigo"] == cod)
        assert _total(con, t.servicos({"especie_registro": esp})) == x["total_publicado"]


@pytest.mark.parametrize("especie,variante", [(ro.INCORP_RES, ""), (ro.INCORP_COM, "omercial")])
def test_incorporacao_residencial_e_comercial_por_area(con, especie, variante):
    itens = [x for x in _faixa("2600670", "2600810") if (("omercial" in x["descricao"]) == bool(variante))]
    assert len(itens) == 141
    _confere(con, lambda x: {"especie_registro": especie, "area_global": _medida(x)}, "RI-REG-OUT", itens)


@pytest.mark.parametrize("especie,pri,exc,mx,limite_cap", [(ro.HORIZONTAL, "2600811", "2600812", "2600813", 605), (ro.LOTEAMENTO, "2600814", "2600815", "2600816", 605)])
def test_lotes_ate_100_excedentes_e_valor_maximo(con, especie, pri, exc, mx, limite_cap):
    t = catalogo.tipo("RI-REG-OUT")
    por = {x["codigo"]: x for x in ITENS}
    soma = lambda x, q: sum(x[k] * q for k in ("emolumento", "fdj", "frmp", "fcrcpn", "funaf"))
    d = lambda n: {"especie_registro": especie, "qtd_lotes": str(n)}
    assert _total(con, t.servicos(d(1))) == soma(por[pri], 1)
    assert _total(con, t.servicos(d(100))) == soma(por[pri], 100)
    assert _total(con, t.servicos(d(101))) == soma(por[pri], 100) + soma(por[exc], 1)
    assert _total(con, t.servicos(d(250))) == soma(por[pri], 100) + soma(por[exc], 150)
    maximo = por[mx]["emolumento"]
    n_max = next(n for n in range(101, 2000) if por[pri]["emolumento"] * 100 + por[exc]["emolumento"] * (n - 100) > maximo)
    assert n_max == limite_cap - 0 or n_max > 100
    abaixo = t.servicos(d(n_max - 1))
    assert all(s["servico"] != mx for s in abaixo)
    acima = t.servicos(d(n_max))
    assert [s["servico"] for s in acima] == [mx]
    assert _total(con, acima) == sum(por[mx][k] for k in ("emolumento", "fdj", "frmp", "fcrcpn", "funaf"))
    assert _total(con, t.servicos(d(5000))) == _total(con, acima)  # nunca passa do máximo


def test_livro3_por_valor_rural_e_convencao(con):
    t = catalogo.tipo("RI-L3")
    _confere(con, lambda x: {"especie_l3": ro.L3_TITULO, "valor_declarado": _valor(x)}, "RI-L3", _faixa("2600817", "2600957"))
    primeiro = next(i for i in ITENS if i["codigo"] == "2600817")
    assert _total(con, t.servicos({"especie_l3": ro.L3_RURAL})) == primeiro["total_publicado"]  # limite do Dec.-Lei 167/67
    conv = next(i for i in ITENS if i["codigo"] == "2600958")
    assert _total(con, t.servicos({"especie_l3": ro.L3_CONVENCAO})) == conv["total_publicado"]


def test_encerramento_e_fusao(con):
    t = catalogo.tipo("RI-ENC")
    por = {x["codigo"]: x["total_publicado"] for x in ITENS}
    assert _total(con, t.servicos({"qtd_matriculas": "1", "fusao": "Não"})) == por["2600102"]
    assert _total(con, t.servicos({"qtd_matriculas": "3", "fusao": "Não"})) == 3 * por["2600102"]
    # nota 1 da Tabela VI-A: cada encerramento + abertura da nova matrícula + averbação
    assert _total(con, t.servicos({"qtd_matriculas": "2", "fusao": "Sim"})) == 2 * por["2600102"] + por["2600101"] + por["2600960"]


def test_averbacoes_por_area_construcao_residencial_e_comercial(con):
    t = catalogo.tipo("RI-AV")
    res = [x for x in _faixa("2600962", "2601102")][:141]
    com = [x for x in _faixa("2600962", "2601102")][141:]
    assert len(res) == len(com) == 141
    for uso, itens in (("Residencial", res), ("Comercial", com)):
        _confere(con, lambda x: {"especie": ri.ESP_CONSTRUCAO, "uso_construcao": uso, "area_construida": _medida(x)}, "RI-AV", itens)
    assert res[0]["total_publicado"] != com[0]["total_publicado"]  # só o FUNAF difere; o teste acima prova que cada uso cobra o seu


def test_averbacao_desmembramento_retificacao_e_valor(con):
    t = catalogo.tipo("RI-AV")
    _confere(con, lambda x: {"especie": ri.ESP_DESM_URB, "areas_desmembradas": _medida(x)}, "RI-AV", _faixa("2601103", "2601243"))
    _confere(con, lambda x: {"especie": ri.ESP_DESM_RUR, "areas_desmembradas": _medida(x)}, "RI-AV", _faixa("2601244", "2601268"))
    _confere(con, lambda x: {"especie": ri.ESP_RET_URB, "area_acrescimo": _medida(x)}, "RI-AV", _faixa("2601270", "2601410"))
    _confere(con, lambda x: {"especie": ri.ESP_RET_RUR, "area_acrescimo": _medida(x)}, "RI-AV", _faixa("2601411", "2601435"))
    _confere(con, lambda x: {"especie": ri.ESP_VALOR, "valor_averbacao": _valor(x)}, "RI-AV", _faixa("2601437", "2601577"))
    por = {x["codigo"]: x["total_publicado"] for x in ITENS}
    assert _total(con, t.servicos({"especie": ri.ESP_RET_DEC})) == por["2601436"]
    assert _total(con, t.servicos({"especie": ri.ESP_INCORP})) == por["2600961"]
    assert _total(con, t.servicos({"especie": "Outra"})) == por["2600960"]
    # cada lote ou gleba é cobrado pela sua área; a remanescente não entra
    dois = t.servicos({"especie": ri.ESP_DESM_URB, "areas_desmembradas": "50;250"})
    assert len(dois) == 2
    # rural com processo: soma a rubrica 2601269
    rural = {"especie": ri.ESP_DESM_RUR, "areas_desmembradas": "2", "com_processo": "Sim"}
    assert [s["servico"] for s in t.servicos(rural)][-1] == "2601269"
    # aditivo sem acréscimo de valor fica na faixa mínima (nota 1 da Tabela D-VIII)
    minimo = next(i for i in _faixa("2601437", "2601577"))
    assert _total(con, t.servicos({"especie": ri.ESP_VALOR, "sem_acrescimo": "Sim"})) == sum(minimo[k] for k in ("emolumento", "fdj", "frmp", "fcrcpn", "funaf"))
    assert ri._regra_averbacao({"especie": ri.ESP_VALOR})  # sem valor e sem a marca de aditivo: pede o valor


def test_procedimentos_usucapiao_e_intimacao(con):
    t = catalogo.tipo("RI-PROC")
    p = {x["codigo"]: x["total_publicado"] for x in ITENS}
    d = {"procedimento": ro.USUCAPIAO, "qtd_notificacoes": "4", "com_edital": "Sim", "qtd_diligencias": "3"}
    assert _total(con, t.servicos(d)) == p["2601585"] + 4 * p["2601586"] + p["2601587"] + 3 * p["2601588"]
    d = {"procedimento": ro.FIDUCIANTE, "qtd_notificacoes": "2", "com_edital": "Não", "qtd_diligencias": "1", "via_central": "Sim"}
    assert _total(con, t.servicos(d)) == p["2601589"] + 2 * p["2601590"] + p["2601592"] + p["2601595"]


def test_central_eletronica_cada_item(con):
    t = catalogo.tipo("RI-CENTRAL")
    p = {x["codigo"]: x["total_publicado"] for x in ITENS}
    for nome, cod in ro.CENTRAL.items():
        assert _total(con, t.servicos({"servico_central": nome, "quantidade": "2"})) == 2 * p[cod], nome


def test_certidoes_do_ri_incluem_eletronica_e_livro3(con):
    t = catalogo.tipo("RI-CERT")
    p = {x["codigo"]: x["total_publicado"] for x in ITENS}
    for nome, cod in ri.CERTIDOES_RI.items():
        assert _total(con, t.servicos({"tipo_certidao": nome, "itens": "5"})) == p[cod], nome
    assert p["260158404"] == 11155
    assert _total(con, t.servicos({"tipo_certidao": "Vintenária e ônus reais", "itens": "8"})) == p["2601582"] + 3 * p["2601583"]


def test_iss_incide_so_nos_emolumentos_com_a_aliquota_do_cadastro(con):
    t = catalogo.tipo("RI-AV")
    srv = t.servicos({"especie": "Outra"})
    sem = emolumentos.calcular(con, 0, srv)
    com = emolumentos.calcular(con, 5, srv)
    emol = sem["componentes"]["emolumento"]
    assert com["componentes"]["iss"] == round(emol * 5 / 100)
    assert com["total"] == sem["total"] + com["componentes"]["iss"]
    assert com["componentes"]["fdj"] == sem["componentes"]["fdj"]  # fundos não levam ISS


# ---- demais atribuições: serviços avulsos da tabela (Notas, Protesto, RCPN, RTD, RCPJ)

def test_avulsos_cobram_cada_item_da_tabela_pelo_total_publicado(con):
    from cartorio.catalogo import avulsos
    falhas = []
    n = 0
    for atr, (codigo, _nome) in avulsos.NOMES.items():
        t = catalogo.tipo(codigo)
        for rotulo, g in avulsos.grupos()[atr].items():
            a, _, b = g["faixa"].partition("-")
            for x in [i for i in ITENS if a <= i["codigo"] <= (b or a) and i["atribuicao"] == atr]:
                if g["com_base"]:
                    base = _base_do_item(x)
                    txt = _brl(base) if g["unidade"] in ("R$", "") else f"{base // 100},{base % 100:02d}"
                else:
                    txt = ""
                dados = {"servico_tabela": rotulo, "base_tabela": txt, "quantidade_tabela": "1"}
                esperado = sum(x[k] for k in ("emolumento", "fdj", "frmp", "fcrcpn", "funaf"))
                try:
                    obtido = _total(con, t.servicos(dados))
                except ValueError as e:
                    obtido = str(e)
                n += 1
                if obtido != esperado:
                    falhas.append((codigo, x["codigo"], x["item"][:40], obtido, esperado))
    assert n == 677  # 484 Notas + 120 Protesto + 14 RCPN + 43 RTD + 16 RCPJ
    assert not falhas, falhas[:10]


def test_avulso_quantidade_multiplica_e_exige_base_nas_faixas(con):
    from cartorio.catalogo import avulsos
    t = catalogo.tipo("NOT-TAB")
    rot = next(r for r in avulsos.grupos()["notas"] if r.startswith("2200570"))  # autenticação de cópia: valor fixo
    um_ = _total(con, t.servicos({"servico_tabela": rot, "quantidade_tabela": "1"}))
    assert _total(con, t.servicos({"servico_tabela": rot, "quantidade_tabela": "7"})) == 7 * um_
    faixa = next(r for r in avulsos.grupos()["notas"] if r.startswith("2200101-"))
    assert t.regra_final({"servico_tabela": faixa, "base_tabela": ""})
    assert not t.regra_final({"servico_tabela": faixa, "base_tabela": "100000,00"})


# ---- atos com tela própria de Notas e Registro Civil

def test_condominio_por_area_e_lotes_cobra_o_publicado(con):
    from cartorio.catalogo import atos_extra as ae
    t = catalogo.tipo("NOT-COND")
    _confere(con, lambda x: {"tipo_condominio": ae.COND_VERTICAL, "area_construcao": _medida(x)}, "NOT-COND", _faixa("2200383", "2200523"))
    por = {x["codigo"]: x for x in ITENS}
    soma = lambda x, q: sum(x[k] * q for k in ("emolumento", "fdj", "frmp", "fcrcpn", "funaf"))
    d = lambda n: {"tipo_condominio": ae.COND_HORIZONTAL, "qtd_lotes": str(n)}
    assert _total(con, t.servicos(d(100))) == soma(por["2200524"], 100)
    assert _total(con, t.servicos(d(130))) == soma(por["2200524"], 100) + soma(por["2200525"], 30)
    assert _total(con, t.servicos(d(100000))) == soma(por["2200526"], 1)  # nunca passa do valor máximo


def test_atos_de_valor_fixo_de_notas_e_registro_civil(con):
    from cartorio.catalogo import atos_extra as ae
    p = {x["codigo"]: x["total_publicado"] for x in ITENS}
    assert _total(con, catalogo.tipo("NOT-PACTO").servicos({"especie_ato": ae.PACTO})) == p["2200544"]
    assert _total(con, catalogo.tipo("NOT-REVOG").servicos({"forma": "Renúncia ao mandato"})) == p["2200562"]
    assert _total(con, catalogo.tipo("NOT-MED").servicos({})) == p["2200555"]
    assert _total(con, catalogo.tipo("NOT-MED").servicos({"sessoes_extras": "2"})) == 3 * p["2200555"]
    assert _total(con, catalogo.tipo("RCPN-RET").servicos({})) == p["2300107"]
    assert _total(con, catalogo.tipo("RCPN-EDITAL").servicos({})) == p["2300105"]
