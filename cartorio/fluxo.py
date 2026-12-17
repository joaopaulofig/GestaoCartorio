"""Fluxo único em 7 etapas numeradas, igual para todas as competências (pedido de João, 2026-12-06).

1 Prenotação/protocolo e orçamento · 2 Qualificação (e contraditório no RI) · 3 Exame (check-lists) · 4 Minuta, signatários e selos ·
5 Pagamento e registro · 6 Digitalização e conferência do espaço · 7 Aviso de serviço pronto e entrega.

Não recria os motores: o passo a passo do ato é a etapa 2, o check-list de qualificação é a etapa 3, a minuta usa o acervo, o pagamento e o
selo usam o caixa e `servicos.selar`, a digitalização usa o acervo e a entrega usa o procedimento. Este módulo só ordena as etapas,
guarda o que é novo (marcos, signatários, selos reservados, espaço do ato, digitalização conferida, aviso e forma de entrega) e trava
a passagem fora de ordem quando o parâmetro `par_fluxo_sete_etapas` está em "obrigatório".
"""
from __future__ import annotations

import json
import re
import textwrap
from datetime import date

from . import acervo, auditoria, catalogo, numeracao, procedimentos as pr, qualificacao, servicos, vinculos
from . import selos as selos_mod
from . import validacao as v
from .db import agora, todos, transacao, um

NOMES = {1: "Prenotação e orçamento", 2: "Qualificação", 3: "Exame", 4: "Minuta e selos", 5: "Pagamento e registro", 6: "Digitalização", 7: "Entrega"}
CURTOS = {1: "Prenotação", 2: "Qualificação", 3: "Exame", 4: "Minuta", 5: "Registro", 6: "Digitalização", 7: "Entrega"}

# Adaptações por competência (rótulo da etapa e regra própria). O que depender de norma ou do oficial está em PENDENCIAS.
ROTULOS = {
    "ri": {1: "Prenotação (Livro 1) e orçamento", 2: "Qualificação das partes e do imóvel; contraditório", 4: "Minuta do lançamento e selos", 5: "Pagamento e registro na matrícula"},
    "notas": {1: "Atendimento, protocolo e orçamento", 4: "Minuta do ato e selos", 5: "Pagamento e lavratura no livro"},
    "rcpn": {1: "Recepção, protocolo e orçamento", 4: "Minuta do assento e selos", 5: "Gratuidade ou pagamento e lavratura do assento"},
    "protesto": {1: "Apontamento, protocolo e orçamento", 4: "Minuta e selos", 5: "Pagamento (ou emolumentos postergados) e lavratura"},
    "rtd": {1: "Protocolo e orçamento", 4: "Minuta e selos", 5: "Pagamento e registro"},
    "rcpj": {1: "Protocolo e orçamento", 4: "Minuta e selos", 5: "Pagamento e registro"},
}

ADAPTACOES = {
    "ri": ["Etapa 2 cadastra o título no contraditório (LRP art. 190) para cada matrícula citada e avisa quando já houver outro título para o mesmo imóvel, informando que este tem prioridade posterior.",
           "Etapa 4 mostra a matrícula (descrição e lançamentos existentes) ao lado do texto e a prévia de como o lançamento fica na matrícula impressa.",
           "Etapa 5 imprime só o trecho do lançamento, na linha em que ele cai na folha; etapa 6 compara o espaço devido com o escaneado."],
    "notas": ["Não há contraditório. A etapa 5 pede a confirmação de leitura às partes e assinaturas (CC art. 215, §1º, VI e VII) antes de lavrar.",
              "O trecho impresso é o texto lavrado, a partir da primeira linha da folha do livro (pendência: regra de paginação do livro, PEND-FL-01)."],
    "rcpn": ["Ato sem emolumento (Lei 9.534/1997): a etapa 5 não exige pagamento, só a conferência de que o ato é gratuito; certidões continuam cobradas.",
             "Não há contraditório."],
    "protesto": ["Emolumentos podem ser postergados (CN TJRN art. 615-B): a etapa 5 aceita o ato sem pagamento prévio quando a cobrança é postergada; o devedor paga no cartório.",
                 "Não há contraditório; os prazos do protesto continuam no painel de prazos."],
    "rtd": ["Não há contraditório; o registro segue a ordem de apresentação (protocolo)."],
    "rcpj": ["Não há contraditório; o registro segue a ordem de apresentação (protocolo)."],
}

PENDENCIAS = [
    ("PEND-FL-01", "Linhas por folha, caracteres por linha e ponto de início do trecho nos livros de Notas, Protesto, RCPN e RTD/RCPJ: valores provisórios em Administração > Parâmetros, a confirmar com o oficial."),
    ("PEND-FL-02", "Comparação do escaneado com o espaço devido: hoje confere número de folhas do PDF e a última linha lida (informada por quem escaneou). Leitura automática da imagem (OCR) depende de integração com o escâner."),
    ("PEND-FL-03", "Selo: na etapa 4 os selos são reservados do estoque e mostrados na minuta; o consumo e a transmissão ao SIEX acontecem no registro, depois do pagamento. Confirmar com o oficial se a emissão definitiva antes do pagamento é desejada."),
    ("PEND-FL-04", "Prioridade do contraditório pela ordem de protocolo do sistema; confirmar com o oficial a regra para prenotações com data/hora importadas de outro sistema."),
    ("PEND-FL-05", "Serviços do balcão (reconhecimento de firma e autenticação) mantêm o atendimento próprio e ficam fora das 7 etapas."),
]

PERFIS_SIGNATARIOS = ("escrevente", "oficial")


class ErroEtapa(servicos.ErroFluxo):
    pass


# ------------------------------------------------------------------ estado

def obrigatorio(con) -> bool:
    return qualificacao.parametro(con, "par_fluxo_sete_etapas") == "obrigatorio"


EMBUTIDA = "EMBUTIDA"


def aplica(proc) -> bool:
    """Balcão tem atendimento próprio; a prenotação embutida é a etapa 1 do procedimento do serviço, não um serviço à parte."""
    return proc["tipo"] not in catalogo.TIPOS_BALCAO and proc["entregue_documento"] != EMBUTIDA


def fase_da_etapa(t, idx: int) -> int:
    """Etapa do fluxo a que pertence cada tela do formulário do ato: partes e imóvel (2), resultado da qualificação (3), minuta e declarações (4)."""
    titulo = t.etapas[idx].titulo
    if titulo.startswith("Qualificação e minuta"):
        return 3
    if titulo.startswith(("Minuta", "Leitura", "Assinatura")):
        return 4
    return 2


def telas_da_fase(t, fase: int) -> list[int]:
    return [i for i in range(len(t.etapas)) if fase_da_etapa(t, i) == fase]


def pendencias_da_fase(ato, fase: int) -> list[str]:
    t = catalogo.tipo(ato["tipo"])
    pend = servicos.pendencias(ato)
    return [m for i, ms in pend.items() if i < len(t.etapas) and fase_da_etapa(t, i) == fase for m in ms]


def tem_prenotacao(tipo: str) -> bool:
    t = catalogo.tipo(tipo)
    return bool(t and t.referencia == ("RI-PREN", "prenotacao"))


def proc_do_ato(con, ato_id: int):
    """Procedimento do ato, criado na hora quando ainda não existe."""
    r = um(con, "SELECT * FROM procedimentos WHERE ato_id = ?", ato_id)
    if not r:
        pr.sincronizar(con)
        r = um(con, "SELECT * FROM procedimentos WHERE ato_id = ?", ato_id)
    if r and r["entregue_documento"] == EMBUTIDA:  # a prenotação embutida é a etapa 1 do serviço: abre o procedimento do serviço
        filho = um(con, "SELECT * FROM procedimentos WHERE pai_id = ? ORDER BY id LIMIT 1", r["id"])
        r = filho or r
    return r


def garantir(con, proc_id: int):
    con.execute("INSERT OR IGNORE INTO fluxo(procedimento_id) VALUES (?)", (proc_id,))
    return um(con, "SELECT * FROM fluxo WHERE procedimento_id = ?", proc_id)


def _ler(con, proc_id: int):
    return um(con, "SELECT * FROM fluxo WHERE procedimento_id = ?", proc_id) or {"etapa1_em": None, "etapa2_em": None, "etapa4_em": None, "digitalizacao_em": None,
                                                                              "pronto_em": None, "signatarios": "[]", "selos_reservados": "[]", "precota": 0,
                                                                              "impresso_em": None, "linha_inicial": 0, "linhas_devidas": 0, "folhas_devidas": 0,
                                                                              "digitalizacao_resultado": "", "entrega_forma": "", "pronto_por": None}


def _ato(con, proc):
    return um(con, "SELECT * FROM atos WHERE id = ?", proc["ato_id"])


def _pai_prenotado(con, proc) -> bool:
    if not proc["pai_id"]:
        return False
    a = um(con, "SELECT a.situacao FROM procedimentos p JOIN atos a ON a.id = p.ato_id WHERE p.id = ?", proc["pai_id"])
    return bool(a and a["situacao"] == "selado")


def feitas(con, proc) -> dict[int, bool]:
    """Etapas concluídas. Atos já selados antes do fluxo contam as etapas 1 a 5 como feitas (legado)."""
    f, ato = _ler(con, proc["id"]), _ato(con, proc)
    selado = ato["situacao"] == "selado"
    e1 = bool(f["etapa1_em"]) or selado or _pai_prenotado(con, proc)
    e2 = bool(f["etapa2_em"]) or selado
    ql_ok = (not qualificacao.exige_qualificacao(proc["tipo"]) and e2) or (proc["qualificacao_ok_rodada"] == proc["rodada"] and proc["qualificacao_ok_rodada"] > 0) or selado
    e3 = ql_ok and e2 and (selado or not pendencias_da_fase(ato, 3))
    e4 = bool(f["etapa4_em"]) or selado
    return {1: e1, 2: e2 and e1, 3: e3 and e1, 4: e4 and e3 and e1, 5: selado, 6: bool(f["digitalizacao_em"]) and selado, 7: bool(proc["entrega_em"]) and selado}


def situacao(con, proc) -> dict:
    ok = feitas(con, proc)
    ato = _ato(con, proc)
    atual = next((n for n in range(1, 8) if not ok[n]), 8)
    f = _ler(con, proc["id"])
    rot = ROTULOS.get(proc["atribuicao"], {})
    etapas = [{"n": n, "nome": rot.get(n, NOMES[n]), "curto": "Protocolo" if n == 1 and proc["atribuicao"] != "ri" else CURTOS[n], "feita": ok[n], "atual": n == atual,
               "estado": "feita" if ok[n] else ("atual" if n == atual else "futura")} for n in range(1, 8)]
    return {"etapas": etapas, "atual": atual, "concluido": atual == 8, "f": f, "ato": ato, "ok": ok,
            "encerrado": bool(proc["encerramento"]) or ato["situacao"] == "cancelado",
            "obrigatorio": obrigatorio(con), "adaptacoes": ADAPTACOES.get(proc["atribuicao"], [])}


def exigir_ate(con, proc, n: int) -> None:
    """Garante que as etapas anteriores a n estão concluídas (só no modo obrigatório)."""
    if not obrigatorio(con) or not aplica(proc):
        return
    ok = feitas(con, proc)
    falta = next((i for i in range(1, n) if not ok[i]), None)
    if falta:
        nome = ROTULOS.get(proc["atribuicao"], {}).get(falta, NOMES[falta] if falta != 1 else "Protocolo e orçamento")
        raise ErroEtapa(f"Fluxo em 7 etapas: conclua antes a etapa {falta} ({nome}).")


def _registrar(con, u, proc_id: int, evento: str, detalhe: str, ip: str = "") -> None:
    pr.evento(con, proc_id, u, evento, detalhe)
    auditoria.registrar(con, f"fluxo.{evento}", u, "procedimento", proc_id, {"detalhe": detalhe[:200]}, ip)


def _proc(con, proc_id: int):
    p = um(con, "SELECT * FROM procedimentos WHERE id = ?", proc_id)
    if not p:
        raise ErroEtapa("Procedimento não encontrado.")
    if not aplica(p):
        raise ErroEtapa("Serviço do balcão: segue o atendimento próprio, fora das 7 etapas.")
    if p["encerramento"]:
        raise ErroEtapa("Procedimento encerrado.")
    return p


# ------------------------------------------------------------------ etapa 1: porta de entrada, prenotação e orçamento

CAMPOS_ORCAMENTO = {
    "valor_negocio", "valor_venal", "valor", "valor_ato", "valor_titulo",
    "area_construida", "com_valor", "valor_averbacao", "especie", "zona",
    "quantidade", "folhas", "paginas", "vias", "tipo_certidao",
    "especie_registro", "valor_base", "area_global", "qtd_lotes", "especie_l3", "valor_declarado", "uso_construcao", "areas_desmembradas",
    "com_processo", "area_acrescimo", "sem_acrescimo", "qtd_matriculas", "fusao", "procedimento", "qtd_notificacoes", "com_edital",
    "qtd_diligencias", "via_central", "servico_central",
}


def campos_orcamento(t) -> list:
    """Campos do tipo de ato que influenciam o cálculo de emolumentos, para edição direta na Etapa 1."""
    vistos = set()
    out = []
    for e in t.etapas:
        for c in e.campos:
            if c.nome in CAMPOS_ORCAMENTO and c.nome not in vistos:
                vistos.add(c.nome)
                out.append(c)
    return out


def precota(con, ato) -> dict:
    """Orçamento (precota) pela tabela de custas, com os dados que já existem. Sem dados suficientes, devolve o motivo."""
    try:
        m = servicos.calcular(con, ato)
        return {"ok": True, "total": m["total"], "memoria": m}
    except (ValueError, KeyError, TypeError) as e:
        return {"ok": False, "total": 0, "motivo": str(e) or "Dados insuficientes para calcular; a precota é refeita no passo a passo.", "memoria": None}


def orcamento_protocolo(con, protocolo_id: int) -> dict:
    """Consolida o orçamento de todos os serviços ativos do protocolo (exclui prenotação embutida)."""
    atos = todos(con, "SELECT * FROM atos WHERE protocolo_id = ? AND situacao != 'cancelado' AND tipo != 'RI-PREN' ORDER BY id", protocolo_id)
    itens = []
    total = 0
    for a in atos:
        t = catalogo.tipo(a["tipo"])
        pc = precota(con, a)
        itens.append({"ato": a, "nome": t.nome if t else a["tipo"], "precota": pc})
        total += pc["total"]
    return {"itens": itens, "total": total}


def salvar_etapa_1(con, u, proc_id: int, form: dict, ip: str = "") -> list[str]:
    """Salva dados da porta de entrada (descrição, recepção RI, matrícula/contraditório e dados de orçamento) na Etapa 1."""
    p = _proc(con, proc_id)
    ato = _ato(con, p)
    t = catalogo.tipo(p["tipo"])
    dados = servicos.dados_de(ato)
    if "descricao" in form:
        desc = (form.get("descricao") or "").strip()[:300]
        with transacao(con):
            con.execute("UPDATE protocolos SET descricao = ? WHERE id = ?", (desc, ato["protocolo_id"]))
    if p["atribuicao"] == "ri":
        for k in ("natureza_titulo", "canal", "finalidade_pren", "pagamento_opcao",
                  "titulo_livro", "titulo_folha", "titulo_serventia", "titulo_judicial_tipo",
                  "titulo_processo", "titulo_origem", "titulo_data"):
            if k in form and form.get(k) is not None:
                dados[k] = str(form.get(k)).strip()[:160]
        if dados.get("natureza_titulo") == "Escritura pública" and (dados.get("titulo_livro") or dados.get("titulo_serventia")):
            partes_t = ["Escritura pública"]
            if dados.get("titulo_livro"):
                partes_t.append(f"Livro {dados['titulo_livro']}")
            if dados.get("titulo_folha"):
                partes_t.append(f"fl. {dados['titulo_folha']}")
            if dados.get("titulo_serventia"):
                partes_t.append(dados["titulo_serventia"])
            if dados.get("titulo_data"):
                partes_t.append(dados["titulo_data"])
            dados.setdefault("titulo", ", ".join(partes_t))
        elif dados.get("natureza_titulo") == "Título judicial" and dados.get("titulo_judicial_tipo"):
            partes_t = [dados["titulo_judicial_tipo"]]
            if dados.get("titulo_processo"):
                partes_t.append(dados["titulo_processo"])
            dados.setdefault("titulo", " – ".join(partes_t))
        if "matriculas" in form:
            mats = str(form.get("matriculas") or "").strip()[:120]
            dados["matriculas"] = mats
            m_list = [x.strip() for x in re.split(r"[,;\s]+", mats) if x.strip().isdigit()]
            if m_list and not str(dados.get("matricula") or "").strip():
                dados["matricula"] = m_list[0]
        elif "matricula" in form:
            m = v.normalizar("matricula", form.get("matricula"))
            dados["matricula"] = m
            if m and not str(dados.get("matriculas") or "").strip():
                dados["matriculas"] = m
    for c in campos_orcamento(t):
        if c.nome in form:
            dados[c.nome] = v.normalizar(c.tipo, form.get(c.nome))[:200]
    with transacao(con):
        con.execute("UPDATE atos SET dados = ? WHERE id = ?", (json.dumps(dados, ensure_ascii=False), ato["id"]))
        pc = precota(con, _ato(con, p))
        garantir(con, proc_id)
        con.execute("UPDATE fluxo SET precota = ? WHERE procedimento_id = ?", (pc["total"], proc_id))
        _registrar(con, u, proc_id, "etapa1_rascunho", f"Porta de entrada atualizada; precota {pc['total']} centavos", ip)
    return _cadastrar_contraditorio(con, u, p, _ato(con, p))


def concluir_1(con, u, proc_id: int, form: dict | None = None, ip: str = "") -> list[str]:
    if form:
        salvar_etapa_1(con, u, proc_id, form, ip)
    p = _proc(con, proc_id)
    ato = _ato(con, p)
    prot = um(con, "SELECT * FROM protocolos WHERE id = ?", ato["protocolo_id"])
    if not prot["apresentante_id"]:
        raise ErroEtapa("Informe o apresentante do título (Pessoas) antes de concluir a prenotação.")
    if len((prot["descricao"] or "").strip()) < 10:
        raise ErroEtapa("Descreva o que foi entregue (mínimo de 10 caracteres) no campo de descrição.")
    with transacao(con):
        numero = prenotar(con, u, p, ato, prot, ip)
        ato = _ato(con, p)
        pc = precota(con, ato)
        garantir(con, proc_id)
        con.execute("UPDATE fluxo SET etapa1_em = COALESCE(etapa1_em, ?), etapa1_por = ?, precota = ? WHERE procedimento_id = ?", (agora(), u["id"], pc["total"], proc_id))
        _registrar(con, u, proc_id, "etapa1", (f"Prenotação nº {numero} gerada pelo sistema; " if numero else "Protocolo conferido; ") + f"precota {pc['total']} centavos"
                   + ("" if pc["ok"] else " (estimativa indisponível)"), ip)
    return _cadastrar_contraditorio(con, u, p, _ato(con, p))


def prenotar(con, u, proc, ato, prot, ip: str = "") -> str:
    """RI: gera a prenotação (Livro 1) na etapa 1, numerada pelo sistema, e a vincula ao serviço. Sem digitação do número.

    A prenotação é gravada como ato do Livro 1 já lavrado, ligado ao mesmo protocolo e escondido da lista de serviços: o número, a data
    e a hora fixam a prioridade; o emolumento da prenotação entra na cobrança única do serviço (etapa 5)."""
    if not tem_prenotacao(ato["tipo"]):
        return ""
    d = servicos.dados_de(ato)
    if d.get("prenotacao") and um(con, "SELECT 1 FROM atos WHERE tipo = 'RI-PREN' AND numero_ato = ? AND situacao = 'selado'", str(d["prenotacao"])):
        return str(d["prenotacao"])
    # vários serviços do mesmo protocolo (um título) compartilham uma única prenotação; a taxa dela é cobrada uma só vez, no primeiro serviço
    irma = um(con, "SELECT numero_ato FROM atos WHERE tipo = 'RI-PREN' AND protocolo_id = ? AND situacao = 'selado' ORDER BY id LIMIT 1", ato["protocolo_id"])
    if irma:
        novo = dict(d, prenotacao=str(irma["numero_ato"]))
        novo["_auto"] = list(dict.fromkeys(list(d.get("_auto") or []) + ["prenotacao"]))
        con.execute("UPDATE atos SET dados = ? WHERE id = ?", (json.dumps(novo, ensure_ascii=False), ato["id"]))
        servicos.evento(con, ato["id"], u, "prenotado", f"Serviço vinculado à prenotação nº {irma['numero_ato']} já gerada neste protocolo")
        return str(irma["numero_ato"])
    if um(con, "SELECT 1 FROM encerramentos_diarios WHERE livro = 'RI-LIVRO1' AND data = ?", date.today().isoformat()):
        raise ErroEtapa("O Livro 1 já foi encerrado hoje: a prenotação fica para o próximo dia útil.")
    from .db import proximo_numero
    n = proximo_numero(con, "RI-LIVRO1")
    volume, folha = (n - 1) // servicos.FOLHAS_POR_LIVRO + 1, (n - 1) % servicos.FOLHAS_POR_LIVRO + 1
    ap = um(con, "SELECT nome, documento FROM pessoas WHERE id = ?", prot["apresentante_id"])
    desc = (prot["descricao"] or "").strip()
    mats = str(d.get("matriculas") or d.get("matricula") or "").strip()
    dados = {
        "apresentante": ap["nome"] if ap else "",
        "apresentante_doc": ap["documento"] if ap else "",
        "natureza_titulo": d.get("natureza_titulo") or "Outro",
        "descricao_titulo": desc,
        "matriculas": mats,
        "finalidade_pren": d.get("finalidade_pren") or "Análise de título",
        "canal": d.get("canal") or "Balcão",
        "pagamento_opcao": d.get("pagamento_opcao") or "Prenotação + saldo após cálculo (LRP art. 206-A)",
        "_embutida": ato["id"],
    }
    agora_ = agora()
    cur = con.execute("INSERT INTO atos(protocolo_id, atribuicao, tipo, versao_catalogo, etapa, situacao, dados, livro, folha, numero_ato, criado_em, criado_por,"
                      " conferido_por, conferido_em, concluido_em, gratuito, fundamento_gratuidade) VALUES (?,?,?,?,1,'selado',?,?,?,?,?,?,?,?,?,1,?)",
                      (ato["protocolo_id"], "ri", "RI-PREN", catalogo.VERSAO_CATALOGO, json.dumps(dados, ensure_ascii=False), str(volume), str(folha), str(n),
                       agora_, u["id"], u["id"], agora_, agora_, "Prenotação gerada na etapa 1 do procedimento do serviço; emolumento cobrado junto com o serviço (etapa 5)"))
    pren_id = cur.lastrowid
    servicos.evento(con, pren_id, u, "prenotado", f"Prenotação nº {n} gerada automaticamente na etapa 1 do procedimento {proc['numero_juridico']}")
    novo = dict(d)
    novo["prenotacao"] = str(n)
    novo["_pren_embutida"] = pren_id
    if not str(novo.get("titulo") or "").strip() and desc:
        novo["titulo"] = desc
    auto = list(novo.get("_auto") or [])
    if "prenotacao" not in auto:
        auto.append("prenotacao")
    novo["_auto"] = auto
    con.execute("UPDATE atos SET dados = ? WHERE id = ?", (json.dumps(novo, ensure_ascii=False), ato["id"]))
    pa = pr.garantir(con, um(con, "SELECT * FROM atos WHERE id = ?", pren_id))
    con.execute("UPDATE procedimentos SET entrega_em = ?, entregue_nome = 'Prenotação embutida no procedimento do serviço', entregue_documento = ?, pai_id = NULL WHERE id = ?",
                (agora_, EMBUTIDA, pa))
    con.execute("UPDATE procedimentos SET pai_id = ? WHERE id = ?", (pa, proc["id"]))
    auditoria.registrar(con, "fluxo.prenotacao", u, "ato", pren_id, {"numero": n, "servico": ato["id"]}, ip)
    return str(n)


# ------------------------------------------------------------------ etapa 2: qualificação e contraditório

def concluir_2(con, u, proc_id: int, ip: str = "") -> list[str]:
    p = _proc(con, proc_id)
    exigir_ate(con, p, 2)
    ato = _ato(con, p)
    if ato["situacao"] != "rascunho":
        raise ErroEtapa("O ato não está em elaboração.")
    pend = pendencias_da_fase(ato, 2)
    if pend:
        raise ErroEtapa("Faltam dados das partes e do imóvel: " + "; ".join(pend[:5]))
    erros = [m for _c, m in vinculos.erros(con, ato["tipo"], servicos.dados_de(ato), ato["id"])]
    if erros:
        raise ErroEtapa(" ".join(erros))
    avisos = _cadastrar_contraditorio(con, u, p, ato)
    with transacao(con):
        garantir(con, proc_id)
        con.execute("UPDATE fluxo SET etapa2_em = COALESCE(etapa2_em, ?), etapa2_por = ? WHERE procedimento_id = ?", (agora(), u["id"], proc_id))
        _registrar(con, u, proc_id, "etapa2", "Qualificação das partes e do imóvel concluída" + (f"; {len(avisos)} aviso(s) de contraditório" if avisos else ""), ip)
    return avisos


def _cadastrar_contraditorio(con, u, proc, ato) -> list[str]:
    """RI: cadastra o título no contraditório de cada matrícula citada e avisa se já há outro título para o mesmo imóvel."""
    if proc["atribuicao"] != "ri":
        return []
    ms = acervo.matriculas_citadas(servicos.dados_de(ato))
    if not ms:
        return []
    avisos = []
    with transacao(con):
        for m in ms:
            outros = todos(con, "SELECT c.*, p.numero_juridico, p.tipo FROM contraditorios c JOIN procedimentos p ON p.id = c.procedimento_id JOIN atos a ON a.id = p.ato_id "
                                "WHERE c.matricula = ? AND c.procedimento_id != ? AND p.encerramento = '' AND p.entrega_em IS NULL AND a.situacao != 'cancelado' "
                                "ORDER BY c.id", m, proc["id"])
            texto = ""
            if outros:
                lista = "; ".join(f"{o['tipo']} {o['numero_juridico']} (cadastrado em {o['cadastrado_em'][:10]})" for o in outros)
                texto = (f"Matrícula {m}: já existe contraditório cadastrado para o imóvel – {lista}. "
                         "A prioridade deste título é POSTERIOR à dos títulos já cadastrados (LRP art. 190).")
                avisos.append(texto)
            con.execute("INSERT INTO contraditorios(procedimento_id, matricula, cadastrado_em, cadastrado_por, aviso) VALUES (?,?,?,?,?) "
                        "ON CONFLICT(procedimento_id, matricula) DO UPDATE SET aviso = excluded.aviso", (proc["id"], m, agora(), u["id"], texto))
            pr.evento(con, proc["id"], u, "contraditorio", f"Título cadastrado no contraditório da matrícula {m}" + (f". AVISO: {texto}" if texto else ""))
    return avisos


def contraditorio(con, proc) -> list:
    return todos(con, "SELECT * FROM contraditorios WHERE procedimento_id = ? ORDER BY matricula", proc["id"])


# ------------------------------------------------------------------ etapa 4: minuta, signatários e selos

RODAPE = "\n\n--- selo e assinaturas (gerado) ---\n"


def corpo(texto: str) -> str:
    return texto.split(RODAPE)[0].strip()


def signatarios_possiveis(con) -> list:
    marcas = ",".join("?" * len(PERFIS_SIGNATARIOS))
    return todos(con, f"SELECT id, nome, perfil FROM usuarios WHERE ativo = 1 AND perfil IN ({marcas}) ORDER BY perfil DESC, nome", *PERFIS_SIGNATARIOS)


def _nomes(con, ids: list[int]) -> list[str]:
    out = []
    for i in ids:
        r = um(con, "SELECT nome, perfil FROM usuarios WHERE id = ?", i)
        if r:
            out.append(f"{r['nome']} ({'Tabelião/Registrador' if r['perfil'] == 'oficial' else 'Escrevente autorizado'})")
    return out


def rodape(con, ids: list[int], codigos: list[str]) -> str:
    linhas = []
    if codigos:
        linhas.append("Selo digital de fiscalização: " + ", ".join(codigos))
    nomes = _nomes(con, ids)
    if nomes:
        linhas.append("Assina: " + "; ".join(nomes))
    return (RODAPE + "\n".join(linhas)) if linhas else ""


def texto_inicial(con, proc, ato) -> str:
    from . import certidoes, notas
    from .catalogo.base import preencher_modelo
    t = catalogo.tipo(ato["tipo"])
    d = certidoes.completar(con, ato, servicos.dados_de(ato))[0]  # os motivos de bloqueio valem na conferência
    if t.livro == "RI-LIVRO2":
        d.setdefault("sequencia", "{sequencia}")  # _resolver_sequencia troca pelo número previsto
    try:
        if notas.aplica(t.codigo):
            texto = notas.texto_minuta(con, ato, d)
        elif t.documento:
            texto = preencher_modelo(certidoes.modelo(t.codigo, d, t.documento), certidoes.preparar_dados(d, servicos.serventia(con)))
        else:
            texto = ""
    except Exception:  # noqa: BLE001 - modelo incompleto não impede o escrevente de redigir
        texto = ""
    if not texto.strip():
        m = um(con, "SELECT id FROM modelos_minuta WHERE tipo_ato = ? AND nome NOT LIKE '\\_\\_%' ESCAPE '\\' ORDER BY id LIMIT 1", ato["tipo"])
        if m:
            texto = acervo.texto_do_modelo(con, proc, m["id"])
    if not texto.strip():
        texto = f"{t.nome}. Protocolo {um(con, 'SELECT numero FROM protocolos WHERE id = ?', ato['protocolo_id'])['numero']}. [redigir o texto do ato]"
    return _resolver_sequencia(con, texto, ato)


def _resolver_sequencia(con, texto: str, ato) -> str:
    d = servicos.dados_de(ato)
    if catalogo.tipo(ato["tipo"]).livro == "RI-LIVRO2" and d.get("matricula"):
        mat = um(con, "SELECT id FROM matriculas WHERE numero = ?", int(re.sub(r"\D", "", str(d["matricula"])) or 0))
        if mat:
            texto = texto.replace("{sequencia}", str(numeracao.proxima_sequencia_matricula(con, mat["id"])))
    return texto


def matricula_atual(con, ato):
    d = servicos.dados_de(ato)
    if catalogo.tipo(ato["tipo"]).livro != "RI-LIVRO2" or not d.get("matricula"):
        return None, []
    m = um(con, "SELECT * FROM matriculas WHERE numero = ?", int(re.sub(r"\D", "", str(d["matricula"])) or 0))
    if not m:
        return None, []
    return m, todos(con, "SELECT * FROM matricula_lancamentos WHERE matricula_id = ? ORDER BY sequencia", m["id"])


def minuta_atual(con, proc):
    ult = um(con, "SELECT * FROM minutas WHERE procedimento_id = ? ORDER BY versao DESC", proc["id"])
    return ult


def _precisa_selo(t) -> bool:
    return bool(t.exige_selo)


def _necessidade_selos(con, ato) -> list[bool]:
    """Para cada selo que o ato vai consumir, True se é selo isento."""
    memoria = json.loads(ato["memoria"]) if ato["memoria"] else servicos.calcular(con, ato)
    serv = servicos.serventia(con)
    lancs = [x for l in memoria["lancamentos"] for x in servicos._dividir(con, serv, memoria, l)]
    return [bool(memoria["gratuito"]) or sum(l["tabelado"].values()) == 0 for l in lancs]


def reservados(con, ato_id: int) -> list:
    return todos(con, "SELECT * FROM selos WHERE ato_id = ? AND situacao = 'reservado' ORDER BY ordem, id", ato_id)


def liberar_reservas(con, ato_id: int) -> None:
    con.execute("UPDATE selos SET situacao = 'disponivel', ato_id = NULL, protocolo_id = NULL, ordem = 0 WHERE ato_id = ? AND situacao = 'reservado'", (ato_id,))


def reservar_selos(con, ato) -> list[str]:
    """Emite (reserva) um selo por serviço do ato e devolve os códigos. Idempotente: refaz só se o número ou o tipo mudou."""
    t = catalogo.tipo(ato["tipo"])
    if not _precisa_selo(t):
        return []
    precisa = _necessidade_selos(con, ato)
    atuais = reservados(con, ato["id"])
    if [bool(s["isento"]) for s in atuais] == precisa:
        return [s["codigo"] for s in atuais]
    liberar_reservas(con, ato["id"])
    codigos = []
    for ordem, isento in enumerate(precisa):
        try:
            s = selos_mod.proximo_disponivel(con, bool(isento))
        except ValueError as e:
            raise ErroEtapa(str(e) + " Nada foi reservado.") from e
        con.execute("UPDATE selos SET situacao = 'reservado', ato_id = ?, protocolo_id = ?, ordem = ? WHERE id = ? AND situacao = 'disponivel'",
                    (ato["id"], ato["protocolo_id"], ordem, s["id"]))
        codigos.append(s["codigo"])
    return codigos


def _precisa_revalidar(con, p) -> bool:
    """A matrícula mudou depois da aprovação, ou a versão nova ainda espera aprovação."""
    ult = minuta_atual(con, p)
    return bool(ult and (not ult["aprovada_em"] or acervo.minuta_desatualizada(con, p)))


def salvar_minuta(con, u, proc_id: int, texto: str, signatarios: list[int], ip: str = "") -> int:
    """Salva a minuta (nova versão), escolhe quem assina e emite os selos, que entram no rodapé da minuta."""
    p = _proc(con, proc_id)
    exigir_ate(con, p, 4)
    ato = _ato(con, p)
    revalidar = ato["situacao"] not in ("rascunho", "selado", "cancelado") and _precisa_revalidar(con, p)
    if ato["situacao"] != "rascunho" and not revalidar:
        raise ErroEtapa("A minuta só se edita enquanto o ato está em elaboração.")
    ids = [i for i in dict.fromkeys(signatarios)]
    validos = {r["id"] for r in signatarios_possiveis(con)}
    if not ids or any(i not in validos for i in ids):
        raise ErroEtapa("Escolha ao menos um signatário entre os escreventes e tabeliães cadastrados.")
    texto = corpo(texto)
    mat = matricula_atual(con, ato)[0]
    if revalidar and mat:  # outro ato foi lançado antes: o número do lançamento anda
        texto = re.sub(r"^(R|AV)-\d+/", lambda m: f"{m[1]}-{numeracao.proxima_sequencia_matricula(con, mat['id'])}/", texto)
    if len(texto) < 20:
        raise ErroEtapa("A minuta está vazia ou curta demais.")
    with transacao(con):
        codigos = reservar_selos(con, ato)
        completo = texto + rodape(con, ids, codigos)
        ult = minuta_atual(con, p)
        if not ult or ult["texto"] != completo:
            vid = acervo.salvar_minuta(con, u, proc_id, completo, ip)
        else:
            vid = ult["id"]
        garantir(con, proc_id)
        con.execute("UPDATE fluxo SET signatarios = ?, selos_reservados = ? WHERE procedimento_id = ?", (json.dumps(ids), json.dumps(codigos), proc_id))
        _registrar(con, u, proc_id, "minuta_fluxo", f"Minuta salva; {len(ids)} signatário(s); selos {', '.join(codigos) or 'não se aplica'}", ip)
    return vid


def revalidar_minuta(con, u, ato_antes, ip: str = "") -> None:
    """Os dados do ato mudaram: texto não editado é regerado (sem aprovação); texto editado perde a aprovação."""
    p = um(con, "SELECT * FROM procedimentos WHERE ato_id = ?", ato_antes["id"])
    ult = minuta_atual(con, p) if p else None
    if not ult:
        return
    ato = _ato(con, p)
    antes, depois = texto_inicial(con, p, ato_antes), texto_inicial(con, p, ato)
    if antes.split() == depois.split():
        return
    if corpo(ult["texto"]).split() == antes.split():
        f = _ler(con, p["id"])
        acervo.salvar_minuta(con, u, p["id"], corpo(depois) + rodape(con, json.loads(f["signatarios"] or "[]"), [s["codigo"] for s in reservados(con, ato["id"])]), ip)
    elif ult["aprovada_em"]:
        con.execute("UPDATE minutas SET aprovada_por = NULL, aprovada_em = NULL WHERE id = ?", (ult["id"],))
        pr.evento(con, p["id"], u, "minuta", f"Aprovação da versão {ult['versao']} retirada: os dados do ato mudaram")


def concluir_4(con, u, proc_id: int, ip: str = "") -> None:
    p = _proc(con, proc_id)
    exigir_ate(con, p, 4)
    ato = _ato(con, p)
    f = _ler(con, proc_id)
    ult = minuta_atual(con, p)
    if not ult:
        raise ErroEtapa("Salve a minuta antes de concluir.")
    if not ult["aprovada_em"]:
        raise ErroEtapa("A última versão da minuta ainda não foi aprovada (quem aprova é outra pessoa que não a redatora, se a serventia exige dupla conferência).")
    if acervo.minuta_desatualizada(con, p):
        raise ErroEtapa("A matrícula mudou depois da minuta aprovada: revise e aprove de novo.")
    # só na matrícula: nas escrituras, livro e folha ficam em branco até a lavratura
    if catalogo.tipo(ato["tipo"]).livro == "RI-LIVRO2" and "________" in corpo(ult["texto"]):
        raise ErroEtapa("A minuta ainda tem espaços em branco (________): preencha os dados ou corrija o texto e aprove de novo.")
    if not json.loads(f["signatarios"] or "[]"):
        raise ErroEtapa("Escolha quem assina o ato.")
    if _precisa_selo(catalogo.tipo(ato["tipo"])) and not reservados(con, ato["id"]):
        raise ErroEtapa("Os selos do ato ainda não foram emitidos: salve a minuta para emiti-los.")
    servicos.enviar_conferencia(con, u, ato["id"], ip, via_fluxo=True)
    with transacao(con):
        con.execute("UPDATE fluxo SET etapa4_em = ?, etapa4_por = ? WHERE procedimento_id = ?", (agora(), u["id"], proc_id))
        _registrar(con, u, proc_id, "etapa4", f"Minuta aprovada, signatários escolhidos e selos emitidos (versão {ult['versao']}); ato enviado à conferência", ip)


def prever_matricula(con, ato, texto: str, codigos: list[str], ids: list[int]) -> tuple[list[str], list[str]]:
    """Linhas de como o lançamento ficará na matrícula impressa (descrição, lançamentos existentes e o novo)."""
    m, lancs = matricula_atual(con, ato)
    colunas = int(qualificacao.parametro(con, "par_colunas_linha"))
    out = []
    t = catalogo.tipo(ato["tipo"])
    if m:
        out += _quebrar(f"MATRÍCULA Nº {m['numero']} – {m['descricao_imovel']}", colunas)
        for l in lancs:
            out += _quebrar(f"{l['tipo']}-{l['sequencia']} – {l['texto']}", colunas)
    novo = corpo(texto) + rodape(con, ids, codigos)
    return out, _quebrar(novo, colunas)


def _quebrar(texto: str, colunas: int) -> list[str]:
    linhas: list[str] = []
    for par in texto.splitlines() or [""]:
        linhas += textwrap.wrap(par, colunas) or [""]
    return linhas


# ------------------------------------------------------------------ etapa 5: pagamento e registro

def situacao_pagamento(con, ato) -> dict:
    s = ato["situacao"]
    if s == "selado":
        return {"estado": "registrado", "texto": "Ato registrado."}
    if s == "rascunho":
        return {"estado": "antes", "texto": "Conclua a minuta (etapa 4) para enviar o ato à conferência."}
    if s == "aguardando_conferencia":
        return {"estado": "conferir", "texto": "Falta a conferência do oficial/escrevente, que confirma os valores e gera a cobrança."}
    if s == "aguardando_pagamento":
        return {"estado": "pagar", "texto": "Cobrança emitida: falta o pagamento no caixa."}
    if s == "pronto_para_selar":
        gratuito = bool(ato["gratuito"])
        return {"estado": "pago", "texto": "Gratuito por lei: nada a pagar." if gratuito else "Serviços pagos (ou sem valor a cobrar): pronto para registrar."}
    return {"estado": "outro", "texto": ""}


def registrar(con, u, proc_id: int, leitura_confirmada: bool = False, ip: str = "") -> list[str]:
    p = _proc(con, proc_id)
    exigir_ate(con, p, 5)
    ato = _ato(con, p)
    t = catalogo.tipo(ato["tipo"])
    if ato["situacao"] != "pronto_para_selar":
        raise ErroEtapa(situacao_pagamento(con, ato)["texto"] or "O ato ainda não pode ser registrado.")
    ult = minuta_atual(con, p)
    if ult and not ult["aprovada_em"]:
        raise ErroEtapa("A última versão da minuta ainda não foi aprovada: volte à etapa 4 e aprove antes de registrar.")
    if ult and ult["aprovada_em"] and t.livro == "RI-LIVRO2":
        # o lançamento na matrícula leva o texto da minuta aprovada, com a sequência que a matrícula vai receber
        d = servicos.dados_de(ato)
        chave = "texto_averbacao" if t.codigo == "RI-AV" else "texto_registro"
        d[chave] = _resolver_sequencia(con, corpo(ult["texto"]), ato)
        con.execute("UPDATE atos SET dados = ? WHERE id = ?", (json.dumps(d, ensure_ascii=False), ato["id"]))
    usados = servicos.selar(con, u, ato["id"], ip, leitura_confirmada=leitura_confirmada)
    _calcular_espaco(con, p)
    _registrar(con, u, proc_id, "etapa5", "Ato registrado; espaço devido calculado para a impressão do trecho", ip)
    return usados


def _texto_do_trecho(con, p) -> str:
    ato = _ato(con, p)
    t = catalogo.tipo(ato["tipo"])
    ids = json.loads(_ler(con, p["id"])["signatarios"] or "[]")
    codigos = [s["codigo"] for s in todos(con, "SELECT codigo FROM selos WHERE ato_id = ? AND situacao = 'utilizado' ORDER BY ordem, id", ato["id"])]
    if t.livro == "RI-LIVRO2":
        l = um(con, "SELECT * FROM matricula_lancamentos WHERE ato_id = ?", ato["id"])
        if l:
            return f"{l['tipo']}-{l['sequencia']} – {l['texto']}" + rodape(con, ids, codigos)
    ult = minuta_atual(con, p)
    base = corpo(ult["texto"]) if ult else ""
    if not base:
        from . import notas
        lav = notas.lavratura(con, ato["id"]) if notas.aplica(t.codigo) else None
        base = lav["texto"] if lav else t.nome
    return base + rodape(con, ids, codigos)


def _calcular_espaco(con, p) -> None:
    ato = _ato(con, p)
    t = catalogo.tipo(ato["tipo"])
    colunas, por_folha = int(qualificacao.parametro(con, "par_colunas_linha")), int(qualificacao.parametro(con, "par_linhas_folha"))
    linhas_ato = len(_quebrar(_texto_do_trecho(con, p), colunas))
    inicio = 1
    if t.livro == "RI-LIVRO2":
        m = um(con, "SELECT * FROM matriculas WHERE numero = ?", int(re.sub(r"\D", "", str(servicos.dados_de(ato).get("matricula") or "")) or 0))
        if m:
            usadas = len(_quebrar(f"MATRÍCULA Nº {m['numero']} – {m['descricao_imovel']}", colunas))
            for l in todos(con, "SELECT * FROM matricula_lancamentos WHERE matricula_id = ? AND ato_id != ? AND sequencia < ? ORDER BY sequencia", m["id"], ato["id"], int(ato["numero_ato"])):
                usadas += len(_quebrar(f"{l['tipo']}-{l['sequencia']} – {l['texto']}", colunas))
            inicio = usadas + 1
    folha_ini = (inicio - 1) // por_folha
    folha_fim = (inicio - 1 + linhas_ato - 1) // por_folha
    garantir(con, p["id"])
    con.execute("UPDATE fluxo SET linha_inicial = ?, linhas_devidas = ?, folhas_devidas = ? WHERE procedimento_id = ?", (inicio, linhas_ato, folha_fim - folha_ini + 1, p["id"]))


def trecho_para_impressao(con, p) -> dict:
    f = _ler(con, p["id"])
    ato = _ato(con, p)
    if ato["situacao"] != "selado":
        raise ErroEtapa("O trecho só é impresso depois do registro.")
    colunas, por_folha = int(qualificacao.parametro(con, "par_colunas_linha")), int(qualificacao.parametro(con, "par_linhas_folha"))
    if not f["linhas_devidas"]:
        _calcular_espaco(con, p)
        f = _ler(con, p["id"])
    linhas = _quebrar(_texto_do_trecho(con, p), colunas)
    ini = f["linha_inicial"] - 1
    folhas: list[dict] = []
    pos = 0
    while pos < len(linhas):
        abs_ = ini + pos
        folha, linha_na = abs_ // por_folha, abs_ % por_folha
        cabe = por_folha - linha_na
        folhas.append({"folha": folha + 1, "pula": linha_na, "linhas": linhas[pos:pos + cabe], "primeira": linha_na + 1})
        pos += cabe
    return {"folhas": folhas, "linhas": len(linhas), "linha_inicial": f["linha_inicial"], "por_folha": por_folha, "colunas": colunas}


def marcar_impressao(con, u, proc_id: int, ip: str = "") -> None:
    p = _proc(con, proc_id)
    con.execute("UPDATE fluxo SET impresso_em = ?, impresso_por = ? WHERE procedimento_id = ?", (agora(), u["id"], proc_id))
    _registrar(con, u, proc_id, "trecho_impresso", "Trecho do ato impresso para encaixe na folha", ip)


# ------------------------------------------------------------------ etapa 6: digitalização

def _paginas_pdf(conteudo: bytes) -> int | None:
    n = len(re.findall(rb"/Type\s*/Page(?![s\w])", conteudo))
    return n or None


def espaco_esperado(con, p) -> dict | None:
    t = catalogo.tipo(p["tipo"])
    if not t.livro:
        return None
    f = _ler(con, p["id"])
    if not f["linhas_devidas"]:
        _calcular_espaco(con, p)
        f = _ler(con, p["id"])
    por_folha = int(qualificacao.parametro(con, "par_linhas_folha"))
    fim = f["linha_inicial"] - 1 + f["linhas_devidas"]
    return {"folhas": f["folhas_devidas"], "linha_inicial": f["linha_inicial"], "linhas": f["linhas_devidas"], "linha_final_folha": (fim - 1) % por_folha + 1,
            "folha_final": (fim - 1) // por_folha + 1, "linha_final_abs": fim}


def digitalizar(con, u, proc_id: int, conteudo: bytes, nome: str, tipo: str, linha_final: str = "", folhas_informadas: str = "", ip: str = "") -> dict:
    p = _proc(con, proc_id)
    exigir_ate(con, p, 6)
    esp = espaco_esperado(con, p)
    divergencias = []
    informadas = re.sub(r"\D", "", folhas_informadas or "")
    if tipo == "application/pdf":
        paginas = _paginas_pdf(conteudo)
    elif informadas:
        paginas = int(informadas)
    else:  # TIFF pode ter várias folhas: exige que informem
        paginas = 1 if tipo.startswith("image/") and tipo != "image/tiff" else None
    if esp:
        lf = re.sub(r"\D", "", linha_final or "")
        if not lf:
            divergencias.append("Informe a última linha preenchida que aparece no escaneado.")
        elif int(lf) != esp["linha_final_folha"]:
            divergencias.append(f"A última linha lida no escaneado ({lf}) não bate com o espaço devido ao ato (termina na linha {esp['linha_final_folha']} da folha {esp['folha_final']}).")
        if paginas is None:
            paginas = int(informadas) if informadas else None
        if paginas is None:
            divergencias.append("Não foi possível contar as folhas do arquivo; informe a quantidade de folhas escaneadas.")
        elif paginas != esp["folhas"]:
            divergencias.append(f"O escaneado tem {paginas} folha(s) e o ato ocupa {esp['folhas']} folha(s) da matrícula/livro.")
    if divergencias:
        with transacao(con):
            pr.evento(con, proc_id, u, "digitalizacao_divergente", " ".join(divergencias)[:400])
        raise ErroEtapa("Escaneado não confere com o espaço devido: " + " ".join(divergencias))
    with transacao(con):
        did = acervo.guardar_documento(con, u, proc_id, None, conteudo, nome or "matricula-escaneada", tipo, "unica", ip)
        res = (f"Conferido: {paginas} folha(s), termina na linha {esp['linha_final_folha']} (espaço devido {esp['linhas']} linha(s) a partir da linha {esp['linha_inicial']})"
               if esp else "Cópia do documento emitido arquivada (sem espaço em livro a comparar).")
        garantir(con, proc_id)
        con.execute("UPDATE fluxo SET digitalizacao_em = ?, digitalizacao_por = ?, digitalizacao_documento = ?, digitalizacao_resultado = ? WHERE procedimento_id = ?",
                    (agora(), u["id"], did, res, proc_id))
        _registrar(con, u, proc_id, "etapa6", res, ip)
    return {"documento": did, "resultado": res}


# ------------------------------------------------------------------ etapa 7: aviso e entrega

def emitir_aviso(con, u, proc_id: int, canal: str, ip: str = "") -> None:
    p = _proc(con, proc_id)
    exigir_ate(con, p, 7)
    if _ler(con, proc_id)["pronto_em"]:
        raise ErroEtapa("O aviso de serviço pronto já foi emitido.")
    if not feitas(con, p)[5]:
        raise ErroEtapa("O ato ainda não foi registrado.")
    with transacao(con):
        pr.avisar_cliente(con, u, proc_id, canal, ip)
        garantir(con, proc_id)
        con.execute("UPDATE fluxo SET pronto_em = ?, pronto_por = ? WHERE procedimento_id = ?", (agora(), u["id"], proc_id))
        _registrar(con, u, proc_id, "etapa7_aviso", f"Serviço pronto: balcão avisado para informar o cliente (canal {canal})", ip)
    pr.sincronizar(con)


def prontos(con):
    return todos(con, "SELECT p.*, f.pronto_em, a.numero_ato, a.livro, a.folha, pe.nome AS apresentante FROM procedimentos p JOIN fluxo f ON f.procedimento_id = p.id "
                      "JOIN atos a ON a.id = p.ato_id JOIN protocolos pt ON pt.id = p.pedido_id LEFT JOIN pessoas pe ON pe.id = pt.apresentante_id "
                      "WHERE f.pronto_em IS NOT NULL AND p.entrega_em IS NULL AND p.encerramento = '' ORDER BY f.pronto_em")


def exigir_para_entrega(con, proc) -> None:
    if not obrigatorio(con) or not aplica(proc):
        return
    ok = feitas(con, proc)
    if not ok[6]:
        raise ErroEtapa("Fluxo em 7 etapas: o serviço está travado na digitalização (etapa 6) até a matrícula/livro ser escaneada e conferida.")
    if not _ler(con, proc["id"])["pronto_em"]:
        raise ErroEtapa("Fluxo em 7 etapas: emita antes o aviso de serviço pronto ao balcão.")


def gate_registro(con, ato) -> None:
    """Chamado por `servicos.selar`: no modo obrigatório o selo só sai depois da etapa 4."""
    p = um(con, "SELECT * FROM procedimentos WHERE ato_id = ?", ato["id"])
    if not p or not aplica(p):
        return
    exigir_ate(con, p, 5)


def protocolo_travado(con, protocolo_id: int) -> bool:
    """O protocolo só conclui quando todos os procedimentos dele passaram da digitalização (modo obrigatório)."""
    if not obrigatorio(con):
        return False
    for p in todos(con, "SELECT * FROM procedimentos WHERE pedido_id = ? AND encerramento = ''", protocolo_id):
        if aplica(p) and um(con, "SELECT situacao FROM atos WHERE id = ?", p["ato_id"])["situacao"] == "selado" and not feitas(con, p)[6]:
            return True
    return False
