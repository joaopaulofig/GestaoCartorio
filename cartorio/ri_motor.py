"""Onda 2 – Registro de Imóveis: apto, dúvida, cessação, devolução, encerramento diário, título contraditório e indicadores."""
from __future__ import annotations

import json
from datetime import date, datetime

from . import acervo, auditoria, procedimentos as pr
from .db import agora, todos, transacao, um

ErroRI = pr.ErroProc


def _proc_ri(con, proc_id):
    p = um(con, "SELECT * FROM procedimentos WHERE id = ?", proc_id)
    if not p or p["atribuicao"] != "ri":
        raise ErroRI("Procedimento do Registro de Imóveis não encontrado.")
    return p


def declarar_apto(con, usuario, proc_id: int, ip: str = "") -> None:
    p = _proc_ri(con, proc_id)
    if p["apto_em"]:
        raise ErroRI("O título já foi declarado apto.")
    e = pr.eixos(con, p)
    if e["exigencias_abertas"]:
        raise ErroRI("Há exigências abertas: resolva-as antes de declarar o título apto.")
    if um(con, "SELECT 1 FROM duvidas WHERE procedimento_id = ? AND decisao = ''", proc_id):
        raise ErroRI("Há dúvida registral pendente de decisão.")
    with transacao(con):
        con.execute("UPDATE procedimentos SET apto_em = ? WHERE id = ?", (agora(), proc_id))
        pr.evento(con, proc_id, usuario, "apto", "Qualificação positiva; plano de atos e saldo calculados")
        auditoria.registrar(con, "ri.apto", usuario, "procedimento", proc_id, {}, ip)
    pr.sincronizar(con)


def suscitar_duvida(con, usuario, proc_id: int, juizo: str, ip: str = "") -> int:
    p = _proc_ri(con, proc_id)
    if not um(con, "SELECT 1 FROM exigencias WHERE procedimento_id = ?", proc_id):
        raise ErroRI("A dúvida só cabe depois de uma nota devolutiva (exigência).")
    if um(con, "SELECT 1 FROM duvidas WHERE procedimento_id = ? AND decisao = ''", proc_id):
        raise ErroRI("Já existe dúvida em andamento.")
    if len(juizo.strip()) < 3:
        raise ErroRI("Informe o juízo competente.")
    with transacao(con):
        cur = con.execute("INSERT INTO duvidas(procedimento_id, suscitada_em, suscitada_por, juizo) VALUES (?,?,?,?)", (proc_id, agora(), usuario["id"], juizo.strip()[:120]))
        pr.evento(con, proc_id, usuario, "duvida", f"Suscitada ao juízo {juizo.strip()[:60]}; prenotação mantida até a decisão")
        auditoria.registrar(con, "ri.duvida", usuario, "procedimento", proc_id, {"juizo": juizo}, ip)
    pr.sincronizar(con)
    return cur.lastrowid


def remessa_duvida(con, usuario, duvida_id: int) -> None:
    d = um(con, "SELECT * FROM duvidas WHERE id = ?", duvida_id)
    if not d or d["remessa_em"]:
        raise ErroRI("Dúvida não encontrada ou remessa já registrada.")
    con.execute("UPDATE duvidas SET remessa_em = ? WHERE id = ?", (agora(), duvida_id))
    pr.evento(con, d["procedimento_id"], usuario, "duvida_remetida", "Remetida ao juízo; anotação no protocolo")


def decidir_duvida(con, usuario, duvida_id: int, decisao: str, obs: str, ip: str = "") -> None:
    d = um(con, "SELECT * FROM duvidas WHERE id = ?", duvida_id)
    if not d or d["decisao"]:
        raise ErroRI("Dúvida não encontrada ou já decidida.")
    if decisao not in ("procedente", "improcedente"):
        raise ErroRI("Decisão inválida.")
    if len(obs.strip()) < 10:
        raise ErroRI("Registre o teor da decisão (mínimo de 10 caracteres).")
    with transacao(con):
        con.execute("UPDATE duvidas SET decisao = ?, decidida_em = ?, observacao = ? WHERE id = ?", (decisao, agora(), obs.strip(), duvida_id))
        msg = "Julgada improcedente: volta à qualificação." if decisao == "improcedente" else "Julgada procedente: exigência mantida; se não cumprida, o oficial decide a cessação da eficácia."
        pr.evento(con, d["procedimento_id"], usuario, "duvida_decidida", f"{msg} {obs.strip()[:100]}")
        auditoria.registrar(con, "ri.duvida_decisao", usuario, "duvida", duvida_id, {"decisao": decisao}, ip)
    pr.sincronizar(con)


def desistencia_com_devolucao(con, usuario, proc_id: int, valor: int, motivo: str, ip: str = "") -> None:
    p = _proc_ri(con, proc_id)
    ato = um(con, "SELECT * FROM atos WHERE id = ?", p["ato_id"])
    cob = um(con, "SELECT id FROM cobrancas WHERE ato_id = ? AND situacao IN ('pendente','paga')", ato["id"])
    pago = 0
    if cob:
        pago = um(con, "SELECT COALESCE(SUM(valor),0) v FROM alocacoes WHERE cobranca_id = ?", cob["id"])["v"]
    if valor < 0 or valor > pago:
        raise ErroRI(f"A devolução não pode passar do valor pago ({pago / 100:.2f}).")
    with transacao(con):
        pr.encerrar(con, usuario, proc_id, "desistencia", motivo, ip)
        if valor > 0:
            cur = con.execute("INSERT INTO devolucoes(procedimento_id, valor, motivo, base_legal, registrada_em, registrada_por) VALUES (?,?,?,?,?,?)",
                              (proc_id, valor, motivo.strip(), "LRP art. 206 (PEN-03 a confirmar)", agora(), usuario["id"]))
            pr._tarefa(con, proc_id, f"devolucao:{cur.lastrowid}", f"Devolver {valor / 100:.2f} ao apresentante (desistência)", "caixa")
            pr.evento(con, proc_id, usuario, "devolucao", f"Devolução de {valor / 100:.2f} a processar pelo caixa (estorno independente do selo)")


def pagar_devolucao(con, usuario, dev_id: int) -> None:
    d = um(con, "SELECT * FROM devolucoes WHERE id = ?", dev_id)
    if not d or d["paga_em"]:
        raise ErroRI("Devolução não encontrada ou já paga.")
    con.execute("UPDATE devolucoes SET paga_em = ? WHERE id = ?", (agora(), dev_id))
    con.execute("UPDATE tarefas SET situacao = 'concluida', concluida_em = ? WHERE procedimento_id = ? AND chave = ?", (agora(), d["procedimento_id"], f"devolucao:{dev_id}"))
    pr.evento(con, d["procedimento_id"], usuario, "devolucao_paga", f"{d['valor'] / 100:.2f}")


def titulo_do_dia(con, dia: str):
    return todos(con, "SELECT a.numero_ato, a.id FROM atos a WHERE a.tipo = 'RI-PREN' AND a.situacao = 'selado' AND substr(a.concluido_em,1,10) = ? ORDER BY a.id", dia)


def hora_atual() -> str:
    return datetime.now().strftime("%H:%M")


def encerrar_dia(con, usuario, dia: str, ip: str = "") -> int:
    try:
        d = date.fromisoformat(dia)
    except ValueError:
        raise ErroRI("Data inválida.")
    if d > date.today():
        raise ErroRI("Não se encerra dia futuro.")
    serv = um(con, "SELECT * FROM serventia WHERE id = 1")
    if not serv["modo_demonstracao"]:
        # Decisão do oficial (12/12/2026): só o oficial ou o substituto assina o termo, e só depois do expediente.
        if usuario["perfil"] != "oficial":
            raise ErroRI("O termo de encerramento é assinado somente pelo oficial ou pelo substituto.")
        if d == date.today() and hora_atual() < serv["expediente_fim"]:
            raise ErroRI(f"O dia só pode ser encerrado depois do fim do expediente ({serv['expediente_fim']}).")
    if um(con, "SELECT 1 FROM encerramentos_diarios WHERE livro = 'RI-LIVRO1' AND data = ?", dia):
        raise ErroRI("O dia já foi encerrado (o termo não se altera).")
    ts = titulo_do_dia(con, dia)
    with transacao(con):
        cur = con.execute("INSERT INTO encerramentos_diarios(livro, data, total_titulos, primeiro, ultimo, lavrado_em, usuario_id) VALUES ('RI-LIVRO1',?,?,?,?,?,?)",
                          (dia, len(ts), ts[0]["numero_ato"] if ts else "", ts[-1]["numero_ato"] if ts else "", agora(), usuario["id"]))
        auditoria.registrar(con, "ri.encerramento_diario", usuario, "livro", dia, {"titulos": len(ts)}, ip)
    return cur.lastrowid


def dias_sem_encerramento(con, ate: date | None = None) -> list[str]:
    """Dias úteis desde a primeira prenotação sem termo de encerramento (inclui dias sem títulos)."""
    from . import validacao as v
    ate = ate or date.today()
    p = um(con, "SELECT MIN(substr(concluido_em,1,10)) d FROM atos WHERE tipo = 'RI-PREN' AND concluido_em IS NOT NULL")
    if not p or not p["d"]:
        return []
    d = date.fromisoformat(p["d"])
    feriados = {date.fromisoformat(r["data"]) for r in todos(con, "SELECT data FROM feriados")}
    feitos = {r["data"] for r in todos(con, "SELECT data FROM encerramentos_diarios WHERE livro = 'RI-LIVRO1'")}
    out = []
    from datetime import timedelta
    while d <= ate:
        if v.dia_util(d, feriados) and d.isoformat() not in feitos:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def contraditorios(con, proc) -> list[dict]:
    """Outros procedimentos do RI em aberto que citam a mesma matrícula (título contraditório, LRP art. 190)."""
    ato = um(con, "SELECT * FROM atos WHERE id = ?", proc["ato_id"])
    ms = set(acervo.matriculas_citadas(json.loads(ato["dados"] or "{}")))
    if not ms:
        return []
    out = []
    for o in todos(con, "SELECT p.*, a.dados FROM procedimentos p JOIN atos a ON a.id = p.ato_id WHERE p.atribuicao = 'ri' AND p.id != ? AND p.encerramento = '' AND p.entrega_em IS NULL AND a.situacao != 'cancelado'", proc["id"]):
        comuns = ms & set(acervo.matriculas_citadas(json.loads(o["dados"] or "{}")))
        if comuns:
            out.append({"id": o["id"], "numero": o["numero_juridico"], "tipo": o["tipo"], "matriculas": sorted(comuns), "anterior": o["id"] < proc["id"]})
    return out


def indicador_real(con, q: str):
    q = (q or "").strip()
    if not q:
        return []
    return todos(con, "SELECT m.*, (SELECT COUNT(*) FROM matricula_lancamentos l WHERE l.matricula_id = m.id) AS lancamentos FROM matriculas m"
                      " WHERE CAST(m.numero AS TEXT) = ? OR m.descricao_imovel LIKE ? OR m.inscricao_municipal = ? ORDER BY m.numero LIMIT 100", q, f"%{q}%", q)


def indicador_pessoal(con, q: str, atribuicao: str = "ri"):
    q = (q or "").strip()
    if not q:
        return []
    like = f"%{q}%"
    return todos(con, "SELECT i.*, a.tipo, a.numero_ato, a.livro, a.folha FROM indices i JOIN atos a ON a.id = i.ato_id WHERE i.atribuicao = ? AND (i.nome LIKE ? OR i.documento LIKE ?) ORDER BY i.nome, i.id LIMIT 200", atribuicao, like, like)
