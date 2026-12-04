"""Onda 1: procedimento, eixos, prazos, tarefas, exigências, rodadas e entrega."""
from datetime import date, timedelta

from cartorio import procedimentos as pr
from cartorio.config import config
from cartorio.db import conectar, todos, um

from .test_fiscal import _atendimento_pago

from tests.test_fluxo_web import _qualificar


def _novo_ato(cliente, atribuicao="notas", tipo=None):
    from cartorio import catalogo
    t = tipo or next(x.codigo for x in catalogo.por_atribuicao(atribuicao) if x.codigo not in catalogo.TIPOS_BALCAO)
    cliente.post("/protocolos/novo", {"atribuicao": atribuicao, "tipo": t, "apresentante_id": "1", "descricao": "Teste onda 1"})
    con = conectar(config.banco)
    return um(con, "SELECT * FROM atos ORDER BY id DESC"), con


def test_migracao_e_eixos(cliente):
    cliente.entrar("oficial")
    ato, con = _novo_ato(cliente)
    r = cliente.get("/tarefas")
    assert r.status_code == 200
    p = um(con, "SELECT * FROM procedimentos WHERE ato_id = ?", ato["id"])
    assert p and p["rodada"] == 1
    e = pr.eixos(con, p)
    assert e["fase"] == "elaboracao" and e["financeiro"] == "sem cobrança" and e["entrega"] == "não disponível"
    assert um(con, "SELECT 1 FROM tarefas WHERE procedimento_id = ? AND chave = 'elaborar' AND situacao = 'aberta'", p["id"])
    # idempotente
    pr.sincronizar(con); pr.sincronizar(con)
    assert um(con, "SELECT COUNT(*) n FROM procedimentos WHERE ato_id = ?", ato["id"])["n"] == 1
    # histórico somente inclusão
    try:
        con.execute("DELETE FROM procedimento_eventos")
        assert False
    except Exception as ex:
        assert "somente inclusão" in str(ex)
    assert "Eixos de situação" in cliente.get(f"/procedimentos/{p['id']}").text


def test_balcao_nao_gera_procedimento(cliente):
    cliente.entrar("admin")
    _atendimento_pago(cliente)
    con = conectar(config.banco)
    pr.sincronizar(con)
    assert um(con, "SELECT COUNT(*) n FROM procedimentos")["n"] == 0


def test_exigencia_rodada_e_nota_devolutiva(cliente):
    cliente.entrar("oficial")
    ato, con = _novo_ato(cliente)
    cliente.get("/tarefas")
    p = um(con, "SELECT * FROM procedimentos WHERE ato_id = ?", ato["id"])
    url = f"/procedimentos/{p['id']}"
    r = cliente.post(url + "/exigencia", {"item": "x", "fundamento": "y"})
    assert "Descreva a exigência" in r.text
    r = cliente.post(url + "/exigencia", {"item": "Apresentar certidão atualizada", "fundamento": "Art. de teste"})
    assert "Exigência formulada" in r.text
    p = um(con, "SELECT * FROM procedimentos WHERE id = ?", p["id"])
    assert pr.eixos(con, p)["fase"] == "exigencia"
    assert "Apresentar certidão atualizada" in cliente.get(url + "/nota-devolutiva").text
    r = cliente.post(url + "/reingresso")
    assert "Resolva" in r.text
    ex = um(con, "SELECT id FROM exigencias")["id"]
    r = cliente.post(f"/procedimentos/exigencias/{ex}", {"situacao": "nao_atendida", "observacao": "curto"})
    assert "mínimo de 10" in r.text
    cliente.post(f"/procedimentos/exigencias/{ex}", {"situacao": "cumprida"})
    assert "rodada 2" in cliente.post(url + "/reingresso").text
    # rodada 2 exige justificativa e preserva a anterior
    r = cliente.post(url + "/exigencia", {"item": "Outra exigência nova", "fundamento": "Art. de teste"})
    assert "justificativa" in r.text
    r = cliente.post(url + "/exigencia", {"item": "Outra exigência nova", "fundamento": "Art. de teste", "justificativa": "Fato novo apontado na rodada 2"})
    assert "Exigência formulada" in r.text
    assert {x["rodada"] for x in todos(con, "SELECT rodada FROM exigencias")} == {1, 2}


def test_prazo_vencido_gera_tarefa_sem_cancelar(cliente):
    cliente.entrar("oficial")
    ato, con = _novo_ato(cliente)
    cliente.get("/tarefas")
    p = um(con, "SELECT * FROM procedimentos WHERE ato_id = ?", ato["id"])
    con.execute("INSERT INTO prazos(procedimento_id, chave, tipo, inicio, fim) VALUES (?,?,?,?,?)",
                (p["id"], "teste", "Prazo de teste", (date.today() - timedelta(days=9)).isoformat(), (date.today() - timedelta(days=2)).isoformat()))
    r = cliente.get("/prazos?f=vencidos")
    assert "Prazo de teste" in r.text
    t = um(con, "SELECT * FROM tarefas WHERE chave = 'prazo:teste'")
    assert t and t["papel"] == "oficial" and t["situacao"] == "aberta"
    assert um(con, "SELECT situacao FROM atos WHERE id = ?", ato["id"])["situacao"] == "rascunho"  # nada foi cancelado
    pid = um(con, "SELECT id FROM prazos WHERE chave = 'teste'")["id"]
    assert "cumprido" in cliente.post(f"/prazos/{pid}/cumprir").text
    assert um(con, "SELECT situacao FROM tarefas WHERE chave = 'prazo:teste'")["situacao"] == "concluida"


def test_tarefas_por_papel(novo_cliente):
    c1 = novo_cliente(); c1.entrar("oficial")
    _novo_ato(c1)
    c2 = novo_cliente(); c2.entrar("caixa")
    r = c2.get("/tarefas")
    assert "Elaborar" not in r.text  # tarefa de escrevente não aparece para o caixa
    r = c1.get("/tarefas")
    assert "Elaborar" in r.text


def test_ato_selado_prazos_ri_e_entrega(cliente):
    from .test_fluxo_web import _abrir, _preencher_tudo
    import re
    cliente.entrar("oficial")
    aid = _abrir(cliente, "ri", "RI-PREN")
    _preencher_tudo(cliente, aid, "RI-PREN", {0: {"canal": "Balcão"}})
    _qualificar(cliente, aid)
    cliente.post(f"/atos/{aid}/enviar")
    cliente.post(f"/atos/{aid}/conferir", {"confirmo": "1"})
    cliente.post("/caixa/abrir", {"saldo_inicial": "0"})
    con = conectar(config.banco)
    cliente.get("/tarefas")
    p0 = um(con, "SELECT * FROM procedimentos WHERE ato_id = ?", aid)
    pid = p0["pedido_id"]
    assert um(con, "SELECT 1 FROM tarefas WHERE procedimento_id = ? AND chave = 'receber' AND situacao = 'aberta'", p0["id"])
    valor = con.execute("SELECT valor FROM cobrancas WHERE ato_id = ?", (aid,)).fetchone()[0]
    cliente.post("/caixa/receber", {"protocolo_id": str(pid), "valor": f"{valor / 100:.2f}".replace(".", ","), "meio": "dinheiro"})
    cliente.post(f"/atos/{aid}/selar")
    cliente.get("/prazos")
    z = {x["chave"] for x in todos(con, "SELECT chave FROM prazos WHERE procedimento_id = ?", p0["id"])}
    assert {"ri_registro", "ri_eficacia", "retirada"} <= z
    p = um(con, "SELECT * FROM procedimentos WHERE id = ?", p0["id"])
    e = pr.eixos(con, p)
    assert e["fase"] == "formalizado" and e["financeiro"] == "quitada" and e["entrega"] == "disponível" and e["selo"].startswith(("atribu", "transmitido"))
    r = cliente.post(f"/procedimentos/{p['id']}/entrega", {"nome": "Jo", "documento": "1"})
    assert "Informe o nome e o documento" in r.text
    r = cliente.post(f"/procedimentos/{p['id']}/entrega", {"nome": "Maria Apresentante", "documento": "123456789"})
    assert "Entrega registrada" in r.text
    assert pr.eixos(con, um(con, "SELECT * FROM procedimentos WHERE id = ?", p["id"]))["fase"] == "entregue"
    assert um(con, "SELECT cumprido_em FROM prazos WHERE procedimento_id = ? AND chave = 'retirada'", p["id"])["cumprido_em"]
    assert um(con, "SELECT situacao FROM tarefas WHERE procedimento_id = ? AND chave = 'entregar'", p["id"])["situacao"] == "concluida"
