"""Ondas 0 a 7: acervo, RI, protesto, notas, RCPN, RTD, RCPJ, relatórios e centrais."""
from datetime import date, timedelta

import pytest

from cartorio import acervo, outros_motores as om, procedimentos as pr, ri_motor as ri
from cartorio.config import config
from cartorio.db import conectar, todos, um

from .test_procedimentos import _novo_ato as _novo


def _novo_ato(cliente, atr="notas"):
    ato, con = _novo(cliente, atr)
    pr.sincronizar(con)
    return ato, con


def _usuario(con):
    return um(con, "SELECT * FROM usuarios WHERE perfil = 'oficial'")


def test_telas_das_ondas_abrem(cliente):
    cliente.entrar("oficial")
    for url in ("/livros", "/ri/encerramento", "/ri/indicadores?q=silva", "/protesto/painel", "/notas/agenda", "/rcpn/anotacoes",
                "/rcpj/entidades", "/indices?q=maria", "/relatorios/mensal", "/admin/centrais", "/admin/fluxos", "/tarefas", "/prazos"):
        r = cliente.get(url)
        assert r.status_code == 200, url
    assert "Aprovar" in cliente.get("/livros").text or "Livro" in cliente.get("/livros").text


def test_andamento_publico_sem_login(app):
    from fastapi.testclient import TestClient
    r = TestClient(app).get("/andamento?numero=xx")
    assert r.status_code == 200 and "não encontrado" in r.text


@pytest.mark.parametrize("atr", ["notas", "ri", "protesto", "rcpn", "rtd", "rcpj"])
def test_procedimento_abre_por_especialidade(cliente, atr):
    cliente.entrar("oficial")
    ato, con = _novo_ato(cliente, atr)
    p = um(con, "SELECT * FROM procedimentos WHERE ato_id = ?", ato["id"])
    assert p
    r = cliente.get(f"/procedimentos/{p['id']}")
    assert r.status_code == 200 and "Documentos e participantes" in r.text


def test_documento_hash_e_integridade(cliente):
    cliente.entrar("oficial")
    ato, con = _novo_ato(cliente, "notas")
    p = um(con, "SELECT * FROM procedimentos WHERE ato_id = ?", ato["id"])
    u = _usuario(con)
    did = acervo.guardar_documento(con, u, p["id"], None, b"%PDF-1.4 teste", "rg.pdf", "application/pdf", "frente")
    assert acervo.verificar_integridade(con, did)
    acervo.conferir_documento(con, u, did, "conferido")
    d = um(con, "SELECT * FROM documentos WHERE id = ?", did)
    open(d["caminho"], "wb").write(b"adulterado")
    assert not acervo.verificar_integridade(con, did)


def test_documento_cifrado_em_disco_e_baixado_decifrado(cliente):
    from cartorio import cofre
    cliente.entrar("oficial")
    ato, con = _novo_ato(cliente, "notas")
    p = um(con, "SELECT * FROM procedimentos WHERE ato_id = ?", ato["id"])
    did = acervo.guardar_documento(con, _usuario(con), p["id"], None, b"%PDF-1.4 sigiloso", "rg.pdf", "application/pdf", "frente")
    d = um(con, "SELECT * FROM documentos WHERE id = ?", did)
    assert b"sigiloso" not in open(d["caminho"], "rb").read()
    r = cliente.get(f"/documentos/{did}")
    assert r.status_code == 200 and r.content == b"%PDF-1.4 sigiloso"


def test_minuta_versoes_e_aprovacao(cliente):
    cliente.entrar("oficial")
    ato, con = _novo_ato(cliente, "notas")
    p = um(con, "SELECT * FROM procedimentos WHERE ato_id = ?", ato["id"])
    u = _usuario(con)
    v1 = acervo.salvar_minuta(con, u, p["id"], "Minuta do ato, versão um, com texto suficiente.")
    v2 = acervo.salvar_minuta(con, u, p["id"], "Minuta do ato, versão dois, com texto suficiente.")
    assert v2 > v1 or v2 == 2
    with pytest.raises(ValueError):
        acervo.salvar_minuta(con, u, p["id"], "curta")
    r = cliente.post(f"/registro/minuta_aprovar/{v2 if v2 < 100 else 2}", {"proc": str(p["id"])})
    assert r.status_code == 200


def test_ri_duvida_devolucao_e_encerramento(cliente):
    cliente.entrar("oficial")
    ato, con = _novo_ato(cliente, "ri")
    p = um(con, "SELECT * FROM procedimentos WHERE ato_id = ?", ato["id"])
    u = _usuario(con)
    pr.formular_exigencia(con, u, p["id"], "Apresentar certidão", "LRP art. 198")
    did = ri.suscitar_duvida(con, u, p["id"], "1ª Vara de Registros Públicos")
    ri.remessa_duvida(con, u, did)
    ri.decidir_duvida(con, u, did, "improcedente", "Decisão do juízo: dúvida improcedente")
    with pytest.raises(ValueError):
        ri.encerrar_dia(con, u, (date.today() + timedelta(days=2)).isoformat())
    ri.encerrar_dia(con, u, date.today().isoformat())
    with pytest.raises(ValueError):
        ri.encerrar_dia(con, u, date.today().isoformat())  # termo não se altera
    assert cliente.get("/ri/encerramento").status_code == 200


def test_protesto_intimacao_sustacao_repasse_lote(cliente):
    cliente.entrar("oficial")
    ato, con = _novo_ato(cliente, "protesto")
    p = um(con, "SELECT * FROM procedimentos WHERE ato_id = ?", ato["id"])
    u = _usuario(con)
    iid = om.registrar_intimacao(con, u, p["id"], "carta", "BR123")
    om.retorno_intimacao(con, u, iid, "recebida")
    assert om.intimado(con, p["id"])
    sid = om.registrar_sustacao(con, u, p["id"], "Processo 0001")
    om.encerrar_sustacao(con, u, sid, "revogada")
    rid = om.criar_repasse(con, u, p["id"], "Banco X", 5000)
    om.registrar_repasse(con, u, rid, "comprovante-1")
    csv_ok = b"credor,credor_doc,devedor_nome,devedor_doc,valor,vencimento,especie,numero\nBanco X,12345678000195,Fulano,11144477735,100.00,2026-01-10,DMI,001\nBanco X,,,,0,,,\n"
    lote = om.importar_lote(con, u, "lote.csv", csv_ok)
    itens = todos(con, "SELECT * FROM lote_itens WHERE lote_id = ?", lote)
    assert len(itens) == 2 and any(i["erro"] for i in itens)
    assert om.painel_protesto(con) is not None


def test_notas_pld_e_verificacoes(cliente):
    cliente.entrar("oficial")
    ato, con = _novo_ato(cliente, "notas")
    p = um(con, "SELECT * FROM procedimentos WHERE ato_id = ?", ato["id"])
    u = _usuario(con)
    vid = om.criar_verificacao(con, u, p["id"], "cnib")
    om.registrar_verificacao(con, u, vid, "regular", (date.today() + timedelta(days=30)).isoformat())
    om.registrar_pld(con, u, p["id"], "Beneficiário", True, "alto", "TED", True)
    from cartorio import bloqueios
    assert bloqueios.verificar(con, um(con, "SELECT * FROM atos WHERE id = ?", ato["id"]), "selar")
    om.aprovar_pld(con, u, p["id"])
    om.registrar_coaf(con, u, p["id"], "COAF-1")


def test_rcpn_habilitacao_e_rcpj_diretoria(cliente):
    cliente.entrar("oficial")
    ato, con = _novo_ato(cliente, "rcpn")
    p = um(con, "SELECT * FROM procedimentos WHERE ato_id = ?", ato["id"])
    u = _usuario(con)
    om.abrir_habilitacao(con, u, p["id"], "Ana", "Bruno", False)
    om.publicar_edital(con, u, p["id"])
    h = um(con, "SELECT * FROM habilitacoes WHERE procedimento_id = ?", p["id"])
    assert h["edital_em"] and h["oposicao_ate"]
    eid = om.criar_entidade(con, u, "Associação X", "", "Natal", "Cultural")
    om.adicionar_diretor(con, u, eid, "Carlos", "", "Presidente", "2025-01-01", "2026-12-31")
    om.adicionar_diretor(con, u, eid, "Dora", "", "Presidente", "2020-01-01", "2020-12-31")
    assert [d["nome"] for d in om.diretoria_vigente(con, eid, date(2026, 6, 1))] == ["Carlos"]
    assert cliente.get("/rcpj/entidades").status_code == 200


def test_rtd_diligencias_e_assinatura_e_centrais(cliente):
    cliente.entrar("oficial")
    ato, con = _novo_ato(cliente, "rtd")
    p = um(con, "SELECT * FROM procedimentos WHERE ato_id = ?", ato["id"])
    u = _usuario(con)
    for _ in range(3):
        om.registrar_diligencia(con, u, p["id"], "Rua A", "ausente", "")
    assert om.situacao_notificacao(con, p["id"])
    aid = om.assinar_documento(con, u, p["id"], "certidao", "conteudo do documento")
    assert om.conferir_assinatura(con, aid, "conteudo do documento") and not om.conferir_assinatura(con, aid, "outro")
    with pytest.raises(ValueError):
        om.definir_ambiente_central(con, u, "CNIB", "producao", True)
    with pytest.raises(ValueError):
        om.definir_ambiente_central(con, u, "CNIB", "homologacao", False)
    om.definir_ambiente_central(con, u, "CNIB", "homologacao", True)
    om.registrar_teste_homologacao(con, u, "CNIB")
    om.definir_ambiente_central(con, u, "CNIB", "producao", True)


def test_fluxo_configuravel_e_encerrar(cliente):
    cliente.entrar("oficial")
    ato, con = _novo_ato(cliente, "ri")
    p = um(con, "SELECT * FROM procedimentos WHERE ato_id = ?", ato["id"])
    u = _usuario(con)
    pr.salvar_fluxo(con, u, "ri", ["elaboracao"])
    assert set(pr.fluxo_da(con, "ri")) >= pr.FASES_OBRIGATORIAS  # fases obrigatórias não saem
    pr.encerrar(con, u, p["id"], "desistencia", "Cliente desistiu")
    assert um(con, "SELECT encerramento FROM procedimentos WHERE id = ?", p["id"])["encerramento"] == "desistencia"


def test_relatorio_mensal_csv(cliente):
    cliente.entrar("oficial")
    r = cliente.get("/relatorios/mensal?csv=1")
    assert r.status_code == 200 and "text/csv" in r.headers["content-type"]
