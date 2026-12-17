"""Os serviços novos do RI percorrem o fluxo de 7 etapas e cobram o que a Tabela VI manda (valores do PDF do TJRN 2026, com ISS da serventia)."""
import json
import re

import pytest

from cartorio import catalogo, tabela_tjrn
from cartorio.catalogo import ri_outros as ro

from .test_fluxo_sete_etapas import _abrir, _avancar_ate_5, _banco, _msg, _obrigatorio, _proc
from .test_fluxo_web import _preencher_tudo, criar_origem

POR = {x["codigo"]: x for x in tabela_tjrn.carregar_2026()}


def _soma(cod, q=1):
    x = POR[cod]
    return sum(x[k] for k in ("emolumento", "fdj", "frmp", "fcrcpn", "funaf")) * q


def _percorrer(cliente, tipo, extra, atr="ri"):
    """Abre o serviço, preenche, qualifica, aprova a minuta e devolve (ato, procedimento, cobrança em centavos)."""
    _obrigatorio()
    cliente.entrar("oficial")
    con = _banco()
    oficial = con.execute("SELECT id FROM usuarios WHERE login = 'oficial'").fetchone()["id"]
    con.close()
    aid = _abrir(cliente, atr, tipo)
    pid = _proc(cliente, aid)
    con = _banco()
    con.execute("UPDATE protocolos SET descricao = 'Título apresentado para registro, com os documentos anexos'")
    con.commit()
    con.close()
    assert "Etapa 1 concluída" in _msg(cliente.post(f"/procedimentos/{pid}/fluxo/1/concluir"))
    _preencher_tudo(cliente, aid, tipo, extra)
    base = f"/procedimentos/{pid}/fluxo"
    _avancar_ate_5(cliente, aid, pid, base, oficial)
    cliente.post(f"/atos/{aid}/conferir", {"confirmo": "1"})
    con = _banco()
    cob = con.execute("SELECT valor FROM cobrancas WHERE ato_id = ?", (aid,)).fetchone()
    iss = con.execute("SELECT iss_percentual FROM serventia").fetchone()["iss_percentual"]
    con.close()
    return aid, pid, cob["valor"] if cob else None, iss


@pytest.mark.parametrize("especie,dados,esperado", [
    (ro.LOTEAMENTO, {"qtd_lotes": "250"}, lambda: _soma("2600814", 100) + _soma("2600815", 150)),
    (ro.CESSAO, {"valor_base": "150000,00"}, None),
    (ro.SEM_VALOR, {}, lambda: _soma("2600527")),
])
def test_registro_de_outros_titulos_percorre_o_fluxo_e_cobra_pela_tabela(cliente, especie, dados, esperado):
    criar_origem("RI-PREN", "1")
    base = {"especie_registro": especie, **dados}
    aid, pid, cobrado, iss = _percorrer(cliente, "RI-REG-OUT", {0: base, 1: base})
    assert cobrado, "a etapa 5 deve emitir a cobrança"
    con = _banco()
    mem = json.loads(con.execute("SELECT memoria FROM atos WHERE id = ?", (aid,)).fetchone()["memoria"] or "{}")
    con.close()
    comp = mem.get("componentes", {})
    itens = [(l["servico"], l["quantidade"]) for l in mem["lancamentos"] if l["servico"] != "2600103"]  # a prenotação embutida é outro lançamento
    if especie == ro.LOTEAMENTO:
        assert itens == [("2600814", 100), ("2600815", 150)]
    elif especie == ro.SEM_VALOR:
        assert itens == [("2600527", 1)]
    else:
        assert len(itens) == 1 and "2600245" <= itens[0][0] <= "2600385"
    assert comp.get("iss", 0) == round(comp.get("emolumento", 0) * iss / 100)
    assert cobrado == sum(comp.values())


def test_averbacao_de_desmembramento_urbano_cobra_cada_lote_pela_area(cliente):
    criar_origem("RI-PREN", "1")
    dados = {"especie": "Desmembramento de imóvel urbano", "areas_desmembradas": "50\n250", "texto_averbacao": "Desmembrada a área em dois lotes."}
    aid, pid, cobrado, iss = _percorrer(cliente, "RI-AV", {0: dados})
    assert cobrado
    con = _banco()
    mem = json.loads(con.execute("SELECT memoria FROM atos WHERE id = ?", (aid,)).fetchone()["memoria"])
    con.close()
    lotes = [l for l in mem["lancamentos"] if "2601103" <= l["servico"] <= "2601243"]
    assert [l["conteudo"] for l in lotes] == [5000, 25000]  # 50 m² e 250 m² em centésimos: cada lote pela sua área
    assert not any(l["servico"] == "2600960" for l in mem["lancamentos"])


def test_menu_do_ri_lista_todos_os_servicos_da_tabela(cliente):
    cliente.entrar("oficial")
    menu = cliente.get("/modulo/ri").text
    for nome in ("Registro de compra e venda", "Averbação na matrícula", "Abertura de matrícula", "Registro de outros títulos", "Registro no Livro 3",
                 "Encerramento de matrícula", "Procedimento extrajudicial", "Serviço da central eletrônica", "Certidão de matrícula"):
        assert nome in menu, nome


@pytest.mark.parametrize("atr,tipo,prefixo,base", [("notas", "NOT-TAB", "2200556", "2"), ("rtd", "RTD-TAB", "2500136", ""), ("rcpj", "RCPJ-TAB", "2400103", "")])
def test_servico_avulso_da_tabela_percorre_o_fluxo_e_cobra(cliente, atr, tipo, prefixo, base):
    from cartorio.catalogo import avulsos
    rotulo = next(r for r in avulsos.grupos()[atr] if r.startswith(prefixo))
    aid, pid, cobrado, iss = _percorrer(cliente, tipo, {0: {"servico_tabela": rotulo, "base_tabela": base, "quantidade_tabela": "2"}}, atr)
    assert cobrado
    con = _banco()
    mem = json.loads(con.execute("SELECT memoria FROM atos WHERE id = ?", (aid,)).fetchone()["memoria"])
    con.close()
    assert [(l["servico"], l["quantidade"]) for l in mem["lancamentos"]] == [(prefixo.split("-")[0], 2)]


@pytest.mark.parametrize("atr,tipo,extra", [
    ("notas", "NOT-PACTO", {}), ("notas", "NOT-REVOG", {}), ("notas", "NOT-MED", {1: {"sessoes_extras": "1"}}),
    ("notas", "NOT-COND", {1: {"tipo_condominio": "Condomínio residencial ou comercial (por área de construção real)", "area_construcao": "150"}}),
    ("rcpn", "RCPN-RET", {}), ("rcpn", "RCPN-EDITAL", {}),
])
def test_atos_novos_de_notas_e_registro_civil_percorrem_o_fluxo_ate_a_cobranca(cliente, atr, tipo, extra):
    aid, pid, cobrado, iss = _percorrer(cliente, tipo, extra, atr)
    assert cobrado and cobrado > 0
