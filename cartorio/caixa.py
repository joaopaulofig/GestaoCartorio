"""Caixa: sessões, pagamentos (parciais e mistos), alocação nas cobranças e estornos (FIN-01)."""
from __future__ import annotations

from datetime import date

from .db import agora, todos, um

MEIOS = {"dinheiro": "Dinheiro", "pix": "PIX", "debito": "Cartão de débito", "credito": "Cartão de crédito",
         "transferencia": "Transferência/TED", "boleto": "Boleto", "deposito_previo": "Depósito prévio"}


def sessao_aberta(con, operador_id: int):
    return um(con, "SELECT * FROM sessoes_caixa WHERE operador_id = ? AND situacao = 'aberta' ORDER BY id DESC LIMIT 1", operador_id)


def abrir(con, operador_id: int, saldo_inicial: int) -> int:
    if saldo_inicial < 0:
        raise ValueError("O fundo de troco não pode ser negativo")
    if sessao_aberta(con, operador_id):
        raise ValueError("Você já tem um caixa aberto")
    cur = con.execute("INSERT INTO sessoes_caixa(operador_id, aberta_em, saldo_inicial) VALUES (?,?,?)", (operador_id, agora(), saldo_inicial))
    return cur.lastrowid


def pago_da_cobranca(con, cobranca_id: int) -> int:
    r = um(con, "SELECT COALESCE(SUM(valor),0) v FROM alocacoes WHERE cobranca_id = ?", cobranca_id)
    return r["v"]


def saldo_protocolo(con, protocolo_id: int) -> dict:
    cobs = todos(con, "SELECT * FROM cobrancas WHERE protocolo_id = ? AND situacao IN ('pendente','paga') ORDER BY id", protocolo_id)
    devido = sum(c["valor"] for c in cobs)
    pago = sum(pago_da_cobranca(con, c["id"]) for c in cobs)
    return {"devido": devido, "pago": pago, "aberto": max(0, devido - pago), "cobrancas": cobs}


def receber(con, sessao, protocolo_id: int, valor: int, meio: str, comprovante: str, usuario_id: int, recebido: int = 0) -> int:
    """Recebe um pagamento e o aloca nas cobranças pendentes do protocolo, da mais antiga para a mais nova."""
    if meio not in MEIOS:
        raise ValueError("Meio de pagamento inválido")
    if valor <= 0:
        raise ValueError("Valor deve ser maior que zero")
    if meio != "dinheiro" and meio != "deposito_previo" and not comprovante.strip():
        raise ValueError("Informe o comprovante/NSU/ID da transação para pagamentos que não sejam em dinheiro")
    saldo = saldo_protocolo(con, protocolo_id)
    if saldo["aberto"] <= 0:
        raise ValueError("Não há valores em aberto neste protocolo")
    if valor > saldo["aberto"]:
        raise ValueError(f"Valor maior que o saldo em aberto ({saldo['aberto'] / 100:.2f}). Troco deve ser dado em dinheiro, não registrado como receita")
    troco = 0
    if meio == "dinheiro" and recebido:
        if recebido < valor:
            raise ValueError("O dinheiro entregue pelo cliente é menor que o valor a pagar")
        troco = recebido - valor  # o troco sai da gaveta: só o valor líquido entra como receita
    else:
        recebido = 0
    cur = con.execute("INSERT INTO pagamentos(sessao_id, protocolo_id, valor, meio, comprovante, quando, usuario_id, recebido, troco) VALUES (?,?,?,?,?,?,?,?,?)",
                      (sessao["id"], protocolo_id, valor, meio, comprovante.strip(), agora(), usuario_id, recebido, troco))
    pid = cur.lastrowid
    restante = valor
    for c in saldo["cobrancas"]:
        if restante <= 0:
            break
        falta = c["valor"] - pago_da_cobranca(con, c["id"])
        if falta <= 0:
            continue
        aloca = min(falta, restante)
        con.execute("INSERT INTO alocacoes(pagamento_id, cobranca_id, valor) VALUES (?,?,?)", (pid, c["id"], aloca))
        restante -= aloca
        if aloca == falta:
            con.execute("UPDATE cobrancas SET situacao = 'paga' WHERE id = ?", (c["id"],))
    return pid


def estornar(con, sessao, pagamento_id: int, motivo: str, usuario_id: int) -> int:
    """Estorno por lançamento compensatório; o pagamento original nunca é apagado (FIN-01.06).
    O estorno não cancela selo nem ato (RULE-FIN-003): divergências aparecem na conciliação."""
    p = um(con, "SELECT * FROM pagamentos WHERE id = ?", pagamento_id)
    if not p or p["estorno_de"] or p["valor"] <= 0:
        raise ValueError("Pagamento não encontrado ou não estornável")
    if um(con, "SELECT 1 FROM pagamentos WHERE estorno_de = ?", pagamento_id):
        raise ValueError("Este pagamento já foi estornado")
    if len(motivo.strip()) < 10:
        raise ValueError("Informe o motivo do estorno (mínimo de 10 caracteres)")
    cur = con.execute("INSERT INTO pagamentos(sessao_id, protocolo_id, valor, meio, comprovante, quando, usuario_id, estorno_de, motivo)"
                      " VALUES (?,?,?,?,?,?,?,?,?)",
                      (sessao["id"], p["protocolo_id"], -p["valor"], p["meio"], "", agora(), usuario_id, pagamento_id, motivo.strip()))
    eid = cur.lastrowid
    for a in todos(con, "SELECT * FROM alocacoes WHERE pagamento_id = ?", pagamento_id):
        con.execute("INSERT INTO alocacoes(pagamento_id, cobranca_id, valor) VALUES (?,?,?)", (eid, a["cobranca_id"], -a["valor"]))
        con.execute("UPDATE cobrancas SET situacao = 'pendente' WHERE id = ? AND situacao = 'paga'", (a["cobranca_id"],))
    return eid


def resumo_sessao(con, sessao_id: int) -> dict:
    pags = todos(con, "SELECT p.*, pr.numero FROM pagamentos p JOIN protocolos pr ON pr.id = p.protocolo_id WHERE sessao_id = ? ORDER BY p.id", sessao_id)
    por_meio: dict[str, int] = {}
    for p in pags:
        por_meio[p["meio"]] = por_meio.get(p["meio"], 0) + p["valor"]
    s = um(con, "SELECT * FROM sessoes_caixa WHERE id = ?", sessao_id)
    esperado_dinheiro = s["saldo_inicial"] + por_meio.get("dinheiro", 0)
    return {"sessao": s, "pagamentos": pags, "por_meio": por_meio, "total": sum(por_meio.values()), "esperado_dinheiro": esperado_dinheiro}


def fechar(con, sessao_id: int, saldo_informado: int, observacao: str) -> dict:
    if saldo_informado < 0:
        raise ValueError("A contagem do dinheiro na gaveta não pode ser negativa")
    r = resumo_sessao(con, sessao_id)
    dif = saldo_informado - r["esperado_dinheiro"]
    if dif != 0 and len(observacao.strip()) < 10:
        raise ValueError(f"Diferença de {dif / 100:.2f} no dinheiro: explique na observação antes de fechar")
    con.execute("UPDATE sessoes_caixa SET situacao = 'fechada', fechada_em = ?, saldo_informado = ?, observacao = ? WHERE id = ?",
                (agora(), saldo_informado, observacao.strip(), sessao_id))
    r["diferenca"] = dif
    return r


def conciliacao_dia(con, dia: date) -> dict:
    """Caixa × selos × atos do dia (equivalente digital da conferência diária com a guia do SIEX)."""
    d = dia.isoformat()
    recebido = um(con, "SELECT COALESCE(SUM(valor),0) v FROM pagamentos WHERE substr(quando,1,10) = ?", d)["v"]
    selos = todos(con, "SELECT s.*, a.tipo AS ato_tipo, a.valor_total, a.gratuito, pr.numero AS protocolo FROM selos s"
                       " JOIN atos a ON a.id = s.ato_id JOIN protocolos pr ON pr.id = s.protocolo_id"
                       " WHERE substr(s.utilizado_em,1,10) = ? ORDER BY s.codigo", d)
    atos = todos(con, "SELECT a.*, pr.numero AS protocolo FROM atos a JOIN protocolos pr ON pr.id = a.protocolo_id"
                      " WHERE a.situacao = 'selado' AND substr(a.concluido_em,1,10) = ?", d)
    valor_atos = sum(a["valor_total"] for a in atos if not a["gratuito"])
    divergencias = []
    for a in atos:
        if a["gratuito"] or not a["valor_total"]:  # sem valor cobrado não há pagamento a conferir
            continue
        cob = um(con, "SELECT * FROM cobrancas WHERE ato_id = ? AND situacao IN ('pendente','paga')", a["id"])
        if not cob or cob["situacao"] != "paga":
            divergencias.append(f"Ato #{a['id']} (protocolo {a['protocolo']}) selado sem pagamento integral (possível estorno posterior)")
    sem_selo = todos(con, "SELECT a.id, pr.numero FROM atos a JOIN protocolos pr ON pr.id = a.protocolo_id WHERE a.situacao = 'selado'"
                          " AND NOT EXISTS (SELECT 1 FROM selos s WHERE s.ato_id = a.id) AND a.tipo NOT IN ('RI-NOTA')")
    for a in sem_selo:
        divergencias.append(f"Ato #{a['id']} (protocolo {a['numero']}) concluído sem selo vinculado")
    pend_trans = um(con, "SELECT COUNT(*) n FROM selos WHERE transmissao IN ('pendente','erro','nao_enviado') AND situacao = 'utilizado'")["n"]
    return {"dia": dia, "recebido": recebido, "selos": selos, "atos": atos, "valor_atos": valor_atos,
            "divergencias": divergencias, "pendentes_transmissao": pend_trans}
