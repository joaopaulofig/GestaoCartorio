"""Selos: virada de ano, reserva, consumo e concorrência."""
import sqlite3
import threading
from datetime import date

import pytest

from cartorio import selos
from cartorio.db import conectar, transacao, um, todos


def _cns(con):
    return um(con, "SELECT cns FROM serventia WHERE id = 1")["cns"]


def _codigo(ano, seq, cns="123456", isento=0):
    letras = "ABC"
    return f"RN{ano}{isento}{cns}{seq:07d}{letras}"


@pytest.fixture()
def con(ambiente):
    from cartorio import config as cfg
    c = conectar(cfg.config.banco)
    c.execute("DELETE FROM selos")
    c.commit()
    yield c
    c.close()


def _ato(con):
    return {"id": None, "protocolo_id": None}  # o consumo não depende de um ato real para o teste de estoque


def test_selo_de_ano_anterior_nao_e_sorteado(con):
    ano = date.today().year
    with transacao(con):
        selos.cadastrar_codigos(con, [_codigo(ano - 1, 1), _codigo(ano - 1, 2)], None, cns="123456")
        selos.cadastrar_codigos(con, [_codigo(ano, 10)], None, cns="123456")
    assert selos.estoque(con)["Normal"] == 1
    assert selos.situacao_do_estoque(con)["vencidos"] == 2
    s = selos.proximo_disponivel(con, False)
    assert s["codigo"] == _codigo(ano, 10)


def test_so_vencidos_mensagem_clara(con):
    ano = date.today().year
    with transacao(con):
        selos.cadastrar_codigos(con, [_codigo(ano - 1, 1)], None, cns="123456")
    with pytest.raises(ValueError, match="anos anteriores"):
        selos.proximo_disponivel(con, False)


def test_encerrar_vencidos_cancela_so_os_antigos(con):
    ano = date.today().year
    with transacao(con):
        selos.cadastrar_codigos(con, [_codigo(ano - 1, 1), _codigo(ano, 2)], None, cns="123456")
        assert selos.encerrar_vencidos(con) == 1
    sit = {r["codigo"]: r["situacao"] for r in todos(con, "SELECT codigo, situacao FROM selos")}
    assert sit[_codigo(ano - 1, 1)] == "cancelado" and sit[_codigo(ano, 2)] == "disponivel"


def test_utilizar_nao_reaproveita_selo(con):
    ano = date.today().year
    ato = _ato(con)
    with transacao(con):
        selos.cadastrar_codigos(con, [_codigo(ano, 1), _codigo(ano, 2)], None, cns="123456")
        a = selos.utilizar(con, False, ato, 1)
        b = selos.utilizar(con, False, ato, 1)
    assert a != b
    with pytest.raises(ValueError, match="Não há Selo"):
        with transacao(con):
            selos.utilizar(con, False, ato, 1)


def test_dois_processos_nunca_recebem_o_mesmo_selo(ambiente):
    from cartorio import config as cfg
    ano = date.today().year
    c0 = conectar(cfg.config.banco)
    c0.execute("DELETE FROM selos")
    c0.commit()
    ato = _ato(c0)
    with transacao(c0):
        selos.cadastrar_codigos(c0, [_codigo(ano, i) for i in range(1, 41)], None, cns="123456")
    usados, erros = [], []

    def trabalhar():
        c = conectar(cfg.config.banco)
        for _ in range(10):
            try:
                with transacao(c):
                    usados.append(selos.utilizar(c, False, ato, 1))
            except (ValueError, sqlite3.OperationalError) as e:
                erros.append(e)
        c.close()

    ts = [threading.Thread(target=trabalhar) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(usados) == len(set(usados)), "selo duplicado"
    assert len(usados) + len(erros) == 40


def test_cns_diferente_e_formato_invalido_recusados(con):
    ano = date.today().year
    with pytest.raises(ValueError, match="CNS"):
        selos.cadastrar_codigos(con, [_codigo(ano, 1, cns="999999")], None, cns="123456")
    with pytest.raises(ValueError, match="formato"):
        selos.cadastrar_codigos(con, ["RN123"], None)
