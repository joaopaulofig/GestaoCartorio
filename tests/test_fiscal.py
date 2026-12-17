"""NFS-e (simulada), CNPJ técnico e Livro Diário Auxiliar da Receita e da Despesa."""
import json
import re
from datetime import date

from cartorio import validacao as v
from cartorio.config import config
from cartorio.db import conectar, todos, um

from .test_balcao import _atendimento


def test_cnpj_alfanumerico():
    assert v.cnpj_alfa_valido("12.ABC.345/01DE-35")  # exemplo oficial da Receita
    assert v.cnpj_alfa_valido("11.222.333/0001-81")
    assert not v.cnpj_alfa_valido("12.ABC.345/01DE-36")
    assert not v.cnpj_alfa_valido("12.ABC.345/01DE-3A")
    assert not v.cnpj_alfa_valido("")


def _atendimento_pago(cliente):
    aid = _atendimento(cliente, "987.654.321-00")
    cliente.post(f"/balcao/{aid}/confirmar", {"qtd_autenticacao": "2", "cliente_confirmou": "1"})
    cliente.post(f"/balcao/{aid}/autenticar", {"quantidade": "2", "faces": "1", "especie_aut": "Cópia de documento físico"})
    cliente.post(f"/balcao/{aid}/encerrar")
    con = conectar(config.banco)
    a = um(con, "SELECT * FROM atendimentos WHERE id = ?", aid)
    total = sum(c["valor"] for c in todos(con, "SELECT valor FROM cobrancas WHERE protocolo_id = ?", a["protocolo_id"]))
    cliente.post("/caixa/abrir", {"saldo_inicial": "0,00"})
    cliente.post(f"/balcao/{aid}/receber", {"valor": f"{total / 100:.2f}".replace(".", ","), "meio": "dinheiro", "comprovante": ""})
    return a["protocolo_id"]


def test_nfse_exige_configuracao_e_emite(cliente):
    cliente.entrar("admin")
    pid = _atendimento_pago(cliente)
    con = conectar(config.banco)
    con.execute("UPDATE serventia SET nfse_emitente_doc = '', nfse_cod_municipio = ''")
    con.close()
    r = cliente.post(f"/fiscal/nfse/protocolo/{pid}")
    assert "Configure em Administração" in r.text
    # configuração com CNPJ técnico inválido é recusada
    base = {"emitente_tipo": "cnpj", "emitente_doc": "11.222.333/0001-81", "nfse_cod_municipio": "2400208", "nfse_serie": "1", "destacar": "1",
            "nfse_ibs_pct": "0,1", "nfse_cbs_pct": "0,9", "nfse_ambiente": "homologacao"}
    r = cliente.post("/admin/fiscal", {**base, "tec_cnpj": "11.111.111/1111-11"})
    assert "CNPJ técnico inválido" in r.text
    r = cliente.post("/admin/fiscal", {**base, "tec_cnpj": "12.ABC.345/01DE-35", "tec_razao": "Software House Ltda"})
    assert "Configuração fiscal salva" in r.text
    r = cliente.post(f"/fiscal/nfse/protocolo/{pid}")
    assert "nota(s) emitida(s)" in r.text
    con = conectar(config.banco)
    notas = todos(con, "SELECT * FROM nfse ORDER BY id")
    assert len(notas) == 1 and {n["ambiente"] for n in notas} == {"homologacao"}
    n = notas[0]
    assert n["tec_cnpj"] == "12ABC34501DE35" and len(n["chave"]) == 53 and n["chave"].startswith("NFS")
    assert "<CNPJDesenvolvedor>12ABC34501DE35</CNPJDesenvolvedor>" in n["xml"] and "<tpAmb>2</tpAmb>" in n["xml"]
    assert n["valor_servico"] > 0 and n["valor_ibs"] == round(n["valor_servico"] * 0.001) and n["valor_cbs"] == round(n["valor_servico"] * 0.009)
    # não duplica
    r = cliente.post(f"/fiscal/nfse/protocolo/{pid}")
    assert "Não há atos pagos sem nota" in r.text
    r = cliente.get(f"/fiscal/nfse/{n['id']}")
    assert "NOTA FISCAL DE SERVIÇO ELETRÔNICA" in r.text and "HOMOLOGAÇÃO" in r.text and "12ABC34501DE35" in r.text
    assert cliente.get(f"/fiscal/nfse/{n['id']}/xml").headers["content-type"].startswith("application/xml")
    # cancelamento exige motivo e libera nova emissão
    r = cliente.post(f"/fiscal/nfse/{n['id']}/cancelar", {"motivo": "curto"})
    assert "mínimo de 15" in r.text
    r = cliente.post(f"/fiscal/nfse/{n['id']}/cancelar", {"motivo": "Dados do tomador digitados errado"})
    assert "Nota cancelada" in r.text
    r = cliente.post(f"/fiscal/nfse/emitir/{n['ato_id']}")
    assert "Nota emitida" in r.text
    assert um(con, "SELECT COUNT(*) n FROM nfse WHERE situacao = 'emitida'")["n"] == 1


def test_nfse_so_ato_pago(cliente):
    cliente.entrar("admin")
    aid = _atendimento(cliente, "987.654.321-00")
    cliente.post(f"/balcao/{aid}/confirmar", {"qtd_autenticacao": "1", "cliente_confirmou": "1"})
    cliente.post(f"/balcao/{aid}/autenticar", {"quantidade": "1", "faces": "1", "especie_aut": "Cópia de documento físico"})
    cliente.post(f"/balcao/{aid}/encerrar")
    con = conectar(config.banco)
    ato = um(con, "SELECT * FROM atos WHERE tipo = 'BAL-AUT'")
    r = cliente.post(f"/fiscal/nfse/emitir/{ato['id']}")
    assert "Configure" in r.text or "integralmente pago" in r.text
    assert um(con, "SELECT COUNT(*) n FROM nfse")["n"] == 0


def test_livro_diario_auxiliar(cliente):
    cliente.entrar("admin")
    _atendimento_pago(cliente)
    hoje = date.today()
    r = cliente.get(f"/livro?ano={hoje.year}&mes={hoje.month}")
    assert "Livro Diário Auxiliar" in r.text and "ISS sobre emolumentos" in r.text
    con = conectar(config.banco)
    from cartorio import livro
    m = livro.mes(con, hoje.year, hoje.month)
    soma_emol = sum(json.loads(a["memoria"])["componentes"]["emolumento"] for a in todos(con, "SELECT * FROM atos WHERE situacao = 'selado' AND gratuito = 0"))
    assert m["receita"] == soma_emol > 0 and m["despesa"] > 0
    # despesa: valida, lança, estorna
    r = cliente.post("/livro/despesa", {"data": hoje.isoformat(), "categoria": "iss", "valor": "10", "descricao": "xxxxxx"})
    assert "Escolha a categoria" in r.text
    r = cliente.post("/livro/despesa", {"data": hoje.isoformat(), "categoria": "informatica", "valor": "250,00", "descricao": "Licença de software", "comprovante": "NF 123"})
    assert "Despesa lançada" in r.text
    m2 = livro.mes(con, hoje.year, hoje.month)
    assert m2["despesa"] == m["despesa"] + 25000
    did = um(con, "SELECT id FROM livro_despesas")["id"]
    r = cliente.post(f"/livro/despesa/{did}/estornar", {"motivo": "Lançada em duplicidade"})
    assert "Estorno lançado" in r.text
    assert livro.mes(con, hoje.year, hoje.month)["despesa"] == m["despesa"]
    try:
        con.execute("DELETE FROM livro_despesas")
        assert False
    except Exception as e:
        assert "não se apaga" in str(e)
    assert "receita" in cliente.get(f"/livro/csv?ano={hoje.year}&mes={hoje.month}").text
    r = cliente.get(f"/livro/termo/abertura?ano={hoje.year}")
    assert "TERMO DE ABERTURA" in r.text
    r = cliente.post(f"/livro/termo/abertura?ano={hoje.year}", {"numero_livro": "7", "folhas": "300"})
    assert "Termo registrado" in r.text


def test_permissoes_fiscais(novo_cliente):
    c = novo_cliente()
    c.entrar("atendente")
    assert c.get("/fiscal/nfse").status_code == 403 and c.get("/livro").status_code == 403 and c.get("/admin/fiscal").status_code == 403


def test_calendario_altera_prazo_ri(cliente):
    from datetime import date as d
    from cartorio import servicos
    cliente.entrar("admin")
    ato = {"tipo": "RI-PREN", "concluido_em": "2026-12-01T10:00:00"}
    con = conectar(config.banco)
    antes = servicos.prazos_ri(ato, con)["registro"]
    r = cliente.post("/admin/feriados", {"data": "2026-12-02", "descricao": "Feriado municipal teste", "tipo": "municipal"})
    assert "Dia sem expediente salvo" in r.text
    assert servicos.prazos_ri(ato, con)["registro"] > antes
