"""Correções da leitura do sistema como usuário (interface)."""
import re

from tests.test_competencias import _definir
from tests.test_fluxo_web import _abrir, _preencher_tudo


def _n_protocolos():
    from cartorio.config import config
    from cartorio.db import conectar
    con = conectar(config.banco)
    n = con.execute("SELECT COUNT(*) n FROM protocolos").fetchone()["n"]
    con.close()
    return n


def test_ato_de_outra_competencia_nao_cria_protocolo_vazio(cliente):
    cliente.entrar("oficial")
    antes = _n_protocolos()
    r = cliente.post("/protocolos/novo", {"atribuicao": "notas", "tipo": "RI-PREN", "apresentante_id": "1", "descricao": "x"})
    assert "não é da competência" in r.text
    assert _n_protocolos() == antes


def test_lista_de_atos_marca_a_competencia_de_cada_ato(cliente):
    cliente.entrar("oficial")
    h = cliente.get("/protocolos/novo").text
    # cartões de toque: um por competência e os atos de cada uma marcados com a competência (o JS mostra só os da escolhida)
    assert re.search(r'name="atribuicao" value="ri"', h) and re.search(r'<label class="ficha-toque" data-atr="ri">', h)
    assert 'data-filtra-atos-tiles="tipo"' in h


def test_menu_recolhivel_e_largura_do_assistente(cliente):
    cliente.entrar("oficial")
    assert 'data-menu' in cliente.get("/").text
    css = cliente.get("/static/css/app.css").text
    assert "minmax(0,1fr)" in css.split(".assistente{")[1].split("}")[0]


def test_perfis_sem_permissao_nao_veem_links_proibidos(cliente):
    cliente.entrar("caixa")
    h = cliente.get("/modulo/ri").text
    assert "/protocolos/novo?atribuicao=ri" not in h  # não cria ato
    assert 'href="/admin/serventia"' not in cliente.get("/selos").text
    assert "/integracoes/doi" not in cliente.get("/integracoes").text


def test_centrais_seguem_as_competencias(cliente):
    _definir("notas,ri")
    cliente.entrar("admin")
    h = cliente.get("/integracoes").text
    assert "CENSEC" in h and "ONR" in h
    for ausente in ("CENPROT", "ONRTDPJ", "SIRC"):
        assert f"<b>{ausente}</b>" not in h
    assert "<b>CENPROT</b>" not in cliente.get("/admin/centrais").text


def test_protocolo_sem_cobranca_nao_mostra_zero(cliente):
    cliente.entrar("oficial")
    aid = _abrir(cliente, "ri", "RI-CERT")
    pid = re.search(r"/protocolos/(\d+)", cliente.get(f"/atos/{aid}/revisao").text).group(1)
    assert "a calcular na conferência" in cliente.get(f"/protocolos/{pid}").text


def test_revisao_nao_oferece_envio_com_qualificacao_pendente(cliente):
    cliente.entrar("oficial")
    aid = _abrir(cliente, "ri", "RI-CERT")
    _preencher_tudo(cliente, aid, "RI-CERT")
    h = cliente.get(f"/atos/{aid}/revisao").text
    assert "Falta a qualificação para enviar" in h and "Tudo preenchido" not in h


def test_abas_do_ato_em_todas_as_telas(cliente):
    cliente.entrar("oficial")
    aid = _abrir(cliente, "ri", "RI-CERT")
    for url in (f"/atos/{aid}/etapa/0", f"/atos/{aid}/revisao", f"/atos/{aid}/procedimento"):
        h = cliente.get(url).text
        assert 'class="abas"' in h and "Qualificação e exigências" in h and "Documentos e participantes" in h, url
    h = cliente.get(f"/atos/{aid}/procedimento").text
    for aba in ("resumo", "qualificacao", "documentos", "minuta", "acoes", "historico"):
        assert f'data-aba="{aba}"' in h
    assert "Suscitar dúvida" not in h  # ação de título não aparece na certidão


def test_emolumentos_paginados_e_com_rotulo(cliente):
    cliente.entrar("admin")
    h = cliente.get("/admin/emolumentos").text
    assert h.count("<tr>") <= 45 and "Próxima" in h
    assert 'aria-label="Emolumento do item' in h


def test_tarefas_com_nome_do_ato_e_link(cliente):
    cliente.entrar("oficial")
    _abrir(cliente, "ri", "RI-CERT")
    h = cliente.get("/tarefas").text
    assert "Certidão de matrícula" in h and "Elaborar RI-CERT" not in h
    assert "Todas as tarefas abertas da serventia" in h
