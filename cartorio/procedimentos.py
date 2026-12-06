"""Onda 1 – motor de procedimento: eixos de situação, prazos, tarefas, exigências, rodadas e entrega (docs/03).

O protocolo atual é o Pedido (há a visão `pedidos`). Cada ato não-balcão ganha um Procedimento com histórico somente inclusão.
Os eixos são DERIVADOS do estado real do ato, da cobrança e dos selos, para nunca divergirem; o que é novo e gravado: exigências,
rodadas, prazos, tarefas e entrega. A sincronização é idempotente e roda na inicialização (migração dos dados atuais) e ao abrir
as telas. Prazo vencido gera tarefa para o oficial e nunca cancela nada sozinho (escopo §10.3).
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

from . import auditoria, catalogo, servicos
from . import validacao as v
from .db import agora, todos, transacao, um

FASES = {
    "elaboracao": "Qualificação e elaboração",
    "exigencia": "Em exigência",
    "duvida": "Dúvida suscitada",
    "conferencia": "Conferência e aprovação",
    "financeiro": "Acerto financeiro",
    "selos": "Atribuição de selos",
    "formalizado": "Formalizado – entrega",
    "entregue": "Entregue",
    "encerrado": "Encerrado sem ato",
}
PAPEIS = {"atendente": "Atendente", "escrevente": "Escrevente", "oficial": "Oficial", "caixa": "Caixa"}
PERFIL_PAPEL = {"atendente": "atendente", "escrevente": "escrevente", "oficial": "oficial", "admin": "oficial", "caixa": "caixa"}


class ErroProc(ValueError):
    pass


def evento(con, proc_id: int, usuario, ev: str, detalhes: str = "") -> None:
    con.execute("INSERT INTO procedimento_eventos(procedimento_id, quando, usuario_id, evento, detalhes) VALUES (?,?,?,?,?)",
                (proc_id, agora(), usuario["id"] if usuario else None, ev, detalhes))


def _numero_juridico(con, ato) -> str:
    p = um(con, "SELECT numero FROM protocolos WHERE id = ?", ato["protocolo_id"])
    if ato["tipo"] == "RI-PREN":
        return p["numero"]
    n = um(con, "SELECT COUNT(*) n FROM procedimentos WHERE pedido_id = ?", ato["protocolo_id"])["n"] + 1
    return f"{p['numero']}-{n}"


def garantir(con, ato) -> int:
    r = um(con, "SELECT id FROM procedimentos WHERE ato_id = ?", ato["id"])
    if r:
        return r["id"]
    cur = con.execute("INSERT INTO procedimentos(pedido_id, ato_id, atribuicao, tipo, numero_juridico, criado_em) VALUES (?,?,?,?,?,?)",
                      (ato["protocolo_id"], ato["id"], ato["atribuicao"], ato["tipo"], _numero_juridico(con, ato), ato["criado_em"] or agora()))
    evento(con, cur.lastrowid, None, "criado", "Procedimento criado a partir do ato" + (" (migração)" if ato["situacao"] != "rascunho" else ""))
    return cur.lastrowid


def eixos(con, proc, ato=None) -> dict:
    ato = ato or um(con, "SELECT * FROM atos WHERE id = ?", proc["ato_id"])
    exig = todos(con, "SELECT * FROM exigencias WHERE procedimento_id = ? AND rodada = ?", proc["id"], proc["rodada"])
    abertas = [e for e in exig if e["situacao"] == "aberta"]
    cob = um(con, "SELECT * FROM cobrancas WHERE ato_id = ? AND situacao IN ('pendente','paga') ORDER BY id DESC", ato["id"])
    if ato["gratuito"]:
        fin = "gratuita"
    elif not cob:
        fin = "sem cobrança"
    elif cob["situacao"] == "paga":
        fin = "quitada"
    else:
        pago = um(con, "SELECT COALESCE(SUM(valor),0) v FROM alocacoes WHERE cobranca_id = ?", cob["id"])["v"]
        fin = "parcial" if pago else "cobrança emitida"
    selos = todos(con, "SELECT * FROM selos WHERE ato_id = ? AND situacao NOT IN ('cancelado','reservado')", ato["id"])
    if not selos:
        selo = "não aplicável" if ato["situacao"] != "selado" else "sem selo"
    elif any(s["transmissao"] == "erro" for s in selos):
        selo = "divergente"
    elif all(s["transmissao"] == "transmitido" for s in selos):
        selo = "transmitido"
    elif all(s["transmissao"] in ("transmitido", "simulado") for s in selos):
        selo = "transmitido (simulado)"
    else:
        selo = "atribuído"
    sit = ato["situacao"]
    if sit == "cancelado" or proc["encerramento"]:
        fase = "encerrado"
    elif um(con, "SELECT 1 FROM duvidas WHERE procedimento_id = ? AND decisao = ''", proc["id"]):
        fase = "duvida"
    elif abertas:
        fase = "exigencia"
    elif sit == "rascunho":
        fase = "elaboracao"
    elif sit == "aguardando_conferencia":
        fase = "conferencia"
    elif sit == "aguardando_pagamento":
        fase = "financeiro"
    elif sit == "pronto_para_selar":
        fase = "selos"
    else:
        fase = "entregue" if proc["entrega_em"] else "formalizado"
    if abertas:
        qual = "pendente"
    elif proc["qualificacao_ok_rodada"] and proc["qualificacao_ok_rodada"] == proc["rodada"]:
        qual = "positiva"
    elif sit == "rascunho":
        marcados = um(con, "SELECT COUNT(*) n FROM qualificacao_itens WHERE procedimento_id = ? AND rodada = ? AND estado != ''", proc["id"], proc["rodada"])
        qual = "negativa" if exig else ("em andamento" if marcados and marcados["n"] else "não iniciada")
    else:
        qual = "positiva"
    entrega = "entregue" if proc["entrega_em"] else ("disponível" if sit == "selado" else "não disponível")
    livro = "lançado" if sit == "selado" and (ato["livro"] or ato["numero_ato"]) else "não lançado"
    return {"fase": fase, "fase_nome": FASES[fase], "qualificacao": qual, "financeiro": fin, "selo": selo, "entrega": entrega, "livro": livro,
            "escrituracao": {"rascunho": "em elaboração", "aguardando_conferencia": "em revisão", "aguardando_pagamento": "aprovada",
                             "pronto_para_selar": "aprovada", "selado": "formalizada", "cancelado": "cancelada"}[sit],
            "exigencias_abertas": len(abertas)}


def situacao_prazo(p, hoje: date | None = None) -> str:
    hoje = hoje or date.today()
    if p["cumprido_em"]:
        return "cumprido"
    return "vencido" if date.fromisoformat(p["fim"]) < hoje else "correndo"


def _prazo(con, proc_id: int, chave: str, tipo: str, base: str, inicio: date, fim: date, regra: str) -> None:
    con.execute("INSERT OR IGNORE INTO prazos(procedimento_id, chave, tipo, base_legal, inicio, fim, regra) VALUES (?,?,?,?,?,?,?)",
                (proc_id, chave, tipo, base, inicio.isoformat(), fim.isoformat(), regra))


def _tarefa(con, proc_id: int, chave: str, titulo: str, papel: str, vencimento: str | None = None, ativa: bool = True) -> None:
    t = um(con, "SELECT * FROM tarefas WHERE procedimento_id = ? AND chave = ?", proc_id, chave)
    if ativa and not t:
        con.execute("INSERT INTO tarefas(procedimento_id, chave, titulo, papel, vencimento, criada_em) VALUES (?,?,?,?,?,?)",
                    (proc_id, chave, titulo, papel, vencimento, agora()))
    elif ativa and t and t["situacao"] == "concluida" and t["chave"].startswith("prazo:") is False:
        con.execute("UPDATE tarefas SET situacao = 'aberta', concluida_em = NULL WHERE id = ?", (t["id"],))
    elif not ativa and t and t["situacao"] == "aberta":
        con.execute("UPDATE tarefas SET situacao = 'concluida', concluida_em = ? WHERE id = ?", (agora(), t["id"]))


def sincronizar(con) -> None:
    """Cria procedimentos faltantes e recalcula prazos e tarefas. Idempotente."""
    with transacao(con):
        for ato in todos(con, "SELECT * FROM atos WHERE id NOT IN (SELECT ato_id FROM procedimentos)"):
            if ato["tipo"] in catalogo.TIPOS_BALCAO:
                continue
            garantir(con, ato)
        extras = servicos.feriados_extras(con)
        serv = servicos.serventia(con)
        retirada = serv["prazo_retirada_dias"] if "prazo_retirada_dias" in serv.keys() else 0
        for proc in todos(con, "SELECT * FROM procedimentos"):
            ato = um(con, "SELECT * FROM atos WHERE id = ?", proc["ato_id"])
            if not proc["pai_id"]:
                pren = json.loads(ato["dados"] or "{}").get("prenotacao") if ato["atribuicao"] == "ri" and ato["tipo"] != "RI-PREN" else None
                if pren:
                    pai = um(con, "SELECT p.id FROM procedimentos p JOIN atos a ON a.id = p.ato_id WHERE a.tipo = 'RI-PREN' AND a.numero_ato = ?", str(pren))
                    if pai:
                        con.execute("UPDATE procedimentos SET pai_id = ? WHERE id = ?", (pai["id"], proc["id"]))
                        evento(con, proc["id"], None, "vinculado", f"Reunido ao procedimento da prenotação {pren}")
            e = eixos(con, proc, ato)
            pid = proc["id"]
            from . import motores
            motores.sincronizar_procedimento(con, proc, ato, e)
            if proc["tipo"] == "RI-PREN" and ato["concluido_em"]:
                ini = date.fromisoformat(ato["concluido_em"][:10])
                from . import qualificacao
                if qualificacao.parametro(con, "par_prazos_ri") == "cn_rn":
                    _prazo(con, pid, "ri_registro", "Qualificação e registro da prenotação", "CN RN art. 281 (parâmetro da serventia)", ini,
                           ini + timedelta(days=15), "15 dias corridos para qualificar; ato até o 30º dia")
                    _prazo(con, pid, "ri_eficacia", "Eficácia da prenotação", "CN RN art. 286 (parâmetro da serventia)", ini,
                           ini + timedelta(days=30), "30 dias corridos")
                else:
                    _prazo(con, pid, "ri_registro", "Qualificação e registro da prenotação", "LRP art. 188 (Lei 14.382/2022)", ini,
                           v.somar_dias_uteis(ini, 10, extras), "10 dias úteis, com calendário da serventia")
                    if not um(con, "SELECT 1 FROM exigencias WHERE procedimento_id = ?", pid):
                        _prazo(con, pid, "ri_registro_5d", "Registro de título sem exigências", "LRP art. 188, §1º (conferir com o oficial)", ini,
                               v.somar_dias_uteis(ini, 5, extras), "5 dias úteis quando o título não tem exigências")
                    _prazo(con, pid, "ri_eficacia", "Eficácia da prenotação", "LRP art. 205 (Lei 14.382/2022)", ini,
                           v.somar_dias_uteis(ini, 20, extras), "20 dias úteis, com calendário da serventia")
            if ato["situacao"] == "selado" and retirada and not proc["entrega_em"] and ato["concluido_em"]:
                ini = date.fromisoformat(ato["concluido_em"][:10])
                _prazo(con, pid, "retirada", "Retirada do documento pelo cliente", "Configuração operacional da serventia (não é prazo legal)", ini,
                       ini + timedelta(days=retirada), f"{retirada} dias corridos")
            ativo = ato["situacao"] != "cancelado" and not proc["encerramento"]
            _tarefa(con, pid, "conferir", f"Conferir {proc['tipo']} {proc['numero_juridico']}", "oficial", ativa=ativo and ato["situacao"] == "aguardando_conferencia")
            _tarefa(con, pid, "receber", f"Receber pagamento do protocolo {proc['numero_juridico']}", "caixa", ativa=ativo and e["fase"] == "financeiro")
            _tarefa(con, pid, "selar", f"Atribuir selos e formalizar {proc['tipo']} {proc['numero_juridico']}", "escrevente", ativa=ativo and ato["situacao"] == "pronto_para_selar")
            _tarefa(con, pid, "elaborar", f"Elaborar {proc['tipo']} {proc['numero_juridico']}", "escrevente", ativa=ativo and e["fase"] == "elaboracao")
            _tarefa(con, pid, "exigencia", f"Acompanhar exigências de {proc['numero_juridico']}", "atendente", ativa=ativo and e["fase"] == "exigencia")
            from . import fluxo
            fl = um(con, "SELECT * FROM fluxo WHERE procedimento_id = ?", pid)
            _tarefa(con, pid, "digitalizar", f"Escanear e conferir o ato de {proc['numero_juridico']} (etapa 6)", "escrevente",
                    ativa=ativo and ato["situacao"] == "selado" and fluxo.aplica(proc) and not (fl and fl["digitalizacao_em"]))
            etapa6 = (not fluxo.aplica(proc)) or (fl and fl["digitalizacao_em"]) or not fluxo.obrigatorio(con)
            _tarefa(con, pid, "avisar", f"Avisar o cliente: serviço pronto {proc['numero_juridico']} (etapa 7)", "atendente",
                    ativa=ativo and ato["situacao"] == "selado" and bool(etapa6) and fluxo.aplica(proc) and not (fl and fl["pronto_em"]) and not proc["entrega_em"])
            _tarefa(con, pid, "entregar", f"Entregar documento de {proc['numero_juridico']}", "atendente",
                    ativa=ativo and ato["situacao"] == "selado" and not proc["entrega_em"] and (not fluxo.aplica(proc) or bool(fl and fl["pronto_em"]) or not fluxo.obrigatorio(con)))
            for pr in todos(con, "SELECT * FROM prazos WHERE procedimento_id = ?", pid):
                _tarefa(con, pid, f"prazo:{pr['chave']}", f"Prazo vencido: {pr['tipo']} ({proc['numero_juridico']}) – decidir", "oficial", pr["fim"],
                        ativa=situacao_prazo(pr) == "vencido" and ativo)


# ------------------------------------------------------------------ exigências, rodadas e entrega

def formular_exigencia(con, usuario, proc_id: int, item: str, fundamento: str, justificativa: str = "", prazo_ate: str = "", ip: str = "") -> int:
    proc = um(con, "SELECT * FROM procedimentos WHERE id = ?", proc_id)
    if not proc:
        raise ErroProc("Procedimento não encontrado")
    ato = um(con, "SELECT situacao FROM atos WHERE id = ?", proc["ato_id"])
    if ato["situacao"] in ("selado", "cancelado"):
        raise ErroProc("O ato já está formalizado ou cancelado: não cabe exigência.")
    if len(item.strip()) < 5 or len(fundamento.strip()) < 5:
        raise ErroProc("Descreva a exigência e o seu fundamento legal.")
    if proc["rodada"] > 1 and len(justificativa.strip()) < 10:
        raise ErroProc("Exigência nova em rodada posterior exige justificativa (LRP art. 198).")
    pa = None
    if prazo_ate.strip():
        pa = v.ler_data(prazo_ate)
        if not pa or pa < date.today():
            raise ErroProc("Prazo da exigência inválido ou no passado.")
    with transacao(con):
        cur = con.execute("INSERT INTO exigencias(procedimento_id, rodada, item, fundamento, justificativa, prazo_ate, formulada_por, formulada_em)"
                          " VALUES (?,?,?,?,?,?,?,?)", (proc_id, proc["rodada"], item.strip(), fundamento.strip(), justificativa.strip(),
                                                        pa.isoformat() if pa else None, usuario["id"], agora()))
        if pa:
            _prazo(con, proc_id, f"exigencia:{cur.lastrowid}", f"Cumprimento da exigência #{cur.lastrowid}", "Prazo informado pelo escrevente", date.today(), pa, "data informada")
        evento(con, proc_id, usuario, "exigencia", f"Rodada {proc['rodada']}: {item.strip()[:120]}")
        auditoria.registrar(con, "procedimento.exigencia", usuario, "procedimento", proc_id, {"exigencia": cur.lastrowid, "rodada": proc["rodada"]}, ip)
    sincronizar(con)
    return cur.lastrowid


def resolver_exigencia(con, usuario, exig_id: int, situacao: str, obs: str = "", ip: str = "") -> None:
    ex = um(con, "SELECT * FROM exigencias WHERE id = ?", exig_id)
    if not ex or ex["situacao"] != "aberta":
        raise ErroProc("Exigência não encontrada ou já resolvida.")
    if situacao not in ("cumprida", "superada", "nao_atendida"):
        raise ErroProc("Situação inválida.")
    if situacao != "cumprida" and len(obs.strip()) < 10:
        raise ErroProc("Informe o motivo (mínimo de 10 caracteres).")
    with transacao(con):
        con.execute("UPDATE exigencias SET situacao = ?, observacao = ?, resolvida_por = ?, resolvida_em = ? WHERE id = ?",
                    (situacao, obs.strip(), usuario["id"], agora(), exig_id))
        con.execute("UPDATE prazos SET cumprido_em = ?, cumprido_por = ? WHERE procedimento_id = ? AND chave = ? AND cumprido_em IS NULL",
                    (agora(), usuario["id"], ex["procedimento_id"], f"exigencia:{exig_id}"))
        evento(con, ex["procedimento_id"], usuario, f"exigencia_{situacao}", f"#{exig_id} {obs.strip()[:120]}")
        auditoria.registrar(con, "procedimento.exigencia_resolver", usuario, "procedimento", ex["procedimento_id"], {"exigencia": exig_id, "situacao": situacao}, ip)
    sincronizar(con)


def reingressar(con, usuario, proc_id: int, ip: str = "") -> int:
    proc = um(con, "SELECT * FROM procedimentos WHERE id = ?", proc_id)
    if not proc:
        raise ErroProc("Procedimento não encontrado")
    if not um(con, "SELECT 1 FROM exigencias WHERE procedimento_id = ? AND rodada = ?", proc_id, proc["rodada"]):
        raise ErroProc("Não há exigência na rodada atual: não há o que reingressar.")
    if um(con, "SELECT 1 FROM exigencias WHERE procedimento_id = ? AND rodada = ? AND situacao = 'aberta'", proc_id, proc["rodada"]):
        raise ErroProc("Resolva (cumprida, superada ou não atendida) as exigências abertas antes do reingresso.")
    with transacao(con):
        con.execute("UPDATE procedimentos SET rodada = rodada + 1 WHERE id = ?", (proc_id,))
        evento(con, proc_id, usuario, "reingresso", f"Nova rodada de qualificação: {proc['rodada'] + 1} (a anterior é preservada)")
        auditoria.registrar(con, "procedimento.reingresso", usuario, "procedimento", proc_id, {"rodada": proc["rodada"] + 1}, ip)
    return proc["rodada"] + 1


def registrar_entrega(con, usuario, proc_id: int, nome: str, documento: str, ip: str = "", forma: str = "retirada") -> None:
    proc = um(con, "SELECT * FROM procedimentos WHERE id = ?", proc_id)
    ato = um(con, "SELECT * FROM atos WHERE id = ?", proc["ato_id"]) if proc else None
    if not proc or ato["situacao"] != "selado":
        raise ErroProc("O documento só fica disponível depois que o ato é formalizado e selado.")
    if proc["entrega_em"]:
        raise ErroProc("Entrega já registrada.")
    e = eixos(con, proc, ato)
    if e["financeiro"] not in ("quitada", "gratuita"):
        raise ErroProc("Há saldo financeiro em aberto: quite antes de entregar.")
    from . import fluxo
    try:
        fluxo.exigir_para_entrega(con, proc)
    except fluxo.ErroEtapa as ex:
        raise ErroProc(str(ex)) from ex
    if forma not in ("retirada", "envio"):
        raise ErroProc("Informe se o documento foi retirado ou enviado.")
    if len(nome.strip()) < 3 or len(v.so_digitos(documento)) < 5 and len(documento.strip()) < 5:
        raise ErroProc("Informe o nome e o documento de identificação de quem retira.")
    with transacao(con):
        con.execute("UPDATE procedimentos SET entrega_em = ?, entregue_nome = ?, entregue_documento = ?, entregue_por = ? WHERE id = ?",
                    (agora(), nome.strip()[:120], documento.strip()[:40], usuario["id"], proc_id))
        con.execute("UPDATE prazos SET cumprido_em = ?, cumprido_por = ? WHERE procedimento_id = ? AND chave = 'retirada'", (agora(), usuario["id"], proc_id))
        fluxo.garantir(con, proc_id)
        con.execute("UPDATE fluxo SET entrega_forma = ? WHERE procedimento_id = ?", (forma, proc_id))
        evento(con, proc_id, usuario, "entregue", f"{'Retirado' if forma == 'retirada' else 'Enviado a'} {nome.strip()[:60]}")
        auditoria.registrar(con, "procedimento.entrega", usuario, "procedimento", proc_id, {"retirou": nome.strip()}, ip)
    sincronizar(con)


def cumprir_prazo(con, usuario, prazo_id: int, ip: str = "") -> None:
    pr = um(con, "SELECT * FROM prazos WHERE id = ?", prazo_id)
    if not pr or pr["cumprido_em"]:
        raise ErroProc("Prazo não encontrado ou já cumprido.")
    with transacao(con):
        con.execute("UPDATE prazos SET cumprido_em = ?, cumprido_por = ? WHERE id = ?", (agora(), usuario["id"], prazo_id))
        evento(con, pr["procedimento_id"], usuario, "prazo_cumprido", pr["tipo"])
        auditoria.registrar(con, "procedimento.prazo_cumprido", usuario, "prazo", prazo_id, {}, ip)
    sincronizar(con)


def tarefas_do_usuario(con, usuario, todas: bool = False):
    papel = PERFIL_PAPEL.get(usuario["perfil"])
    sql = ("SELECT t.*, p.numero_juridico, p.tipo, p.atribuicao, p.id AS proc FROM tarefas t JOIN procedimentos p ON p.id = t.procedimento_id"
           " WHERE t.situacao = 'aberta'")
    args: list = []
    if not todas and usuario["perfil"] not in ("oficial", "admin"):
        sql += " AND (t.papel = ? OR t.pessoa_id = ?)"
        args += [papel or "-", usuario["id"]]
    sql += " ORDER BY (t.vencimento IS NULL), t.vencimento, CASE p.atribuicao WHEN 'ri' THEN p.id ELSE 1e9 END, t.id"
    return todos_(con, sql, args)


def todos_(con, sql, args):
    return con.execute(sql, args).fetchall()


# ------------------------------------------------------------------ ondas 1 e 2: encerramento, distribuição, aviso e fluxos

CAUSAS_ENCERRAMENTO = {"desistencia": "Desistência do apresentante", "sem_eficacia": "Prenotação sem eficácia (omissão do interessado)",
                       "devolvido": "Título devolvido", "outro": "Outro motivo fundamentado"}


def encerrar(con, usuario, proc_id: int, causa: str, texto: str, ip: str = "") -> None:
    proc = um(con, "SELECT * FROM procedimentos WHERE id = ?", proc_id)
    if not proc or proc["encerramento"]:
        raise ErroProc("Procedimento não encontrado ou já encerrado.")
    if causa not in CAUSAS_ENCERRAMENTO:
        raise ErroProc("Causa inválida.")
    if len(texto.strip()) < 15:
        raise ErroProc("Registre a causa do encerramento (mínimo de 15 caracteres): o prazo não cancela nada sozinho, a decisão é do oficial.")
    ato = um(con, "SELECT situacao FROM atos WHERE id = ?", proc["ato_id"])
    if ato["situacao"] == "selado" and causa != "outro":
        raise ErroProc("Ato já formalizado: não há desistência nem cessação de eficácia.")
    with transacao(con):
        con.execute("UPDATE procedimentos SET encerramento = ?, encerramento_causa = ?, encerrado_em = ? WHERE id = ?", (causa, texto.strip(), agora(), proc_id))
        evento(con, proc_id, usuario, "encerrado", f"{CAUSAS_ENCERRAMENTO[causa]}: {texto.strip()[:150]}")
        auditoria.registrar(con, "procedimento.encerrar", usuario, "procedimento", proc_id, {"causa": causa}, ip)
    sincronizar(con)


def atribuir_tarefa(con, usuario, tarefa_id: int, pessoa_id: int | None, ip: str = "") -> None:
    t = um(con, "SELECT * FROM tarefas WHERE id = ?", tarefa_id)
    if not t:
        raise ErroProc("Tarefa não encontrada.")
    if pessoa_id and not um(con, "SELECT 1 FROM usuarios WHERE id = ? AND ativo = 1", pessoa_id):
        raise ErroProc("Usuário inválido.")
    con.execute("UPDATE tarefas SET pessoa_id = ? WHERE id = ?", (pessoa_id, tarefa_id))
    evento(con, t["procedimento_id"], usuario, "tarefa_atribuida", f"{t['titulo'][:80]} → usuário {pessoa_id or 'fila do papel'}")
    auditoria.registrar(con, "tarefa.atribuir", usuario, "tarefa", tarefa_id, {"pessoa": pessoa_id}, ip)


def avisar_cliente(con, usuario, proc_id: int, canal: str, ip: str = "") -> None:
    proc = um(con, "SELECT * FROM procedimentos WHERE id = ?", proc_id)
    ato = um(con, "SELECT situacao FROM atos WHERE id = ?", proc["ato_id"]) if proc else None
    if not proc or ato["situacao"] != "selado":
        raise ErroProc("O aviso só vale para documento pronto para retirada.")
    ped = um(con, "SELECT pe.nome, pe.email, pe.telefone FROM protocolos p JOIN pessoas pe ON pe.id = p.apresentante_id WHERE p.id = ?", proc["pedido_id"])
    if canal not in ("e-mail", "telefone", "mensagem", "balcao"):
        raise ErroProc("Canal inválido.")
    if canal in ("e-mail", "mensagem") and not (ped and (ped["email"] or ped["telefone"])):
        raise ErroProc("Sem contato do apresentante para este canal.")
    con.execute("UPDATE procedimentos SET avisado_em = ?, avisado_canal = ? WHERE id = ?", (agora(), canal, proc_id))
    evento(con, proc_id, usuario, "cliente_avisado", f"Canal: {canal} (registro; o envio automático depende de integração de e-mail/mensagem)")
    auditoria.registrar(con, "procedimento.aviso", usuario, "procedimento", proc_id, {"canal": canal}, ip)


FLUXO_PADRAO = ["elaboracao", "exigencia", "duvida", "conferencia", "financeiro", "selos", "formalizado", "entregue"]
FASES_OBRIGATORIAS = {"elaboracao", "formalizado", "entregue"}


def fluxo_da(con, atribuicao: str) -> list[str]:
    import json as _j
    cfg = um(con, "SELECT texto FROM modelos_minuta WHERE nome = ?", f"__fluxo__{atribuicao}")
    if cfg:
        try:
            return [f for f in FLUXO_PADRAO if f in set(_j.loads(cfg["texto"]))]
        except ValueError:
            pass
    return FLUXO_PADRAO


def salvar_fluxo(con, usuario, atribuicao: str, fases: list[str]) -> None:
    import json as _j
    fases = [f for f in FLUXO_PADRAO if f in set(fases) | FASES_OBRIGATORIAS]
    con.execute("INSERT INTO modelos_minuta(nome, atribuicao, tipo_ato, texto) VALUES (?,?,?,?) ON CONFLICT(nome) DO UPDATE SET texto = excluded.texto",
                (f"__fluxo__{atribuicao}", atribuicao, "", _j.dumps(fases)))
    auditoria.registrar(con, "admin.fluxo", usuario, "fluxo", atribuicao, {"fases": fases})

