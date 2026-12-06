"""Regra de visibilidade: sem a competência na serventia, nada dela aparece e as rotas ficam bloqueadas."""
import pytest

from cartorio import competencias


def _definir(atribuicoes):
    from cartorio.config import config
    from cartorio.db import conectar
    con = conectar(config.banco)
    con.execute("UPDATE serventia SET atribuicoes = ? WHERE id = 1", (atribuicoes,))
    con.commit()
    con.close()


ROTAS_POR_COMPETENCIA = {
    "rcpn": ["/modulo/rcpn", "/rcpn/anotacoes", "/consultas/rcpn"],
    "protesto": ["/modulo/protesto", "/protesto/painel", "/consultas/protesto"],
    "rcpj": ["/modulo/rcpj", "/rcpj/entidades", "/consultas/rcpj"],
    "rtd": ["/modulo/rtd", "/consultas/rtd"],
    "notas": ["/modulo/notas", "/balcao", "/notas/livro", "/notas/agenda", "/consultas/notas"],
    "ri": ["/modulo/ri", "/ri/encerramento", "/ri/indicadores", "/consultas/ri"],
}


def test_competencia_da_rota():
    assert competencias.competencia_da_rota("/balcao/5/etiquetas") == "notas"
    assert competencias.competencia_da_rota("/ri/matriculas/1") == "ri"
    assert competencias.competencia_da_rota("/consultas/rtd") == "rtd"
    assert competencias.competencia_da_rota("/consultas") is None
    assert competencias.competencia_da_rota("/protocolos") is None  # não confundir com /protesto
    assert competencias.competencia_da_rota("/caixa") is None


def test_menu_so_mostra_competencias_da_serventia(cliente):
    _definir("notas,ri")
    cliente.entrar("admin")
    h = cliente.get("/").text
    for rotulo in ("Balcão: firmas e autenticações", "Livros de Notas", "Encerramento diário", "Indicadores real e pessoal"):
        assert rotulo in h
    for ausente in ("/modulo/rcpn", "/modulo/protesto", "/modulo/rtd", "/modulo/rcpj", "/protesto/painel", "/rcpj/entidades", "/rcpn/anotacoes"):
        assert ausente not in h, ausente


def test_menu_completo_com_todas(cliente):
    _definir("notas,ri,rcpn,protesto,rtd,rcpj")
    cliente.entrar("admin")
    h = cliente.get("/").text
    for url in ("/modulo/rcpn", "/modulo/protesto", "/modulo/rtd", "/modulo/rcpj", "/protesto/painel", "/rcpj/entidades", "/rcpn/anotacoes", "/balcao", "/ri/indicadores"):
        assert f'href="{url}"' in h, url


@pytest.mark.parametrize("ausente", ["rcpn", "protesto", "rcpj", "rtd", "notas", "ri"])
def test_rotas_bloqueadas_sem_a_competencia(cliente, ausente):
    todas = ["notas", "ri", "rcpn", "protesto", "rtd", "rcpj"]
    _definir(",".join(a for a in todas if a != ausente))
    cliente.entrar("admin")
    for url in ROTAS_POR_COMPETENCIA[ausente]:
        r = cliente.get(url)
        assert r.status_code == 403 and "Competência não habilitada" in r.text, url
    # as demais continuam abertas
    outra = next(a for a in todas if a != ausente)
    assert cliente.get(ROTAS_POR_COMPETENCIA[outra][0]).status_code == 200


def test_formularios_e_listas_nao_oferecem_a_competencia_ausente(cliente):
    _definir("notas,ri")
    cliente.entrar("admin")
    h = cliente.get("/protocolos/novo").text
    assert "Tabelionato de Notas" in h and "Registro de Imóveis" in h
    assert "Protesto" not in h and "Registro Civil" not in h and "Títulos e Documentos" not in h
    assert "Tabelionato de Protesto" not in cliente.get("/protocolos").text
    assert "Tabelionato de Protesto" not in cliente.get("/indices").text
    assert "Tabelionato de Protesto" not in cliente.get("/admin/emolumentos").text
    assert "Tabelionato de Protesto" not in cliente.get("/admin/fluxos").text
    assert "Tabelionato de Protesto" not in cliente.get("/consultas/ri").text
    assert cliente.get("/protocolos/novo?atribuicao=protesto").status_code == 403


def test_abrir_protocolo_de_competencia_ausente_e_recusado(cliente):
    _definir("notas,ri")
    cliente.entrar("oficial")
    cliente.get("/protocolos/novo")
    r = cliente.post("/protocolos/novo", {"atribuicao": "protesto", "apresentante_id": "1", "descricao": "x"})
    assert "não está habilitada" in r.text


def test_painel_e_certidoes_respeitam_a_regra(cliente):
    _definir("notas")
    cliente.entrar("admin")
    h = cliente.get("/").text
    cartoes = h.split('data-aba="resumo"')[1].split('data-aba="filas"')[0]  # aba "Competências" do painel
    assert "Tabelionato de Notas" in cartoes and "Registro de Imóveis" not in cartoes
    c = cliente.get("/certidoes").text
    assert "RI-CERT" not in c and "NOT-CERT" in c


def test_nao_deixa_salvar_serventia_sem_nenhuma_competencia(cliente):
    cliente.entrar("admin")
    r = cliente.post("/admin/serventia", {"nome": "X", "iss_percentual": "5"})
    assert "ao menos uma atribuição" in r.text


def test_reabilitar_traz_tudo_de_volta(cliente):
    _definir("notas")
    cliente.entrar("admin")
    assert cliente.get("/modulo/ri").status_code == 403
    _definir("notas,ri")
    assert cliente.get("/modulo/ri").status_code == 200
