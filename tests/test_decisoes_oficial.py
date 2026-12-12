"""Decisões do oficial de 12/12/2026 (docs/decisoes-oficial-2026-12-12.md)."""
from datetime import date

import pytest

from cartorio import config as cfg, nfse, ri_motor, seguranca, vinculos
from cartorio.db import conectar, um
from tests.test_fluxo_web import criar_origem


@pytest.fixture()
def con(ambiente):
    c = conectar(cfg.config.banco)
    yield c
    c.close()


def test_mais_de_um_registro_por_prenotacao(ambiente, con):
    criar_origem("RI-PREN", "1")
    criar_origem("RI-REG-CV", "7", {"prenotacao": "1", "matricula": "1"})
    erros = vinculos.erros(con, "RI-REG-CV", {"prenotacao": "1", "matricula": "1", "titulo": "Escritura"})
    assert not any("já gerou o registro" in m for _c, m in erros)


def test_mfa_obrigatorio_para_todos_os_perfis():
    assert seguranca.PERFIS_MFA_OBRIGATORIO == set(seguranca.PERFIS)


def test_permissoes_individuais_somam_e_retiram():
    base = {"perfil": "atendente", "permissoes_mais": "ato.selar", "permissoes_menos": "ato.editar"}
    assert seguranca.pode(base, "ato.selar") and not seguranca.pode(base, "ato.editar") and seguranca.pode(base, "protocolo.criar")
    assert not seguranca.pode({"perfil": "atendente"}, "ato.selar")


def test_iss_integra_o_valor_do_servico():
    serv = {"nfse_destacar_ibscbs": 0, "nfse_ibs_pct": 0.1, "nfse_cbs_pct": 0.9}
    v = nfse.calcular_valores(serv, {"componentes": {"emolumento": 10000, "iss": 500, "fdj": 100}})
    assert v["servico"] == 10500 and v["iss"] == 500 and v["repasses"] == 100 and v["ibs"] == 0


def test_padroes_novos_da_serventia(ambiente, con):
    s = um(con, "SELECT * FROM serventia WHERE id = 1")
    assert s["repasse_dias_uteis"] == 5 and s["nfse_destacar_ibscbs"] == 0 and s["expediente_fim"] == "17:00"


def test_encerramento_do_dia_so_oficial_e_depois_do_expediente(ambiente, con, monkeypatch):
    con.execute("UPDATE serventia SET modo_demonstracao = 0")
    esc = um(con, "SELECT * FROM usuarios WHERE login = 'oficial'")
    outro = dict(esc) | {"perfil": "escrevente"}
    with pytest.raises(ri_motor.ErroRI, match="oficial ou pelo substituto"):
        ri_motor.encerrar_dia(con, outro, date.today().isoformat())
    monkeypatch.setattr(ri_motor, "hora_atual", lambda: "16:59")
    with pytest.raises(ri_motor.ErroRI, match="fim do expediente"):
        ri_motor.encerrar_dia(con, esc, date.today().isoformat())
    monkeypatch.setattr(ri_motor, "hora_atual", lambda: "17:01")
    assert ri_motor.encerrar_dia(con, esc, date.today().isoformat())


def test_credenciais_da_central_cadastradas_na_tela(app, ambiente):
    from tests.conftest import Cliente
    c = Cliente(app)
    c.entrar("admin")
    c.get("/admin/centrais")
    r = c.post("/admin/centrais/CONECTA%2BRN/credenciais", {"cred_USUARIO": "usuario.rn", "cred_SENHA": "segredo", "cred_URL": "https://exemplo.test",
                                                          "cred__OBS": "IP fixo liberado"})
    assert "Credenciais de CONECTA+RN salvas" in r.text and "segredo" not in r.text
    from cartorio.integracoes.adaptadores import adaptador
    a = adaptador("CONECTA+RN")
    assert a.credenciais("producao") == {"USUARIO": "usuario.rn", "SENHA": "segredo"} and a.url_base("producao") == "https://exemplo.test"
    con = conectar(cfg.config.banco)
    assert "segredo" not in str(um(con, "SELECT valor FROM credenciais_centrais WHERE campo = 'SENHA'")["valor"])
    assert "IP fixo liberado" in c.get("/admin/centrais").text


def test_pesquisas_nos_indicadores_so_alertam():
    from cartorio import obrigacoes
    assert all(o.padrao == "alerta" for o in obrigacoes.OBRIGACOES if o.especie.startswith("indicador"))
    assert obrigacoes.POR_ID["OB-NT-02"].padrao == "bloqueia"  # RCTO/CENSEC em inventário e testamento continua bloqueando


def test_matricula_rc_estrutura():
    from cartorio import matricula_rc as m
    b = m.base30("12.345-6", "01", 2026, "1", 12, 34, 567)
    assert len(b) == 30 and b[8:10] == "55" and b[14] == "1"
    assert m.estrutura_valida(b + "00") == [] and m.estrutura_valida(b)
