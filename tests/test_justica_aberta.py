"""Cadastro da serventia no padrão do Justiça Aberta (CNJ)."""
import json
from datetime import date

from cartorio.integracoes import justica_aberta as ja


def test_mapear_resposta_tolerante():
    r = ja.mapear_resposta({"data": [{"cns": "123456", "denominacao": "1º Ofício de Notas", "cnpj": "11.222.333/0001-81",
                                      "cidade": {"nome": "Assú", "uf": "RN"}, "telefone": "84 3331-0000"}]})
    assert r["cns"] == "12.345-6" and r["municipio"] == "Assú" and r["uf"] == "RN" and r["nome"].startswith("1º")


def test_consulta_cns_falha_de_rede_vira_preenchimento_manual():
    def quebra(url):
        raise OSError("bloqueado")
    ok, msg = ja.consultar_cns("12.345-6", quebra)
    assert not ok and "à mão" in msg
    assert ja.consultar_cns("123", quebra)[0] is False


def test_consulta_cns_monta_url_publica():
    urls = []

    def t(url):
        urls.append(url)
        return 200, json.dumps({"cns": "123456", "denominacao": "Cartório X"}).encode()
    ok, campos = ja.consultar_cns("12.345-6", t)
    assert ok and campos["nome"] == "Cartório X"
    assert urls[0].startswith("https://justicaabertaapi.cnj.jus.br/api/serventias/extrajudiciais/procura/123456")


def test_prazos_prov_218():
    # 1º semestre de 2026: 10º dia útil de julho/2026 (1/7 é quarta)
    assert ja.prazo_semestral(2026, 1) == date(2026, 7, 14)
    assert ja.prazo_semestral(2026, 2).month == 1 and ja.prazo_semestral(2026, 2).year == 2027
    assert ja.prazo_mensal(date(2026, 12, 4)) == date(2026, 12, 15)


def test_tela_salvar_conferir_e_importar(cliente):
    cliente.entrar("admin")
    r = cliente.get("/admin/justica-aberta")
    assert r.status_code == 200 and "Justiça Aberta" in r.text
    dados = {"cns": "123456", "nome": "Cartório Teste", "cnpj": "11.222.333/0001-81", "ja_situacao_serventia": "provida",
             "cep": "59650-000", "municipio": "Assú", "uf": "rn", "endereco": "Rua A, 1", "bairro": "Centro", "comarca": "Assú",
             "telefone": "84 3331-0000", "email": "c@x.br", "horario_funcionamento": "8h às 17h", "oficial": "Fulano",
             "oficial_cpf": "529.982.247-25", "ja_situacao_responsavel": "titular", "atr_notas": "1", "atr_ri": "1"}
    r = cliente.post("/admin/justica-aberta", dados)
    assert "Cadastro salvo" in r.text and "obrigatório" not in r.text
    r = cliente.post("/admin/justica-aberta/conferir")
    assert "conferido com o Justiça Aberta" in r.text
    r = cliente.post("/admin/justica-aberta", dados | {"cnpj": "123"})
    assert "CNPJ da serventia inválido" in r.text
    r = cliente.post("/admin/justica-aberta/importar", {"json": json.dumps({"denominacao": "Cartório Novo", "bairro": "Centro"})})
    assert "Cartório Novo" in r.text and "Aplicar campos marcados" in r.text
    r = cliente.post("/admin/justica-aberta/aplicar", {"usar_nome": "1", "novo_nome": "Cartório Novo"})
    assert "1 campo(s) atualizado(s)" in r.text
    r = cliente.post("/admin/justica-aberta/substitutos", {"nome": "Beltrano", "cpf": "529.982.247-25", "cargo": "substituto"})
    assert "Beltrano" in r.text
    r = cliente.post("/admin/justica-aberta/lancamento", {"tipo": "semestral", "referencia": "2026-S1"})
    assert "registrado" in r.text
    r = cliente.get("/admin/justica-aberta/produtividade.csv?ref=2026-S1")
    assert r.status_code == 200 and "Tabelionato de Notas" in r.text


def test_consulta_com_login_exigido_orienta_o_usuario():
    from cartorio.integracoes import justica_aberta as ja
    ok, msg = ja.consultar_cns("09.382-3", transporte=lambda url: (401, b'{"login":true}'))
    assert not ok and "exige login" in msg and "Importar JSON" in msg
