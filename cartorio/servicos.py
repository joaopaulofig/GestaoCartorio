"""Regras de fluxo dos protocolos e atos: passo a passo → conferência → cobrança → pagamento → selo."""
from __future__ import annotations

import json
import re
from datetime import date

from . import auditoria, caixa, catalogo, competencias, emolumentos, integracoes, numeracao, preenchimento, selos, vinculos
from .integracoes import siex
from . import validacao as v
from .catalogo.base import ativo, validar_etapa, validar_tudo
from .db import agora, proximo_numero, todos, transacao, um

SITUACOES_ATO = {
    "rascunho": "Em elaboração",
    "aguardando_conferencia": "Aguardando conferência",
    "aguardando_pagamento": "Aguardando pagamento",
    "pronto_para_selar": "Pronto para selar",
    "selado": "Concluído e selado",
    "cancelado": "Cancelado",
}

FOLHAS_POR_LIVRO = 300  # DEC-012: piloto com 300 folhas por volume (configuração, não imposição normativa)


class ErroFluxo(ValueError):
    pass


def serventia(con):
    return um(con, "SELECT * FROM serventia WHERE id = 1")


def evento(con, ato_id: int, usuario, ev: str, detalhes: str = "") -> None:
    con.execute("INSERT INTO ato_eventos(ato_id, quando, usuario_id, evento, detalhes) VALUES (?,?,?,?,?)",
                (ato_id, agora(), usuario["id"] if usuario else None, ev, detalhes))


def ler_ato(con, ato_id: int):
    a = um(con, "SELECT * FROM atos WHERE id = ?", ato_id)
    if not a:
        raise ErroFluxo("Ato não encontrado")
    return a


def dados_de(ato) -> dict:
    return json.loads(ato["dados"] or "{}")


def checklist_de(ato) -> dict:
    return json.loads(ato["checklist"] or "{}")


# ------------------------------------------------------------------ protocolos

def abrir_protocolo(con, usuario, atribuicao: str, apresentante_id: int | None, descricao: str, ip: str = "") -> int:
    if atribuicao not in catalogo.ATRIBUICOES:
        raise ErroFluxo("Atribuição inválida")
    if not competencias.ativa(serventia(con), atribuicao):
        raise ErroFluxo("Esta competência não está habilitada nesta serventia")
    with transacao(con):
        ano = date.today().year
        seq = proximo_numero(con, f"PROTOCOLO-{ano}")
        numero = f"{ano}/{seq:06d}"
        cur = con.execute("INSERT INTO protocolos(numero, atribuicao, apresentante_id, descricao, criado_em, criado_por) VALUES (?,?,?,?,?,?)",
                          (numero, atribuicao, apresentante_id, descricao.strip(), agora(), usuario["id"]))
        pid = cur.lastrowid
        auditoria.registrar(con, "protocolo.abrir", usuario, "protocolo", pid, {"numero": numero, "atribuicao": atribuicao}, ip)
    return pid


def atualizar_protocolo(con, protocolo_id: int) -> None:
    atos = todos(con, "SELECT situacao FROM atos WHERE protocolo_id = ?", protocolo_id)
    from . import fluxo
    if atos and all(a["situacao"] in ("selado", "cancelado") for a in atos) and caixa.saldo_protocolo(con, protocolo_id)["aberto"] == 0 \
            and not fluxo.protocolo_travado(con, protocolo_id):
        con.execute("UPDATE protocolos SET situacao = 'concluido', concluido_em = COALESCE(concluido_em, ?) WHERE id = ?", (agora(), protocolo_id))
    else:
        con.execute("UPDATE protocolos SET situacao = 'aberto', concluido_em = NULL WHERE id = ? AND situacao = 'concluido'", (protocolo_id,))


# ------------------------------------------------------------------ atos

def criar_ato(con, usuario, protocolo_id: int, codigo: str, ip: str = "") -> int:
    t = catalogo.tipo(codigo)
    p = um(con, "SELECT * FROM protocolos WHERE id = ?", protocolo_id)
    if not t or not p:
        raise ErroFluxo("Tipo de ato ou protocolo inválido")
    if codigo in catalogo.TIPOS_BALCAO:
        raise ErroFluxo("Firmas e autenticações são feitas no Balcão de firmas e autenticações")
    if p["situacao"] == "cancelado":
        raise ErroFluxo("Protocolo cancelado")
    if not competencias.ativa(serventia(con), t.atribuicao):
        raise ErroFluxo("Esta competência não está habilitada nesta serventia")
    if t.atribuicao != p["atribuicao"]:
        raise ErroFluxo("O ato precisa ser da mesma atribuição do protocolo")
    with transacao(con):
        gratuito = 1 if t.gratuito_por_lei else 0
        cur = con.execute("INSERT INTO atos(protocolo_id, atribuicao, tipo, versao_catalogo, criado_em, criado_por, gratuito, fundamento_gratuidade)"
                          " VALUES (?,?,?,?,?,?,?,?)",
                          (protocolo_id, t.atribuicao, codigo, catalogo.VERSAO_CATALOGO, agora(), usuario["id"], gratuito, t.gratuito_por_lei))
        aid = cur.lastrowid
        evento(con, aid, usuario, "criado", t.nome)
        dados_iniciais = {}
        preenchimento.completar(con, protocolo_id, t, dados_iniciais, aid)  # o que já consta do protocolo, do cadastro e dos outros atos
        vinculos.herdar(con, codigo, dados_iniciais)  # datas e números gerados pelo sistema
        if dados_iniciais:
            con.execute("UPDATE atos SET dados = ? WHERE id = ?", (json.dumps(dados_iniciais, ensure_ascii=False), aid))
        auditoria.registrar(con, "ato.criar", usuario, "ato", aid, {"tipo": codigo, "protocolo": p["numero"]}, ip)
        atualizar_protocolo(con, protocolo_id)
    return aid


def salvar_etapa(con, usuario, ato_id: int, idx: int, form: dict, ip: str = "") -> list[str]:
    ato = ler_ato(con, ato_id)
    t = catalogo.tipo(ato["tipo"])
    if ato["situacao"] != "rascunho":
        raise ErroFluxo("O ato não está em elaboração. Para alterar, devolva-o para correção.")
    if not 0 <= idx < len(t.etapas):
        raise ErroFluxo("Etapa inválida")
    etapa = t.etapas[idx]
    dados = dados_de(ato)
    check = checklist_de(ato)
    sistema = vinculos.automaticos(t.codigo)  # preenchidos pelo sistema: a digitação é ignorada
    for c in etapa.campos:
        if c.nome in sistema:
            continue
        val = v.normalizar(c.tipo, form.get(c.nome))
        dados[c.nome] = val[:5000]
    for r in etapa.requisitos:
        est = form.get(f"req_{r.id}", "")
        obs = (form.get(f"obs_{r.id}") or "").strip()[:1000]
        if est or obs or r.id in check:
            check[r.id] = {"estado": est, "obs": obs, "por": usuario["login"], "em": agora()}
    preenchimento.completar(con, ato["protocolo_id"], t, dados, ato_id)  # dados informados agora alimentam os campos seguintes
    vinculos.herdar(con, t.codigo, dados)
    erros = validar_etapa(t, idx, dados, check)
    nomes_etapa = {c.nome for c in etapa.campos}
    erros += [m for campo, m in vinculos.erros(con, t.codigo, dados, ato_id) if campo in nomes_etapa]
    with transacao(con):
        nova_etapa = idx + 1 if not erros and idx + 1 > ato["etapa"] else ato["etapa"]
        con.execute("UPDATE atos SET dados = ?, checklist = ?, etapa = ? WHERE id = ?",
                    (json.dumps(dados, ensure_ascii=False), json.dumps(check, ensure_ascii=False), min(nova_etapa, len(t.etapas)), ato_id))
        from . import fluxo
        fluxo.revalidar_minuta(con, usuario, ato, ip)
        evento(con, ato_id, usuario, "etapa_salva", f"{etapa.titulo}: " + ("ok" if not erros else f"{len(erros)} pendência(s)"))
        auditoria.registrar(con, "ato.etapa", usuario, "ato", ato_id, {"etapa": idx, "pendencias": len(erros)}, ip)
    return erros


def pendencias(ato) -> dict[int, list[str]]:
    t = catalogo.tipo(ato["tipo"])
    return validar_tudo(t, dados_de(ato), checklist_de(ato))


def enviar_conferencia(con, usuario, ato_id: int, ip: str = "", via_fluxo: bool = False) -> None:
    ato = ler_ato(con, ato_id)
    if ato["situacao"] != "rascunho":
        raise ErroFluxo("O ato não está em elaboração")
    from . import fluxo
    proc = um(con, "SELECT * FROM procedimentos WHERE ato_id = ?", ato_id)
    if proc and fluxo.obrigatorio(con) and fluxo.aplica(proc):
        if not via_fluxo:
            raise ErroFluxo("Fluxo em 7 etapas: o envio à conferência é feito ao concluir a etapa 4 (minuta, signatários e selos) na tela do fluxo.")
        fluxo.exigir_ate(con, proc, 4)
    p = pendencias(ato)
    if p:
        raise ErroFluxo("Há etapas com pendências: " + "; ".join(sum(p.values(), [])[:5]))
    vinc = [m for _c, m in vinculos.erros(con, ato["tipo"], dados_de(ato), ato_id)]
    if vinc:
        raise ErroFluxo(" ".join(vinc))
    from . import qualificacao
    q = qualificacao.pendencias(con, ato)
    if q:
        raise ErroFluxo(" ".join(q))
    from . import obrigacoes
    ob = obrigacoes.bloqueios(con, ato, "conferencia")
    if ob:
        raise ErroFluxo(" ".join(ob))
    from . import notas
    erros_minuta = notas.erros(con, ato)
    if erros_minuta:
        raise ErroFluxo("Verificação da minuta encontrou erros: " + " ".join(erros_minuta[:6]))
    from . import certidoes
    d_cert, erros_cert = certidoes.completar(con, ato, dados_de(ato))
    if erros_cert:
        raise ErroFluxo(" ".join(erros_cert))
    _exigir_partes(ato, d_cert)
    with transacao(con):
        con.execute("UPDATE atos SET dados = ? WHERE id = ?", (json.dumps(d_cert, ensure_ascii=False), ato_id))
        con.execute("UPDATE atos SET situacao = 'aguardando_conferencia' WHERE id = ?", (ato_id,))
        evento(con, ato_id, usuario, "enviado_conferencia")
        auditoria.registrar(con, "ato.enviar_conferencia", usuario, "ato", ato_id, None, ip)


def _exigir_partes(ato, d: dict) -> None:
    """Aponta antes do pagamento a falta da tag <partes>, que faria o SIEX recusar o selo."""
    t = catalogo.tipo(ato["tipo"])
    if not (t.exige_selo and t.partes and t.servicos) or ato["tipo"] in catalogo.TIPOS_BALCAO:
        return
    exige = any(siex._em(l["servico"], siex.EXIGE["partes"]) for l in t.servicos(d))
    if exige and not any(siex._docs(str(d.get(c) or "")) for c in t.partes):
        rotulos = [c.rotulo for e in t.etapas for c in e.campos if c.nome in t.partes]
        raise ErroFluxo("Informe o CPF/CNPJ das partes (exigido no selo): " + "; ".join(rotulos))


def devolver(con, usuario, ato_id: int, motivo: str, ip: str = "") -> None:
    ato = ler_ato(con, ato_id)
    if ato["situacao"] not in ("aguardando_conferencia", "aguardando_pagamento", "pronto_para_selar"):
        raise ErroFluxo("Este ato não pode ser devolvido")
    if ato["tipo"] in catalogo.TIPOS_BALCAO:
        raise ErroFluxo("Serviço do balcão: retire-o no atendimento (antes do encerramento) ou cancele o ato")
    if len(motivo.strip()) < 5:
        raise ErroFluxo("Informe o motivo da devolução")
    with transacao(con):
        cob = um(con, "SELECT * FROM cobrancas WHERE ato_id = ? AND situacao IN ('pendente','paga')", ato_id)
        if cob:
            if caixa.pago_da_cobranca(con, cob["id"]) > 0:
                raise ErroFluxo("Já há pagamento para este ato. Estorne no caixa antes de devolver, ou cancele o ato.")
            con.execute("UPDATE cobrancas SET situacao = 'cancelada' WHERE id = ?", (cob["id"],))
        con.execute("UPDATE atos SET situacao = 'rascunho', conferido_por = NULL, conferido_em = NULL WHERE id = ?", (ato_id,))
        con.execute("UPDATE fluxo SET etapa4_em = NULL WHERE procedimento_id IN (SELECT id FROM procedimentos WHERE ato_id = ?)", (ato_id,))  # a etapa 4 é refeita
        evento(con, ato_id, usuario, "devolvido", motivo.strip())
        auditoria.registrar(con, "ato.devolver", usuario, "ato", ato_id, {"motivo": motivo.strip()}, ip)


def dados_objeto(con, ato, d: dict) -> dict:
    """Dados do ato acrescidos do nº do protocolo e da data, para montar o objeto do selo."""
    p = um(con, "SELECT numero FROM protocolos WHERE id = ?", ato["protocolo_id"])
    return {**d, "protocolo_numero": p["numero"] if p else "", "data_hoje": date.today().strftime("%d/%m/%Y"),
            "numero_ato": ato["numero_ato"] or d.get("numero_ato", "")}


def ato_de_origem(con, t, d: dict, campo_tipo: tuple[str, str] | None):
    """Ato anterior cujo selo é atualizado ou referenciado (prenotação, apontamento de protesto)."""
    if not campo_tipo:
        return None
    tipo_origem, campo = campo_tipo
    numero = str(d.get(campo) or "").strip()
    if not numero:
        return None
    return um(con, "SELECT * FROM atos WHERE tipo = ? AND numero_ato = ? AND situacao = 'selado' ORDER BY id DESC LIMIT 1", tipo_origem, numero)


def opcoes_de(ato) -> dict:
    try:
        return json.loads(ato["opcoes_cobranca"] or "{}")
    except (ValueError, TypeError):
        return {}


def _postergados(con, t, d: dict) -> list[dict]:
    """Protesto (CN TJRN, art. 615-B; Prov. CNJ 86/2019): emolumentos do apontamento cobrados no pagamento, desistência ou cancelamento."""
    if not t.atualiza or t.atualiza[2] not in (21, 22, 24):
        return []
    origem = ato_de_origem(con, t, d, t.atualiza[:2])
    if not origem or origem["postergado_quitado_por"] or not origem["memoria"]:
        return []
    mem = json.loads(origem["memoria"])
    if not mem.get("postergado"):
        return []
    return [{**l, "origem_selo": origem["id"], "rotulo": f"Postergado do apontamento nº {origem['numero_ato']}: {l.get('rotulo') or l['servico']}"}
            for l in mem["lancamentos"]]


def calcular(con, ato, gratuito: bool | None = None, opcoes: dict | None = None) -> dict:
    """Memória de cálculo pela tabela de custas do TJRN, com o ISS do município da serventia."""
    t = catalogo.tipo(ato["tipo"])
    d = dados_de(ato)
    serv = serventia(con)
    op = opcoes if opcoes is not None else opcoes_de(ato)
    gratis = bool(ato["gratuito"] if gratuito is None else gratuito)
    lista = t.servicos(d) if t.servicos else []
    lista += _postergados(con, t, d)
    if d.get("_pren_embutida"):  # a prenotação gerada na etapa 1 é o primeiro selo e serve de referência (SIEX) aos atos do protocolo
        from .catalogo.base import S
        lista = [{**x, "ref_primeiro": True} for x in lista]
        lista.insert(0, S("2600103", status=1, rotulo="Prenotação / exame / qualificação / cálculo (Livro 1)"))
    memoria = emolumentos.calcular(con, serv["iss_percentual"], lista, gratis, op.get("redutor") or None, float(op.get("cortesia_pct") or 0),
                                   op.get("extra") or {}, op.get("adicionais") or [], postergado=d.get("postergar") == "Sim")
    return memoria


def conferir(con, usuario, ato_id: int, motivo_isencao: int | str | None = None, fundamento: str = "", ip: str = "",
             opcoes: dict | None = None) -> None:
    """Conferência final: confirma os requisitos e gera a cobrança discriminada (CN TJRN, arts. 99 a 109)."""
    ato = ler_ato(con, ato_id)
    t = catalogo.tipo(ato["tipo"])
    serv = serventia(con)
    if ato["situacao"] != "aguardando_conferencia":
        raise ErroFluxo("O ato não está aguardando conferência")
    if serv["exigir_dupla_conferencia"] and ato["criado_por"] == usuario["id"]:
        raise ErroFluxo("Esta serventia exige que a conferência seja feita por outra pessoa (segregação de funções)")
    _checar_segregacao(con, usuario, ato, "conferir")
    if not serv["iss_configurado"]:
        raise ErroFluxo("Informe a alíquota do ISS do município em Administração → Serventia antes de cobrar (o ISS incide sobre os emolumentos)")
    p = pendencias(ato)
    if p:
        raise ErroFluxo("Há pendências no passo a passo; devolva o ato para correção")
    op = dict(opcoes or {})
    if op.get("redutor"):
        op["redutor"] = int(op["redutor"])
        if op["redutor"] not in emolumentos.REDUTORES:
            raise ErroFluxo("Redutor tributário inválido")
        if len((op.get("redutor_fundamento") or "").strip()) < 5:
            raise ErroFluxo("Informe o documento que comprova o redutor tributário (ex.: contrato do PMCMV, declaração de ME/EPP)")
    cortesia = float(op.get("cortesia_pct") or 0)
    if not 0 <= cortesia <= 100:
        raise ErroFluxo("Cortesia deve estar entre 0% e 100% dos emolumentos")
    op["cortesia_pct"] = cortesia
    gratuito = bool(ato["gratuito"])
    fund = ato["fundamento_gratuidade"]
    motivo = t.motivo_isencao_lei if gratuito and t.motivo_isencao_lei else None
    if motivo_isencao:
        motivo = int(motivo_isencao)
        if motivo not in emolumentos.MOTIVOS_ISENCAO or motivo not in (catalogo.base.MOTIVOS_GERAIS + list(t.gratuidades)):
            raise ErroFluxo("Motivo de isenção não admitido para este ato")
        if len(fundamento.strip()) < 10:
            raise ErroFluxo("Isenção exige fundamento e indicação do documento comprobatório (não basta valor zero)")
        gratuito, fund = True, f"{emolumentos.MOTIVOS_ISENCAO[motivo]} – {fundamento.strip()}"
    try:
        memoria = calcular(con, ato, gratuito, op)
    except ValueError as e:
        raise ErroFluxo(str(e)) from e
    with transacao(con):
        con.execute("UPDATE atos SET conferido_por = ?, conferido_em = ?, gratuito = ?, fundamento_gratuidade = ?, valor_total = ?, memoria = ?,"
                    " motivo_isencao = ?, opcoes_cobranca = ? WHERE id = ?",
                    (usuario["id"], agora(), int(gratuito), fund, memoria["total"], emolumentos.memoria_json(memoria), motivo,
                     json.dumps(op, ensure_ascii=False), ato_id))
        if memoria["total"] > 0:
            con.execute("INSERT INTO cobrancas(protocolo_id, ato_id, descricao, valor, memoria, criado_em, criado_por) VALUES (?,?,?,?,?,?,?)",
                        (ato["protocolo_id"], ato_id, f"{t.nome} – serviços {memoria['descricao']}", memoria["total"],
                         emolumentos.memoria_json(memoria), agora(), usuario["id"]))
            nova = "aguardando_pagamento"
        else:
            nova = "pronto_para_selar"
        con.execute("UPDATE atos SET situacao = ? WHERE id = ?", (nova, ato_id))
        detalhe = f"Total {v.reais(memoria['total'])}" + (f" – isento: {fund}" if gratuito else "")
        if memoria["postergado"]:
            detalhe += f" – emolumentos postergados ({v.reais(memoria['total_devido'])}), CN TJRN art. 615-B"
        evento(con, ato_id, usuario, "conferido", detalhe)
        auditoria.registrar(con, "ato.conferir", usuario, "ato", ato_id, {"total": memoria["total"], "gratuito": gratuito, "tabela": memoria["versao"],
                                                                         "redutor": op.get("redutor"), "cortesia": cortesia}, ip)
        atualizar_protocolo(con, ato["protocolo_id"])


def sincronizar_pagamentos(con, protocolo_id: int) -> None:
    """Após pagamento/estorno, move atos entre 'aguardando pagamento' e 'pronto para selar'."""
    for a in todos(con, "SELECT * FROM atos WHERE protocolo_id = ? AND situacao IN ('aguardando_pagamento','pronto_para_selar')", protocolo_id):
        if a["gratuito"] or a["valor_total"] == 0:
            continue
        cob = um(con, "SELECT * FROM cobrancas WHERE ato_id = ? AND situacao IN ('pendente','paga')", a["id"])
        pago = cob and cob["situacao"] == "paga"
        nova = "pronto_para_selar" if pago else "aguardando_pagamento"
        if nova != a["situacao"]:
            con.execute("UPDATE atos SET situacao = ? WHERE id = ?", (nova, a["id"]))
            evento(con, a["id"], None, "pagamento_confirmado" if pago else "pagamento_estornado")
    atualizar_protocolo(con, protocolo_id)


def _numerar(con, t, ato, d: dict) -> tuple[str, str, str]:
    if not t.livro:
        return "", "", ""
    if t.livro == "RI-LIVRO2":
        # R e AV em sequência única por matrícula (LRP art. 232; RULE-RI-011)
        mat = um(con, "SELECT * FROM matriculas WHERE numero = ?", int(d.get("matricula") or 0))
        if not mat:
            raise ErroFluxo(f"Matrícula {d.get('matricula')} não cadastrada. Abra a matrícula ou importe-a do acervo antes de registrar.")
        seq = numeracao.proxima_sequencia_matricula(con, mat["id"])
        return "2", str(mat["numero"]), str(seq)
    n = proximo_numero(con, t.livro)
    volume = (n - 1) // FOLHAS_POR_LIVRO + 1
    folha = (n - 1) % FOLHAS_POR_LIVRO + 1
    return str(volume), str(folha), str(n)


ORIGEM_POR_VALOR = {"Balcão": 1, "Correio": 1, "Site": 2, "Eletrônico (SAEC/ONR)": 3, "Central eletrônica": 3, "CRC": 3, "Distribuidor": 4}


def _dividir(con, serv, memoria: dict, lanc: dict) -> list[dict]:
    """Um selo por ato: quando o serviço não admite quantidade maior que 1 (Tabela 23 do manual SIEX), cada unidade tem seu selo."""
    if lanc.get("origem_selo"):
        return []
    q = lanc["quantidade"]
    qmax = siex.quantidade_admitida(lanc["servico"])
    if q <= qmax:
        return [lanc]
    partes, resto = [], q
    while resto > 0:
        n = min(qmax, resto)
        novo = emolumentos.lancamento(con, memoria["iss_percentual"], lanc["servico"], lanc["conteudo"], n, lanc["variante"], memoria["gratuito"],
                                      lanc["redutor"], memoria["cortesia_pct"], None, lanc["status"], lanc["rotulo"])
        novo["extra"], novo["ref_primeiro"] = lanc.get("extra") or {}, lanc.get("ref_primeiro", False)
        partes.append(novo)
        resto -= n
    return partes


def _carga_selo(con, serv, usuario, t, ato, d: dict, lanc: dict, codigo: str, isento: bool, motivo: int | None, referencia: str,
                adicionais: list[dict]) -> dict:
    prot = um(con, "SELECT * FROM protocolos WHERE id = ?", ato["protocolo_id"])
    dobj = dados_objeto(con, ato, d)
    carga = {"id": codigo, "isento": int(isento), "objeto": catalogo.base.preencher_modelo(t.objeto or t.nome, dobj)[:1000],
             "servidor": usuario["nome"], "visivelinternet": 1}
    if lanc.get("status") is not None:
        carga["status"] = lanc["status"]
    if isento:
        carga["motivoDaIsencao"] = motivo or 8
    if referencia:
        carga["referenteSelo"] = referencia
    if lanc.get("cortesia"):
        carga["cortesia"] = 1
        carga["valorcortesia"] = f"{lanc['cortesia'] / 100:.2f}"
    origem = ORIGEM_POR_VALOR.get(d.get(t.origem_siex, ""), 1) if t.origem_siex else (1 if t.atribuicao == "protesto" else None)
    if origem:
        carga["origem"] = origem
    if t.siex_extra:
        carga.update({k: val for k, val in t.siex_extra(d).items() if val not in (None, "")})
    if ato["gratuito"] and ato["fundamento_gratuidade"]:
        carga["observacao"] = ato["fundamento_gratuidade"][:250]
    hoje = date.today().isoformat()
    if isento:
        lanc = {**lanc, "corrigido": True}
    carga["lancamentos"] = [siex.montar_lancamento(lanc, ato, d, t, prot, hoje)]
    if adicionais:
        carga["lancamentoadicional"] = adicionais
    return carga


def _atualizar_selo_de_origem(con, usuario, t, ato, d: dict) -> list[int]:
    """Retransmite o selo do ato anterior com o novo status (ex.: prenotação em exigência, título protestado/pago/cancelado)."""
    if not t.atualiza:
        return []
    origem = ato_de_origem(con, t, d, t.atualiza[:2])
    if not origem:
        raise ErroFluxo(f"Não encontrei o ato de origem nº {d.get(t.atualiza[1])} ({catalogo.tipo(t.atualiza[0]).nome}) já selado nesta serventia")
    ids = []
    dobj = dados_objeto(con, ato, d)
    for s in todos(con, "SELECT * FROM selos WHERE ato_id = ? AND situacao = 'utilizado' AND lancamentos != '' ORDER BY ordem, id", origem["id"]):
        carga = json.loads(s["lancamentos"])
        carga["status"] = t.atualiza[2]
        carga["objeto"] = catalogo.base.preencher_modelo(t.objeto or t.nome, dobj)[:1000]
        if t.siex_extra:
            carga.update({k: val for k, val in t.siex_extra(d).items() if val not in (None, "")})
        carga["servidor"] = usuario["nome"]
        con.execute("UPDATE selos SET lancamentos = ?, objeto = ?, status_siex = ?, transmissao = 'pendente' WHERE id = ?",
                    (json.dumps(carga, ensure_ascii=False), carga["objeto"], carga["status"], s["id"]))
        ids.append(s["id"])
    if _postergados(con, t, d):
        con.execute("UPDATE atos SET postergado_quitado_por = ? WHERE id = ?", (ato["id"], origem["id"]))
    evento(con, origem["id"], usuario, "selo_atualizado", f"Status {t.atualiza[2]} – {siex.STATUS.get(t.atualiza[2], '')} pelo ato {t.nome}")
    return ids


def transmitir_selos(con, usuario, selo_ids: list[int]) -> dict:
    """Envia ao SIEX fora da transação de selagem (a rede não pode travar o banco)."""
    if not selo_ids:
        return {"ok": 0, "erro": 0, "simulado": 0, "mensagens": []}
    with transacao(con):
        return siex.transmitir(con, serventia(con), selo_ids, usuario["id"] if usuario else None)


def _checar_segregacao(con, usuario, ato, etapa: str) -> None:
    """Parâmetro opcional (Admin › Parâmetros): impede que a mesma pessoa redija e confira, ou confira e sele, o mesmo ato."""
    from . import qualificacao
    modo = qualificacao.parametro(con, "par_segregacao_funcoes")
    if modo == "desligada" or not usuario or ato["tipo"] in catalogo.TIPOS_BALCAO:
        return
    if etapa == "conferir" and ato["criado_por"] == usuario["id"]:
        raise ErroFluxo("Segregação de funções ativa: quem redigiu o ato não pode conferi-lo. Peça a outro usuário.")
    if etapa == "selar" and modo == "total" and ato["conferido_por"] == usuario["id"]:
        raise ErroFluxo("Segregação de funções ativa: quem conferiu o ato não pode selá-lo. Peça a outro usuário.")


def selar(con, usuario, ato_id: int, ip: str = "", antes_do_pagamento: bool = False, leitura_confirmada: bool = False) -> list[str]:
    """Utiliza os selos (um por serviço), numera o ato, transmite ao SIEX e enfileira as centrais (CN TJRN, arts. 110 a 121-N).

    antes_do_pagamento: só para os serviços do balcão de firmas e autenticações, em que a serventia optou por emitir
    o selo na hora do reconhecimento e cobrar no encerramento do atendimento."""
    ato = ler_ato(con, ato_id)
    t = catalogo.tipo(ato["tipo"])
    if antes_do_pagamento:
        if ato["tipo"] not in catalogo.TIPOS_BALCAO or ato["situacao"] != "aguardando_pagamento":
            raise ErroFluxo("Selo antes do pagamento só para serviços do balcão de firmas e autenticações")
    elif ato["situacao"] != "pronto_para_selar":
        if ato["situacao"] == "aguardando_pagamento":
            raise ErroFluxo("O pagamento ainda não foi confirmado no caixa")
        raise ErroFluxo("O ato não está pronto para selar")
    if not antes_do_pagamento:
        from . import fluxo
        try:
            fluxo.gate_registro(con, ato)
        except fluxo.ErroEtapa as e:
            raise ErroFluxo(str(e)) from e
    if not ato["conferido_por"]:
        raise ErroFluxo("Ato sem conferência registrada")
    from . import bloqueios
    bloq = bloqueios.verificar(con, ato, "selar") if not antes_do_pagamento else []
    if bloq:
        raise ErroFluxo(" ".join(bloq))
    if pendencias(ato):
        raise ErroFluxo("Há pendências no passo a passo")
    d_prev = dados_de(ato)
    vinculos.herdar(con, ato["tipo"], d_prev)
    vinc = [m for _c, m in vinculos.erros(con, ato["tipo"], d_prev, ato_id)]
    if vinc:
        raise ErroFluxo(" ".join(vinc))
    if not ato["gratuito"] and ato["valor_total"] > 0 and not antes_do_pagamento:
        cob = um(con, "SELECT * FROM cobrancas WHERE ato_id = ? AND situacao IN ('pendente','paga')", ato_id)
        if not cob or cob["situacao"] != "paga" or caixa.pago_da_cobranca(con, cob["id"]) < cob["valor"]:
            raise ErroFluxo("Pagamento não confirmado")
    from . import notas as _notas
    if _notas.aplica(t.codigo) and not leitura_confirmada:
        raise ErroFluxo("Confirme que o ato foi lido às partes, que o acharam conforme e assinaram (Código Civil, art. 215, §1º, VI e VII)")
    _checar_segregacao(con, usuario, ato, "selar")
    serv = serventia(con)
    from . import certidoes
    d, erros_cert = certidoes.completar(con, ato, dados_de(ato))
    if erros_cert:
        raise ErroFluxo(" ".join(erros_cert))
    if t.codigo == "PROT-CERT" and any(d.get(k) != dados_de(ato).get(k) for k in ("resultado", "titulos")):
        raise ErroFluxo("Os protestos deste CPF/CNPJ mudaram depois da conferência: devolva o ato e envie à conferência de novo.")
    memoria = json.loads(ato["memoria"]) if ato["memoria"] else calcular(con, ato)
    usados: list[str] = []
    para_transmitir: list[int] = []
    with transacao(con):
        vinculos.herdar(con, t.codigo, d)  # protocolização = data do sistema; dados do título vêm do apontamento
        from . import notas
        if notas.aplica(t.codigo):
            livro, folha, numero = notas.lavrar(con, usuario, ato, d, FOLHAS_POR_LIVRO)
            evento(con, ato_id, usuario, "leitura_assinaturas", "Ato lido às partes, que o acharam conforme e assinaram (CC art. 215, §1º, VI e VII)")
        else:
            livro, folha, numero = _numerar(con, t, ato, d)
        if t.livro == "RI-LIVRO2":
            d["sequencia"] = numero
        d.update({"numero_ato": numero, "livro": livro, "folha": folha})
        con.execute("UPDATE atos SET livro = ?, folha = ?, numero_ato = ?, dados = ? WHERE id = ?",
                    (livro, folha, numero, json.dumps(d, ensure_ascii=False), ato_id))
        ato = ler_ato(con, ato_id)
        if t.exige_selo:
            origem = ato_de_origem(con, t, d, t.referencia)
            ref_externa = ""
            if origem:
                r = um(con, "SELECT codigo FROM selos WHERE ato_id = ? AND situacao = 'utilizado' ORDER BY ordem, id LIMIT 1", origem["id"])
                ref_externa = r["codigo"] if r else ""
            if not ref_externa and t.referencia == ("RI-PREN", "prenotacao"):
                r = um(con, "SELECT codigo FROM selos WHERE protocolo_id = ? AND servico = '2600103' AND situacao = 'utilizado' ORDER BY id LIMIT 1", ato["protocolo_id"])
                ref_externa = r["codigo"] if r else ""
            lancs = [x for l in memoria["lancamentos"] for x in _dividir(con, serv, memoria, l)]
            if not lancs:
                raise ErroFluxo("O ato não tem serviço da tabela de custas para selar")
            reservas = list(todos(con, "SELECT * FROM selos WHERE ato_id = ? AND situacao = 'reservado' ORDER BY ordem, id", ato_id))
            for ordem, l in enumerate(lancs):
                isento = bool(memoria["gratuito"]) or sum(l["tabelado"].values()) == 0
                motivo = ato["motivo_isencao"] or t.motivo_isencao_lei or (8 if isento else None)
                referencia = (usados[0] if usados else "") if l.get("ref_primeiro") else ref_externa
                res = next((r for r in reservas if bool(r["isento"]) == bool(isento)), None)
                if res:  # selo emitido na etapa 4 (minuta): passa a utilizado agora, depois do pagamento
                    reservas.remove(res)
                    con.execute("UPDATE selos SET situacao = 'disponivel', ato_id = NULL, protocolo_id = NULL WHERE id = ?", (res["id"],))
                try:
                    codigo = selos.utilizar(con, isento, ato, usuario["id"], referencia, l["servico"], ordem, preferido=res["codigo"] if res else "")
                except ValueError as e:
                    raise ErroFluxo(str(e)) from e
                carga = _carga_selo(con, serv, usuario, t, ato, d, l, codigo, isento, motivo, referencia,
                                    memoria.get("adicionais") if ordem == 0 else [])
                faltas = siex.validar(carga)
                if faltas:
                    raise ErroFluxo("O selo seria recusado pelo SIEX. " + "; ".join(faltas))
                con.execute("UPDATE selos SET lancamentos = ?, objeto = ?, status_siex = ?, motivo_isencao = ? WHERE codigo = ?",
                            (json.dumps(carga, ensure_ascii=False), carga["objeto"], carga.get("status"), carga.get("motivoDaIsencao"), codigo))
                usados.append(codigo)
                para_transmitir.append(um(con, "SELECT id FROM selos WHERE codigo = ?", codigo)["id"])
        from . import fluxo as _fl
        _fl.liberar_reservas(con, ato_id)  # sobras da reserva voltam ao estoque
        para_transmitir += _atualizar_selo_de_origem(con, usuario, t, ato, d)
        if t.codigo in vinculos.FINAIS:  # título protestado, pago ou retirado: sai do painel de prazos
            ap = vinculos.apontamento(con, d.get("protocolo_titulo"))
            if ap:
                con.execute("UPDATE prazos SET cumprido_em = ?, cumprido_por = ? WHERE chave = 'protesto_3d' AND cumprido_em IS NULL AND procedimento_id IN "
                            "(SELECT id FROM procedimentos WHERE ato_id = ?)", (agora(), usuario["id"], ap["id"]))
        if t.livro == "RI-LIVRO2":
            mat = um(con, "SELECT * FROM matriculas WHERE numero = ?", int(d["matricula"]))
            tipo_l = "AV" if t.codigo == "RI-AV" else "R"
            texto = d.get("texto_averbacao") or d.get("texto_registro") or ""
            # espaços do número e a abertura (sequência prevista na minuta) recebem o número definitivo; citações no corpo ficam
            texto = re.sub(r"\b(R|AV)-(?:_{8}|\{sequencia\})(?=/)|\A(R|AV)-\d+(?=/)", f"{tipo_l}-{numero}", texto)
            con.execute("INSERT INTO matricula_lancamentos(matricula_id, sequencia, tipo, ato_id, texto, data) VALUES (?,?,?,?,?,?)",
                        (mat["id"], int(numero), tipo_l, ato_id, texto, agora()))
            if t.codigo == "RI-REG-CV":
                con.execute("UPDATE matriculas SET proprietarios = ? WHERE id = ?", (f"{d.get('adq_nome')} (CPF {d.get('adq_cpf')})", mat["id"]))
        if t.codigo == "RI-MAT":
            con.execute("INSERT INTO matriculas(numero, descricao_imovel, inscricao_municipal, ccir, car, proprietarios, criado_em) VALUES (?,?,?,?,?,?,?)",
                        (int(numero), d.get("descricao_imovel", ""), d.get("inscricao", ""), d.get("ccir", ""), d.get("car", ""),
                         d.get("proprietarios", ""), agora()))
        for c in t.centrais:
            if ativo(c.quando, d):
                iid = integracoes.enfileirar(con, c.sigla, c.operacao, {"ato": t.codigo, "ato_id": ato_id, "numero": numero, "livro": livro,
                                                                       "folha": folha, "selos": usados, "cns": serv["cns"]},
                                             ato_id=ato_id, protocolo_id=ato["protocolo_id"], prazo=c.prazo)
                integracoes.processar(con, iid)
        if d.get("pld_suspeita") == "Sim":
            iid = integracoes.enfileirar(con, "COAF", "Comunicação de operação suspeita (SISCOAF)", {"ato_id": ato_id, "tipo": t.codigo},
                                         ato_id=ato_id, protocolo_id=ato["protocolo_id"], prazo="24 horas")
            integracoes.processar(con, iid)
        con.execute("UPDATE atos SET situacao = 'selado', concluido_em = ? WHERE id = ?", (agora(), ato_id))
        evento(con, ato_id, usuario, "selado", ", ".join(usados) or "sem selo próprio")
        auditoria.registrar(con, "ato.selar", usuario, "ato", ato_id, {"selos": usados, "livro": livro, "folha": folha, "numero": numero}, ip)
        atualizar_protocolo(con, ato["protocolo_id"])
    if serv["siex_transmissao_automatica"]:
        res = transmitir_selos(con, usuario, para_transmitir)
        if res["erro"]:
            evento_txt = "; ".join(res["mensagens"])[:500]
            with transacao(con):
                evento(con, ato_id, usuario, "siex_pendente", evento_txt)
    return usados


def cancelar(con, usuario, ato_id: int, motivo: str, ip: str = "", motivo_siex: int = 2, retirada_balcao: bool = False) -> None:
    """Cancela o ato. Selos já utilizados são cancelados no SIEX (CN TJRN, art. 121-E): 2 – nulidade do ato, 3 – falha técnica."""
    ato = ler_ato(con, ato_id)
    if ato["situacao"] == "cancelado":
        raise ErroFluxo("Ato já cancelado")
    if ato["situacao"] == "selado" and not retirada_balcao:
        raise ErroFluxo("Ato selado não se cancela: livro, folha e número ficam no acervo. Corrija por averbação, retificação ou ato próprio de "
                        "revogação/cancelamento; se o selo foi emitido por falha técnica, o oficial decide a baixa na tela do selo.")
    if len(motivo.strip()) < 10:
        raise ErroFluxo("Informe o motivo do cancelamento (mínimo de 10 caracteres)")
    if motivo_siex not in selos.MOTIVOS_CANCELAMENTO:
        raise ErroFluxo("Motivo de cancelamento do selo inválido")
    cancelar_no_siex = []
    with transacao(con):
        from . import fluxo as _fl
        _fl.liberar_reservas(con, ato_id)
        if ato["situacao"] == "selado":
            for s in todos(con, "SELECT * FROM selos WHERE ato_id = ? AND situacao = 'utilizado'", ato_id):
                con.execute("UPDATE selos SET situacao = 'cancelado', cancelado_motivo = ? WHERE id = ?", (motivo.strip(), s["id"]))
                cancelar_no_siex.append((s["id"], motivo.strip(), motivo_siex))
        cob = um(con, "SELECT * FROM cobrancas WHERE ato_id = ? AND situacao = 'pendente'", ato_id)
        if cob and caixa.pago_da_cobranca(con, cob["id"]) == 0:
            con.execute("UPDATE cobrancas SET situacao = 'cancelada' WHERE id = ?", (cob["id"],))
        # Cobrança paga permanece: restituição é decisão financeira separada (RULE-FIN-003)
        con.execute("UPDATE atos SET situacao = 'cancelado', cancelado_motivo = ? WHERE id = ?", (motivo.strip(), ato_id))
        evento(con, ato_id, usuario, "cancelado", motivo.strip())
        auditoria.registrar(con, "ato.cancelar", usuario, "ato", ato_id, {"motivo": motivo.strip(), "situacao_anterior": ato["situacao"],
                                                                          "selos": len(cancelar_no_siex)}, ip)
        atualizar_protocolo(con, ato["protocolo_id"])
    if cancelar_no_siex:
        with transacao(con):
            siex.cancelar(con, serventia(con), cancelar_no_siex, usuario["id"])


def feriados_extras(con) -> set[date]:
    """Feriados municipais, pontos facultativos e dias sem expediente cadastrados pela serventia."""
    return {date.fromisoformat(r["data"]) for r in todos(con, "SELECT data FROM feriados")}


def prazos_ri(ato, con=None) -> dict | None:
    """Prazos da prenotação (LRP arts. 9º, §1º, 188 e 205, contados em dias úteis). JUR-001: homologar exceções."""
    if ato["tipo"] != "RI-PREN" or not ato["concluido_em"]:
        return None
    inicio = date.fromisoformat(ato["concluido_em"][:10])
    extras = feriados_extras(con) if con is not None else None
    return {"registro_sem_exigencia": v.somar_dias_uteis(inicio, 5, extras), "registro": v.somar_dias_uteis(inicio, 10, extras), "eficacia": v.somar_dias_uteis(inicio, 20, extras)}
