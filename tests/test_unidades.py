from datetime import date

import pytest

from cartorio import auditoria, seguranca
from cartorio import validacao as v


def test_cpf_cnpj():
    assert v.cpf_valido("529.982.247-25") and not v.cpf_valido("111.111.111-11") and not v.cpf_valido("529.982.247-26")
    assert v.cnpj_valido("11.222.333/0001-81") and not v.cnpj_valido("11.222.333/0001-82")
    assert v.formatar_documento("52998224725") == "529.982.247-25"


def test_dinheiro():
    assert v.para_centavos("1.234,56") == 123456 and v.para_centavos("10") == 1000 and v.reais(123456) == "R$ 1.234,56"
    with pytest.raises(ValueError):
        v.para_centavos("abc")


def test_dias_uteis_feriado_rn():
    # 03/10 é feriado estadual no RN (Mártires de Cunhaú e Uruaçu)
    assert v.somar_dias_uteis(date(2025, 10, 2), 1) == date(2025, 10, 6)


def test_senha_e_totp():
    h = seguranca.hash_senha("Uma$enhaForte9")
    assert seguranca.conferir_senha("Uma$enhaForte9", h) and not seguranca.conferir_senha("outra", h)
    assert seguranca.problemas_senha("curta")
    assert not seguranca.problemas_senha("Uma$enhaForte9", "joao")
    s = seguranca.novo_segredo_totp()
    assert seguranca.conferir_totp(s, seguranca.codigo_totp(s)) and not seguranca.conferir_totp(s, "000000x")


def test_mascaramento():
    assert seguranca.mascarar_documento("529.982.247-25") == "***.982.247-**"
    assert "@" in seguranca.mascarar_texto("joao@exemplo.com") and "joao" not in seguranca.mascarar_texto("joao@exemplo.com")


def test_auditoria_detecta_adulteracao(ambiente):
    from cartorio.config import config
    from cartorio.db import conectar
    con = conectar(config.banco)
    auditoria.registrar(con, "teste", None, "x", 1, {"a": 1})
    assert auditoria.verificar_cadeia(con)[0]
    with pytest.raises(Exception):
        con.execute("UPDATE auditoria SET acao = 'x'")
    with pytest.raises(Exception):
        con.execute("DELETE FROM auditoria")
    # adulteração por fora (removendo o gatilho) é detectada pela cadeia de hash
    con.execute("DROP TRIGGER auditoria_sem_update")
    con.execute("UPDATE auditoria SET detalhes = 'adulterado' WHERE id = (SELECT MAX(id) FROM auditoria)")
    assert not auditoria.verificar_cadeia(con)[0]


def test_emolumentos_por_faixa(ambiente):
    from cartorio import emolumentos
    from cartorio.config import config
    from cartorio.db import conectar
    con = conectar(config.banco)
    m1 = emolumentos.calcular(con, 5.0, [{"servico": "2200101-2200241", "base": 1500000}])
    m2 = emolumentos.calcular(con, 5.0, [{"servico": "2200101-2200241", "base": 60000000}])
    assert m1["lancamentos"][0]["servico"] < m2["lancamentos"][0]["servico"]
    assert m1["componentes"]["emolumento"] < m2["componentes"]["emolumento"]
    assert m1["total"] == sum(m1["componentes"].values())
    aut = emolumentos.calcular(con, 5.0, [{"servico": "2200570", "quantidade": 3}])
    assert aut["lancamentos"][0]["quantidade"] == 3 and aut["componentes"]["emolumento"] == 3 * 421
    assert emolumentos.calcular(con, 5.0, [{"servico": "2200570"}], gratuito=True)["total"] == 0


def test_iss_vem_do_cadastro_e_incide_sobre_emolumentos(ambiente):
    """A tabela do TJRN não traz ISS: ele é a alíquota do município sobre os emolumentos."""
    from cartorio import emolumentos
    from cartorio.config import config
    from cartorio.db import conectar
    con = conectar(config.banco)
    item = emolumentos.localizar(con, "2300108")
    assert (item["emolumento"], item["fdj"], item["frmp"], item["fcrcpn"], item["funaf"]) == (6303, 2278, 664, 759, 115)
    for iss, esperado in ((0, 0), (2.0, 126), (5.0, 315)):
        l = emolumentos.lancamento(con, iss, "2300108")
        assert l["valores"]["iss"] == esperado  # 6303 × alíquota, arredondado (manual SIEX, item 2.4)
        assert l["total"] == 6303 + 2278 + 664 + 759 + 115 + esperado


def test_tabela_oficial_instalada(ambiente):
    from cartorio import emolumentos
    from cartorio.config import config
    from cartorio.db import conectar
    con = conectar(config.banco)
    assert conectar(config.banco).execute("SELECT COUNT(*) FROM tabela_emolumentos WHERE versao = 'TJRN-2026'").fetchone()[0] > 2400
    # faixas por valor, por área e variantes residencial/comercial
    assert emolumentos.localizar(con, "2100101-2100211", 4000)["servico"] == "2100101"
    assert emolumentos.localizar(con, "2100101-2100211", 2000000)["base_min"] == 1052001
    res = emolumentos.localizar(con, "2600670-2600816", 15000)
    com = emolumentos.localizar(con, "2600670-2600816", 15000, "comercial")
    assert res["servico"] == com["servico"] and res["funaf"] != com["funaf"]
    # redutor PMCMV (50%) só nos serviços da Tabela 13
    l = emolumentos.lancamento(con, 5.0, "2600104-2600244", 20000000, redutor=1)
    assert l["valores"]["emolumento"] == (l["tabelado"]["emolumento"] + 1) // 2
    import pytest
    with pytest.raises(ValueError):
        emolumentos.lancamento(con, 5.0, "2200569", redutor=1)


def test_selo_formato_e_simulacao_siex(ambiente):
    from cartorio import selos
    from cartorio.config import config
    from cartorio.db import conectar, um
    from cartorio.integracoes import siex
    con = conectar(config.banco)
    assert selos.formato_valido("RN201900954480000101KIL")
    assert not selos.formato_valido("SIMA00000001")
    p = selos.partes_do_codigo("RN202610954480000101KIL")
    assert p == {"ano": 2026, "isento": True, "cns": "095448", "sequencial": 101}
    serv = um(con, "SELECT * FROM serventia WHERE id = 1")
    import pytest
    with pytest.raises(ValueError):
        siex.gerar_lote(con, serv, 100, False)  # múltiplos de 500
    codigos, _, simulado = siex.gerar_lote(con, serv, 500, False)
    assert simulado and len(codigos) == 500 and all(selos.formato_valido(c) for c in codigos)
    with pytest.raises(ValueError):
        selos.cadastrar_codigos(con, ["RN202600954480000101KIL"], None, cns="99.999-9")  # CNS de outra serventia
    # senha do SIEX guardada cifrada e envelope SOAP com a senha em base64 (item 3.1.2 do manual)
    cif = siex.cifrar_senha("segredo123")
    assert "segredo" not in cif and siex.decifrar_senha(cif) == "segredo123"
    env = siex.envelope("p256895", "123456", "<res:gerarLote/>")
    assert "<login>p256895</login>" in env and "<senha>MTIzNDU2</senha>" in env


def test_xml_de_transmissao_do_selo():
    from cartorio.integracoes import siex
    selo = {"id": "RN202600999990000001ABC", "isento": 0, "status": 20, "tipoDeIntimacaoDeProtesto": 2, "objeto": "Apresentante: X",
            "origem": 1, "servidor": "Fulano", "visivelinternet": 1,
            "lancamentos": [{"sistemaConsumidor": "S", "data": "2026-11-25", "quantidade": 1, "referenciaDeCustas": "2100105",
                             "conteudo": "250.00", "valorEmolumentos": "14.19", "valorFundo": "1.00", "valorPago": "15.19",
                             "valorTjrn": "0.00", "valorfpge": "0.00", "valorfrmp": "0.00", "valorissqn": "0.00", "livro": "1", "folhas": "1",
                             "protocolo": "10", "dataprotocolo": "2026-11-25", "partes": "52998224725", "credor": "11222333000181"}]}
    assert siex.validar(selo) == []
    xml = siex.xml_selo(selo)
    assert xml.startswith("<selos><id>RN202600999990000001ABC</id><status>20</status>")
    assert "<referenciaDeCustas>2100105</referenciaDeCustas>" in xml
    sem_credor = {**selo, "lancamentos": [{k: v for k, v in selo["lancamentos"][0].items() if k != "credor"}]}
    assert any("credor" in e for e in siex.validar(sem_credor))
    assert siex.quantidade_admitida("2200570") > 1 and siex.quantidade_admitida("2200576") == 2 and siex.quantidade_admitida("2200101") == 1


def test_bloqueio_por_tentativas(novo_cliente):
    c = novo_cliente()
    for _ in range(5):
        c.entrar("escrevente", "errada")
    r = c.entrar("escrevente")
    assert "bloqueada" in r.text


def test_mfa_no_login(novo_cliente, ambiente):
    from cartorio.config import config
    from cartorio.db import conectar
    con = conectar(config.banco)
    seg = seguranca.novo_segredo_totp()
    con.execute("UPDATE usuarios SET mfa_segredo = ?, mfa_ativo = 1 WHERE login = 'oficial'", (seg,))
    c = novo_cliente()
    r = c.entrar("oficial")
    assert "Verificação em duas etapas" in r.text
    assert "/login/mfa" in str(c.get("/protocolos").url)
    r = c.post("/login/mfa", {"codigo": "000000"})
    assert "Código inválido" in r.text
    r = c.post("/login/mfa", {"codigo": seguranca.codigo_totp(seg), "proximo": "/"})
    assert "Olá, Maria" in r.text


def test_primeiro_acesso_exige_troca_de_senha_e_mfa(tmp_path, monkeypatch):
    from cartorio import config as cfg
    monkeypatch.setattr(cfg.config, "banco", tmp_path / "novo.db")
    from cartorio.web import criar_app
    from cartorio.db import conectar
    from cartorio.semente import inicializar
    senha = inicializar(conectar(cfg.config.banco))
    from tests.conftest import Cliente
    c = Cliente(criar_app())
    r = c.entrar("admin", senha)
    assert "Trocar senha" in r.text
    r = c.post("/trocar-senha", {"atual": senha, "nova": "fraca", "confirmacao": "fraca"})
    assert "precisa" in r.text
    r = c.post("/trocar-senha", {"atual": senha, "nova": "Nova$enhaForte2026", "confirmacao": "Nova$enhaForte2026"})
    assert "Autenticação em dois fatores" in r.text  # MFA obrigatório para admin fora do modo demonstração


def test_redefinir_senha_pela_linha_de_comando(ambiente, capsys):
    from cartorio.__main__ import main
    from cartorio.config import config
    from cartorio.db import conectar, um
    assert main(["redefinir-senha", "escrevente", "--zerar-mfa"]) == 0
    nova = capsys.readouterr().out.split(": ", 1)[1].split()[0]
    u = um(conectar(config.banco), "SELECT * FROM usuarios WHERE login = 'escrevente'")
    assert seguranca.conferir_senha(nova, u["senha_hash"]) and u["trocar_senha"] == 1 and u["mfa_ativo"] == 0
    assert main(["redefinir-senha", "inexistente"]) == 1


def test_mfa_codigo_nao_pode_ser_reutilizado_e_bloqueia_apos_falhas(novo_cliente, ambiente):
    from cartorio.config import config
    from cartorio.db import conectar
    con = conectar(config.banco)
    seg = seguranca.novo_segredo_totp()
    con.execute("UPDATE usuarios SET mfa_segredo = ?, mfa_ativo = 1 WHERE login = 'oficial'", (seg,))
    codigo = seguranca.codigo_totp(seg)
    c = novo_cliente()
    c.entrar("oficial")
    assert "Olá, Maria" in c.post("/login/mfa", {"codigo": codigo, "proximo": "/"}).text
    # o mesmo código, em outra sessão, é recusado (replay)
    c2 = novo_cliente()
    c2.entrar("oficial")
    assert "Código inválido" in c2.post("/login/mfa", {"codigo": codigo}).text
    # após 5 erros a sessão é encerrada
    for _ in range(seguranca.MFA_MAX_FALHAS - 1):  # a recusa do replay já foi a 1ª falha
        r = c2.post("/login/mfa", {"codigo": "000000"})
    assert str(r.url).rstrip("/").endswith("/login")
    destino = str(c2.get("/protocolos").url)
    assert "/login" in destino and "/login/mfa" not in destino
