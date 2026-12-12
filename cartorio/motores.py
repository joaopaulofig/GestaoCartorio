"""Ponto único onde cada especialidade acrescenta prazos e tarefas ao procedimento (chamado por procedimentos.sincronizar)."""
from __future__ import annotations

import calendar
import json
from datetime import date, timedelta

from . import procedimentos as pr
from . import certidoes, servicos
from . import validacao as v
from .db import todos, um


def ultimo_dia_util_mes_seguinte(d: date, extras: set[date]) -> date:
    ano, mes = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    dia = date(ano, mes, calendar.monthrange(ano, mes)[1])
    while not v.dia_util(dia, extras):
        dia -= timedelta(days=1)
    return dia


def _data_pagamento(con, pedido_id: int) -> date | None:
    """Data do primeiro pagamento (não estornado) do pedido: início do prazo das certidões do RI (LRP art. 19, §10)."""
    r = um(con, "SELECT MIN(quando) q FROM pagamentos p WHERE protocolo_id = ? AND valor > 0 AND estorno_de IS NULL"
                " AND NOT EXISTS (SELECT 1 FROM pagamentos e WHERE e.estorno_de = p.id)", pedido_id)
    return date.fromisoformat(r["q"][:10]) if r and r["q"] else None


def sincronizar_procedimento(con, proc, ato, e: dict) -> None:
    """Regras por especialidade. Idempotente (usa INSERT OR IGNORE nos prazos e chaves únicas nas tarefas)."""
    serv = servicos.serventia(con)
    extras = servicos.feriados_extras(con)
    pid = proc["id"]
    ativo = ato["situacao"] != "cancelado" and not proc["encerramento"]
    dados = json.loads(ato["dados"] or "{}")
    concl = date.fromisoformat(ato["concluido_em"][:10]) if ato["concluido_em"] else None
    indexar_ato(con, ato)
    from . import outros_motores
    outros_motores.gerar_anotacoes(con, ato)

    # comunicações às centrais: uma tarefa por item da fila ainda não enviado (docs/03 §8)
    if ato["situacao"] == "selado":
        for i in todos(con, "SELECT * FROM integracoes WHERE ato_id = ?", ato["id"]):
            aberta = i["situacao"] in ("pendente", "erro", "simulado")
            pr._tarefa(con, pid, f"central:{i['id']}", f"Enviar {i['central']}: {i['operacao'][:70]}", "escrevente", ativa=aberta and ativo)

    # Notas: DOI e CENSEC viram tarefas com prazo (docs/05 §2)
    if ato["atribuicao"] == "notas" and ato["tipo"] in ("NOT-ESC-CV", "NOT-ESC-DOA", "NOT-INV", "NOT-DIV", "NOT-UE", "NOT-PROC", "NOT-TEST") and concl:
        if ato["tipo"] in ("NOT-ESC-CV", "NOT-ESC-DOA"):
            fim = ultimo_dia_util_mes_seguinte(concl, extras)
            pr._prazo(con, pid, "doi", "DOI à Receita Federal", "IN RFB 1.112/2010 (último dia útil do mês seguinte)", concl, fim, "último dia útil do mês seguinte")
        n = serv["censec_dias_uteis"]
        pr._prazo(con, pid, "censec", "Comunicação ao CENSEC", "CNN (prazo a confirmar – PEN-12)", concl, v.somar_dias_uteis(concl, n, extras), f"{n} dias úteis (parâmetro da serventia)")

    # RI: saldo do art. 206-A e certidões
    if ato["tipo"] == "RI-PREN" and proc["apto_em"]:
        ini = date.fromisoformat(proc["apto_em"][:10])
        if "saldo" in (dados.get("pagamento_opcao") or "").lower():
            n = serv["saldo_206a_dias"]
            pr._prazo(con, pid, "saldo_206a", "Pagamento do saldo (art. 206-A)", "LRP art. 206-A, II (PEN-03 a confirmar)", ini, ini + timedelta(days=n), f"{n} dias corridos (parâmetro)")
    # Certidões de todas as especialidades: prazo legal por espécie (cartorio/certidoes.py, cap. 17)
    if ato["tipo"] in certidoes.TIPOS_CERTIDAO and ato["criado_em"]:
        ini = date.fromisoformat(ato["criado_em"][:10])
        pago = _data_pagamento(con, proc["pedido_id"]) if ato["atribuicao"] == "ri" else None
        r = certidoes.prazo(ato["tipo"], dados, pago or ini, extras)
        if r:
            fim, regra, base = r
            esp = certidoes.especie(ato["tipo"], dados)
            pr._prazo(con, pid, "certidao", f"Expedição da certidão ({esp.nome})", base, pago or ini, fim, regra)
            if pago:  # LRP art. 19, §10: o prazo corre do pagamento; ajusta o prazo criado antes dele
                con.execute("UPDATE prazos SET inicio = ?, fim = ?, regra = ? WHERE procedimento_id = ? AND chave = 'certidao' AND cumprido_em IS NULL AND inicio != ?",
                            (pago.isoformat(), fim.isoformat(), regra, pid, pago.isoformat()))

    # Protesto: 3 dias úteis, suspensos pela sustação; repasse ao credor
    if ato["tipo"] == "PROT-APONT" and concl:
        dp = v.ler_data(dados.get("data_protocolo", "")) or concl
        concl = dp
        base = v.somar_dias_uteis(concl, 3, extras)
        pr._prazo(con, pid, "protesto_3d", "Lavratura do protesto", "Lei 9.492/1997, art. 12", concl, base, "3 dias úteis da protocolização")
        sus = todos(con, "SELECT * FROM sustacoes WHERE procedimento_id = ?", pid)
        if sus:
            dias = 0
            hoje = date.today()
            for s_ in sus:
                ini = date.fromisoformat(s_["inicio"][:10])
                fim = date.fromisoformat(s_["fim"][:10]) if s_["fim"] else hoje
                dias += max(0, (fim - ini).days)
            novo = v.somar_dias_uteis(base, dias, extras) if dias else base
            con.execute("UPDATE prazos SET fim = ?, regra = ? WHERE procedimento_id = ? AND chave = 'protesto_3d' AND cumprido_em IS NULL",
                        (novo.isoformat(), f"3 dias úteis + {dias} dia(s) de sustação", pid))
            if any(s_["fim"] is None for s_ in sus):
                con.execute("UPDATE prazos SET cumprido_em = NULL WHERE procedimento_id = ? AND chave = 'protesto_3d'", (pid,))
    for r in todos(con, "SELECT * FROM repasses WHERE procedimento_id = ?", pid):
        pr._tarefa(con, pid, f"repasse:{r['id']}", f"Repassar ao credor {r['credor'][:40]} ({r['valor'] / 100:.2f})", "caixa", r["prazo_ate"], ativa=r["repassado_em"] is None)

    # Notas: verificações vencidas reabrem a tarefa
    hoje = date.today().isoformat()
    for ver in todos(con, "SELECT * FROM verificacoes WHERE procedimento_id = ?", pid):
        pend = (not ver["realizada_em"]) or (ver["validade_ate"] and ver["validade_ate"] < hoje)
        titulo = f"Verificação pendente: {ver['tipo']}" if not ver["realizada_em"] else f"Verificação vencida: {ver['tipo']}"
        pr._tarefa(con, pid, f"verif:{ver['id']}", titulo, "escrevente", ver["validade_ate"], ativa=pend and ativo and ato["situacao"] != "selado")

    # RCPN: habilitação
    h = um(con, "SELECT * FROM habilitacoes WHERE procedimento_id = ?", pid)
    if h:
        if h["edital_em"] and h["oposicao_ate"]:
            pr._prazo(con, pid, "oposicao", "Prazo de oposição ao edital", "CC art. 1.527 (PEN-10 a confirmar)", date.fromisoformat(h["edital_em"][:10]),
                      date.fromisoformat(h["oposicao_ate"][:10]), f"{serv['edital_oposicao_dias']} dias (parâmetro)")
        if h["valida_ate"]:
            pr._prazo(con, pid, "validade_habilitacao", "Validade da certidão de habilitação", "CC art. 1.532", date.fromisoformat(h["certidao_em"][:10]),
                      date.fromisoformat(h["valida_ate"][:10]), f"{serv['habilitacao_validade_dias']} dias")


def indexar_ato(con, ato) -> None:
    """Alimenta os índices pessoais (docs/04 §4): nomes e documentos de cada ato selado, por papel."""
    if ato["situacao"] != "selado":
        return
    dados = json.loads(ato["dados"] or "{}")
    ref = ato["numero_ato"] or (f"L{ato['livro']} f{ato['folha']}" if ato["livro"] else "")
    from .db import agora
    for k, val in dados.items():
        if not isinstance(val, str) or not val.strip():
            continue
        if k == "nome" or k.endswith("_nome") or k.endswith("nome") and k not in ("sobrenome",):
            prefixo = k[:-4].rstrip("_")
            doc = ""
            for sufixo in ("cpf", "doc", "documento", "cnpj"):
                for cand in (f"{prefixo}_{sufixo}" if prefixo else sufixo, f"{prefixo}{sufixo}"):
                    if dados.get(cand):
                        doc = str(dados[cand])
                        break
                if doc:
                    break
            con.execute("INSERT OR IGNORE INTO indices(atribuicao, ato_id, nome, documento, papel, referencia, criado_em) VALUES (?,?,?,?,?,?,?)",
                        (ato["atribuicao"], ato["id"], val.strip()[:120], doc[:30], prefixo or ato["tipo"], ref, agora()))
