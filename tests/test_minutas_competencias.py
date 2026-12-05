"""Minutas padronizadas com cláusulas selecionáveis nas demais competências."""
from cartorio import catalogo, certidoes
from cartorio.catalogo import minutas
from cartorio.catalogo.base import preencher_modelo, validar_campo


def _texto(codigo, d):
    t = catalogo.tipo(codigo)
    return preencher_modelo(certidoes.modelo(codigo, d, t.documento), certidoes.preparar_dados(d))


def test_todas_competencias_tem_minuta_com_clausulas():
    for cod in ["RI-REG-CV", "RI-AV", "RI-MAT", "RI-NOTA", "RCPN-NASC", "RCPN-OBITO", "RCPN-CAS", "RCPN-AV",
                "PROT-APONT", "PROT-LAV", "PROT-CANC", "RTD-REG", "RTD-NOTIF", "RCPJ-CONST", "RCPJ-AV"]:
        t = catalogo.tipo(cod)
        assert t.clausulas and "{clausulas_minuta}" in t.documento, cod
        nomes = {c.nome for e in t.etapas for c in e.campos}
        assert all(c.fixa or minutas.chave(c) in nomes for c in t.clausulas), cod


def test_clausula_opcional_so_entra_quando_marcada_e_exige_seus_dados():
    t = catalogo.tipo("RI-NOTA")
    d = {"prenotacao": "12", "prazo_cumprimento": "20"}
    assert "Marque ao menos uma exigência" in " ".join(t.etapas[-1].regra(d))
    d["cl_continuidade"] = "Sim"
    assert any("Titular que consta" in e for e in minutas.validar(t, d))
    d["nd_titular"] = "JOSÉ DA SILVA"
    assert minutas.validar(t, d) == [] and t.etapas[-1].regra(d) == []
    txt = _texto("RI-NOTA", d)
    assert "1. Examinado o título prenotado sob o nº 12" in txt and "2. O(a) transmitente não figura" in txt
    assert "ITBI" not in txt.split("2.")[1].split("3.")[0] and "suscitação de dúvida" in txt


def test_variante_por_especie_e_validacao_bloqueia_envio():
    t = catalogo.tipo("RI-AV")
    d = {"especie": "Cancelamento de ônus", "matricula": "100", "prenotacao": "5", "avo_ref": "R-3", "avo_onus": "hipoteca",
         "avo_motivo": "quitação da dívida"}
    erros = minutas.validar(t, d)
    assert erros == ["Cláusula “Averbação”: falta Documento hábil (termo de quitação, mandado, certidão de óbito…)"]
    d["avo_documento"] = "termo de quitação do Banco X"
    assert minutas.validar(t, d) == []
    assert "Fica cancelado o registro R-3, relativo a hipoteca, em virtude de quitação da dívida" in _texto("RI-AV", d)
    # campo condicional da cláusula: obrigatório só quando marcada
    campo = next(c for c in t.etapas[-1].campos if c.nome == "av_complemento")
    assert campo.quando == ("cl_complemento", "Sim") and validar_campo(campo, "")


def test_rcpj_exige_requisitos_do_art_120():
    t = catalogo.tipo("RCPJ-CONST")
    faltas = " ".join(minutas.validar(t, {"denominacao": "Associação X", "tipo_pj": "Fundação"}))
    for item in ("Fundo social", "Modo de administração", "destino do patrimônio", "fundadores", "Ato de aprovação do MP"):
        assert item in faltas


def test_protesto_cancelamento_por_ordem_judicial():
    d = {"fundamento_canc": "Ordem judicial", "livro_ref": "L 3, f. 10", "devedor_nome": "ACME", "devedor_doc": "x", "processo": "0800001-11.2026.8.20.0101",
         "pc_juizo": "1ª Vara de Assú", "requerente_canc": "o juízo"}
    assert minutas.validar(catalogo.tipo("PROT-CANC"), d) == []
    assert "em cumprimento à ordem judicial do processo nº 0800001-11.2026.8.20.0101" in _texto("PROT-CANC", d)
