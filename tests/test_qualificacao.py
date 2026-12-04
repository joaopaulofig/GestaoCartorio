"""Guia de exame e qualificação: marcação obrigatória, bloqueio, nota devolutiva e parâmetros."""
import re

from tests.test_fluxo_web import _abrir, _preencher_tudo


def _proc(c, aid):
    r = c.get(f"/atos/{aid}/procedimento")
    return re.search(r'action="/procedimentos/(\d+)/qualificacao"', r.text).group(1), re.findall(r'<select name="q_([^"]+)"', r.text), r


def _escritura(c):
    aid = _abrir(c, "notas", "NOT-ESC-CV")
    _preencher_tudo(c, aid, "NOT-ESC-CV", {3: {"pld_suspeita": "Não", "valor_venal": "", "modalidade": "Presencial"}})
    return aid


def test_ato_nao_segue_sem_exame_e_nao_conforme_gera_nota(cliente):
    cliente.entrar("oficial")
    aid = _escritura(cliente)
    r = cliente.post(f"/atos/{aid}/enviar")
    assert "Exame de qualificação não concluído" in r.text
    pid, itens, pag = _proc(cliente, aid)
    assert "Guia de exame e qualificação" in pag.text and "TN-02" in itens  # ITBI exigido por padrão
    # concluir com item faltando é recusado
    r = cliente.post(f"/procedimentos/{pid}/qualificacao", {f"q_{itens[0]}": "conforme", "acao": "concluir"})
    assert "Marque todos os itens" in r.text
    # "não se aplica" em item não situacional é recusado
    r = cliente.post(f"/procedimentos/{pid}/qualificacao", {"q_T-01": "nao_se_aplica"})
    assert "não admite" in r.text
    marc = {f"q_{i}": "conforme" for i in itens}
    marc.update({"q_TN-01": "nao_conforme", "o_TN-01": "certidão de matrícula emitida há 45 dias", "acao": "concluir"})
    r = cliente.post(f"/procedimentos/{pid}/qualificacao", marc)
    assert "Qualificação negativa" in r.text and "certidão de matrícula emitida há 45 dias" in r.text and "524 II" in r.text
    r = cliente.post(f"/atos/{aid}/enviar")
    assert "exigências abertas" in r.text
    # cumpre, reingressa: nova rodada herda os conformes e reabre o não conforme
    ex = re.search(r'action="/procedimentos/exigencias/(\d+)"', cliente.get(f"/procedimentos/{pid}").text).group(1)
    cliente.post(f"/procedimentos/exigencias/{ex}", {"situacao": "cumprida"})
    cliente.post(f"/procedimentos/{pid}/reingresso")
    r = cliente.post(f"/procedimentos/{pid}/qualificacao", {"q_TN-01": "conforme", "acao": "concluir"})
    assert "Qualificação positiva" in r.text
    r = cliente.post(f"/atos/{aid}/enviar")
    assert "Exame de qualificação" not in r.text
    r = cliente.post(f"/atos/{aid}/conferir", {"confirmo": "1"})
    assert "Cobrança enviada" in r.text


def test_parametro_itbi_troca_item(cliente):
    cliente.entrar("admin")
    r = cliente.post("/admin/parametros", {"par_itbi_escritura": "facultativo", "par_prazos_ri": "lei",
                                           "par_mp_habilitacao": "cn_rn", "par_intimacao_eletronica": "vedar"})
    assert "Parâmetros normativos salvos" in r.text
    cliente.entrar("oficial")
    aid = _escritura(cliente)
    _, itens, _ = _proc(cliente, aid)
    assert "TN-02f" in itens and "TN-02" not in itens
