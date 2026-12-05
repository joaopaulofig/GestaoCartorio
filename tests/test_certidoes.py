"""Módulo de certidões: prazos legais por espécie, conferência obrigatória e modelos de emissão (cap. 17)."""
from datetime import date

from cartorio import certidoes, qualificacao
from tests.test_fluxo_web import _abrir, _preencher_tudo, _qualificar


def test_prazos_por_especie():
    seg = date(2026, 12, 7)  # segunda-feira
    fim, regra, base = certidoes.prazo("RI-CERT", {"tipo_certidao": "Inteiro teor / ônus reais da matrícula", "canal": "Eletrônico (SAEC/ONR)", "matricula": "123"}, seg, set())
    assert fim == seg and "4 horas" in regra and "§10, I" in base
    fim, regra, _ = certidoes.prazo("RI-CERT", {"tipo_certidao": "Situação jurídica atualizada do imóvel"}, seg, set())
    assert fim == date(2026, 12, 8)
    fim, _, base = certidoes.prazo("RI-CERT", {"tipo_certidao": "Inteiro teor / ônus reais da matrícula", "canal": "Balcão", "matricula": "1"}, seg, set())
    assert fim == date(2026, 12, 14)
    fim, _, base = certidoes.prazo("PROT-CERT", {"resultado": "Positiva"}, seg, set())
    assert fim == date(2026, 12, 14) and "9.492" in base


def test_todo_tipo_de_certidao_tem_especies_e_conferencia():
    for t in certidoes.TIPOS_CERTIDAO:
        assert certidoes.ESPECIES[t] and qualificacao.exige_qualificacao(t)
        assert any(i.id == "C-03" for i in qualificacao.CHECKLISTS[t])


def test_certidao_ri_conferencia_prazo_e_modelo(cliente):
    cliente.entrar("oficial")
    aid = _abrir(cliente, "ri", "RI-CERT")
    _preencher_tudo(cliente, aid, "RI-CERT", {0: {"tipo_certidao": "Situação jurídica atualizada do imóvel", "matricula": "4521",
                                                   "proprietarios": "FULANO DE TAL", "canal": "Balcão"}})
    r = cliente.post(f"/atos/{aid}/enviar")
    assert "Exame de qualificação não concluído" in r.text
    r = cliente.get("/certidoes")
    assert "Situação jurídica atualizada do imóvel" in r.text and "em conferência" in r.text and "1 dia" in r.text
    _qualificar(cliente, aid)
    r = cliente.get(f"/atos/{aid}/revisao")
    assert "SITUAÇÃO JURÍDICA ATUALIZADA" in r.text and "FULANO DE TAL" in r.text
    assert "conferida" in cliente.get("/certidoes").text
