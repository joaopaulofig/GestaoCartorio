"""Ondas 3 a 7: Protesto, Notas, Registro Civil, RTD/RCPJ, relatórios e centrais."""
from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import date, datetime, timedelta

from . import auditoria, catalogo, numeracao, procedimentos as pr, servicos
from . import validacao as v
from .db import agora, todos, transacao, um

Erro = pr.ErroProc


def _proc(con, proc_id, atribuicao=None):
    p = um(con, "SELECT * FROM procedimentos WHERE id = ?", proc_id)
    if not p or (atribuicao and p["atribuicao"] != atribuicao):
        raise Erro("Procedimento não encontrado para esta especialidade.")
    return p


# =================================================================== Onda 3 – Protesto

TIPOS_INTIMACAO = {"carta": "Carta com rastreio", "portador": "Portador", "eletronica": "Meio eletrônico", "edital": "Edital"}
HIPOTESES_EDITAL = {"desconhecido": "Devedor desconhecido", "incerto": "Devedor incerto", "ignorado": "Endereço ignorado",
                    "fora_competencia": "Domicílio fora da competência territorial", "recusa": "Recusa da intimação"}  # Lei 9.492/1997, art. 15


def registrar_intimacao(con, usuario, proc_id: int, tipo: str, rastreio: str = "", motivo_edital: str = "", ip: str = "") -> int:
    _proc(con, proc_id, "protesto")
    if tipo not in TIPOS_INTIMACAO:
        raise Erro("Tipo de intimação inválido.")
    if tipo == "edital":
        if motivo_edital not in HIPOTESES_EDITAL:
            raise Erro("Edital só nas hipóteses do art. 15 da Lei 9.492/1997 (desconhecido, incerto, ignorado, fora da competência ou recusa).")
        if not um(con, "SELECT 1 FROM intimacoes WHERE procedimento_id = ? AND tipo != 'edital'", proc_id) and motivo_edital != "desconhecido":
            raise Erro("Para edital por endereço ignorado, recusa ou fora da competência, registre antes a tentativa de intimação pessoal/postal.")
    elif tipo == "carta" and len(rastreio.strip()) < 5:
        raise Erro("Informe o código de rastreio da carta.")
    with transacao(con):
        cur = con.execute("INSERT INTO intimacoes(procedimento_id, tipo, expedida_em, rastreio, motivo_edital, publicado_em, usuario_id) VALUES (?,?,?,?,?,?,?)",
                          (proc_id, tipo, agora(), rastreio.strip()[:40], motivo_edital, agora() if tipo == "edital" else None, usuario["id"]))
        pr.evento(con, proc_id, usuario, "intimacao", f"{TIPOS_INTIMACAO[tipo]}" + (f" – {HIPOTESES_EDITAL[motivo_edital]}" if tipo == "edital" else ""))
        auditoria.registrar(con, "protesto.intimacao", usuario, "procedimento", proc_id, {"tipo": tipo}, ip)
    return cur.lastrowid


def retorno_intimacao(con, usuario, int_id: int, retorno: str) -> None:
    i = um(con, "SELECT * FROM intimacoes WHERE id = ?", int_id)
    if not i or i["retorno"]:
        raise Erro("Intimação não encontrada ou retorno já registrado.")
    if retorno not in ("recebida", "devolvida", "recusada"):
        raise Erro("Retorno inválido.")
    con.execute("UPDATE intimacoes SET retorno = ?, retorno_em = ? WHERE id = ?", (retorno, agora(), int_id))
    msg = "Devedor intimado." if retorno == "recebida" else "Intimação não cumprida: avalie o edital (art. 15)."
    pr.evento(con, i["procedimento_id"], usuario, "intimacao_retorno", f"{retorno}. {msg}")


def intimado(con, proc_id: int) -> bool:
    return bool(um(con, "SELECT 1 FROM intimacoes WHERE procedimento_id = ? AND (retorno = 'recebida' OR tipo = 'edital' OR (tipo = 'eletronica' AND retorno != 'devolvida'))", proc_id))


def registrar_sustacao(con, usuario, proc_id: int, ordem: str, ip: str = "") -> int:
    _proc(con, proc_id, "protesto")
    if um(con, "SELECT 1 FROM sustacoes WHERE procedimento_id = ? AND fim IS NULL", proc_id):
        raise Erro("Já existe sustação em vigor.")
    if len(ordem.strip()) < 10:
        raise Erro("Identifique a ordem judicial (processo e juízo).")
    with transacao(con):
        cur = con.execute("INSERT INTO sustacoes(procedimento_id, ordem, inicio, usuario_id) VALUES (?,?,?,?)", (proc_id, ordem.strip(), agora(), usuario["id"]))
        pr.evento(con, proc_id, usuario, "sustacao", f"Sustação: {ordem.strip()[:100]}; contagem do prazo suspensa")
        auditoria.registrar(con, "protesto.sustacao", usuario, "procedimento", proc_id, {"ordem": ordem}, ip)
    pr.sincronizar(con)
    return cur.lastrowid


def encerrar_sustacao(con, usuario, sus_id: int, resultado: str, ip: str = "") -> None:
    s = um(con, "SELECT * FROM sustacoes WHERE id = ?", sus_id)
    if not s or s["fim"]:
        raise Erro("Sustação não encontrada ou já encerrada.")
    if resultado not in ("revogada", "definitiva"):
        raise Erro("Resultado inválido.")
    with transacao(con):
        con.execute("UPDATE sustacoes SET fim = ?, resultado = ? WHERE id = ?", (agora(), resultado, sus_id))
        pr.evento(con, s["procedimento_id"], usuario, "sustacao_encerrada", resultado)
        if resultado == "definitiva":
            pr.encerrar(con, usuario, s["procedimento_id"], "outro", "Sustação definitiva: título retirado do protesto por ordem judicial.", ip)
    pr.sincronizar(con)


def criar_repasse(con, usuario, proc_id: int, credor: str, valor: int, ip: str = "") -> int:
    _proc(con, proc_id, "protesto")
    if valor <= 0 or len(credor.strip()) < 3:
        raise Erro("Informe o credor e o valor a repassar.")
    serv = servicos.serventia(con)
    extras = servicos.feriados_extras(con)
    prazo = v.somar_dias_uteis(date.today(), serv["repasse_dias_uteis"], extras)
    with transacao(con):
        cur = con.execute("INSERT INTO repasses(procedimento_id, credor, valor, prazo_ate, usuario_id) VALUES (?,?,?,?,?)", (proc_id, credor.strip()[:120], valor, prazo.isoformat(), usuario["id"]))
        pr.evento(con, proc_id, usuario, "repasse_criado", f"{valor / 100:.2f} ao credor, até {prazo.strftime('%d/%m/%Y')} (conta de terceiros)")
        auditoria.registrar(con, "protesto.repasse", usuario, "procedimento", proc_id, {"valor": valor}, ip)
    pr.sincronizar(con)
    return cur.lastrowid


def registrar_repasse(con, usuario, rep_id: int, comprovante: str) -> None:
    r = um(con, "SELECT * FROM repasses WHERE id = ?", rep_id)
    if not r or r["repassado_em"]:
        raise Erro("Repasse não encontrado ou já efetuado.")
    if len(comprovante.strip()) < 3:
        raise Erro("Informe o comprovante do repasse (TED/PIX).")
    con.execute("UPDATE repasses SET repassado_em = ?, comprovante = ? WHERE id = ?", (agora(), comprovante.strip()[:80], rep_id))
    pr.evento(con, r["procedimento_id"], usuario, "repasse_feito", f"{r['valor'] / 100:.2f} – {comprovante.strip()[:40]}")
    pr.sincronizar(con)


COLUNAS_LOTE = ["credor", "credor_doc", "devedor_nome", "devedor_doc", "valor", "vencimento", "especie", "numero"]


def importar_lote(con, usuario, nome: str, conteudo: bytes, ip: str = "") -> int:
    try:
        texto = conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = conteudo.decode("latin-1")
    amostra = texto[:2000]
    delim = ";" if amostra.count(";") >= amostra.count(",") else ","
    leitor = csv.DictReader(io.StringIO(texto), delimiter=delim)
    faltam = [c for c in COLUNAS_LOTE if c not in (leitor.fieldnames or [])]
    if faltam:
        raise Erro("Arquivo sem as colunas: " + ", ".join(faltam) + ".")
    linhas = list(leitor)
    if not linhas or len(linhas) > 2000:
        raise Erro("O arquivo deve ter de 1 a 2000 títulos.")
    sha = hashlib.sha256(conteudo).hexdigest()
    if um(con, "SELECT 1 FROM lotes_titulos WHERE sha256 = ?", sha):
        raise Erro("Este arquivo já foi importado (mesmo conteúdo).")
    with transacao(con):
        cur = con.execute("INSERT INTO lotes_titulos(nome_arquivo, sha256, recebido_em, usuario_id, total) VALUES (?,?,?,?,?)", (nome[:120], sha, agora(), usuario["id"], len(linhas)))
        lid = cur.lastrowid
        for n, l in enumerate(linhas, start=2):
            erros = []
            if len((l.get("credor") or "").strip()) < 3:
                erros.append("credor ausente")
            if not (v.cpf_valido(l.get("credor_doc", "")) or v.cnpj_alfa_valido(l.get("credor_doc", ""))):
                erros.append("documento do credor inválido")
            if len((l.get("devedor_nome") or "").strip()) < 3:
                erros.append("devedor ausente")
            if not (v.cpf_valido(l.get("devedor_doc", "")) or v.cnpj_alfa_valido(l.get("devedor_doc", ""))):
                erros.append("documento do devedor inválido")
            if v.para_centavos(l.get("valor", "")) <= 0:
                erros.append("valor inválido")
            if not v.ler_data(l.get("vencimento", "")):
                erros.append("vencimento inválido")
            con.execute("INSERT INTO lote_itens(lote_id, linha, dados, erro) VALUES (?,?,?,?)", (lid, n, json.dumps({k: (l.get(k) or "").strip() for k in COLUNAS_LOTE}, ensure_ascii=False), "; ".join(erros)))
        auditoria.registrar(con, "protesto.lote", usuario, "lote", lid, {"arquivo": nome, "itens": len(linhas)}, ip)
    return lid


def gerar_apontamentos(con, usuario, lote_id: int, ip: str = "") -> int:
    itens = todos(con, "SELECT * FROM lote_itens WHERE lote_id = ? AND erro = '' AND ato_id IS NULL ORDER BY linha", lote_id)
    if not itens:
        raise Erro("Não há títulos válidos pendentes neste lote.")
    n = 0
    for it in itens:
        d = json.loads(it["dados"])
        with transacao(con):
            pid = servicos.abrir_protocolo(con, usuario, "protesto", None, f"Lote {lote_id} linha {it['linha']}", ip)
            aid = servicos.criar_ato(con, usuario, pid, "PROT-APONT", ip)
            dados = {"especie": d["especie"] or "Duplicata mercantil", "numero_titulo": d["numero"], "valor_titulo": d["valor"], "vencimento": d["vencimento"],
                     "credor": d["credor"], "credor_doc": d["credor_doc"], "devedor_nome": d["devedor_nome"], "devedor_doc": d["devedor_doc"], "origem_titulo": "Central eletrônica"}
            con.execute("UPDATE atos SET dados = ? WHERE id = ?", (json.dumps(dados, ensure_ascii=False), aid))
            con.execute("UPDATE lote_itens SET ato_id = ? WHERE id = ?", (aid, it["id"]))
        n += 1
    pr.sincronizar(con)
    return n


def painel_protesto(con) -> dict:
    hoje = date.today()
    rows = todos(con, "SELECT z.*, p.numero_juridico, p.id AS proc, a.numero_ato AS apontamento FROM prazos z JOIN procedimentos p ON p.id = z.procedimento_id "
                      "JOIN atos a ON a.id = p.ato_id WHERE p.atribuicao = 'protesto' AND z.chave = 'protesto_3d' AND z.cumprido_em IS NULL AND p.encerramento = '' ORDER BY z.fim")
    # título já protestado, pago ou retirado sai do painel (não se intima nem se lavra duas vezes)
    baixados = set()
    for a in todos(con, "SELECT dados FROM atos WHERE tipo IN ('PROT-LAV','PROT-PAGO','PROT-RET') AND situacao = 'selado'"):
        baixados.add(str(json.loads(a["dados"] or "{}").get("protocolo_titulo") or "").strip())
    out = {"hoje": [], "amanha": [], "vencidos": [], "proximos": []}
    for r in rows:
        if str(r["apontamento"] or "") in baixados:
            continue
        d = (date.fromisoformat(r["fim"]) - hoje).days
        (out["vencidos"] if d < 0 else out["hoje"] if d == 0 else out["amanha"] if d == 1 else out["proximos"]).append(r)
    return out


# =================================================================== Onda 4 – Notas

VERIFICACOES = {"matricula": "Certidão de matrícula e ônus", "cnib": "Consulta à CNIB", "fiscal": "Certidões fiscais", "itbi": "ITBI/laudêmio",
                "ccir_itr": "CCIR e ITR (imóvel rural)", "meio_pagamento": "Meios de pagamento (art. 215-A / Lei 7.433)"}


def criar_verificacao(con, usuario, proc_id: int, tipo: str) -> int:
    _proc(con, proc_id, "notas")
    if tipo not in VERIFICACOES:
        raise Erro("Tipo de verificação inválido.")
    if um(con, "SELECT 1 FROM verificacoes WHERE procedimento_id = ? AND tipo = ? AND realizada_em IS NULL", proc_id, tipo):
        raise Erro("Já existe verificação pendente deste tipo.")
    cur = con.execute("INSERT INTO verificacoes(procedimento_id, tipo) VALUES (?,?)", (proc_id, tipo))
    pr.evento(con, proc_id, usuario, "verificacao_criada", VERIFICACOES[tipo])
    pr.sincronizar(con)
    return cur.lastrowid


def registrar_verificacao(con, usuario, ver_id: int, resultado: str, validade: str) -> None:
    ver = um(con, "SELECT * FROM verificacoes WHERE id = ?", ver_id)
    if not ver:
        raise Erro("Verificação não encontrada.")
    if len(resultado.strip()) < 5:
        raise Erro("Descreva o resultado da verificação.")
    serv = servicos.serventia(con)
    val = v.ler_data(validade) if validade.strip() else date.today() + timedelta(days=serv["certidao_validade_dias"])
    if not val or val < date.today():
        raise Erro("Validade inválida.")
    con.execute("UPDATE verificacoes SET resultado = ?, realizada_em = ?, validade_ate = ?, realizada_por = ? WHERE id = ?",
                (resultado.strip()[:300], agora(), val.isoformat(), usuario["id"], ver_id))
    pr.evento(con, ver["procedimento_id"], usuario, "verificacao", f"{VERIFICACOES[ver['tipo']]}: {resultado.strip()[:80]} (válida até {val.strftime('%d/%m/%Y')})")
    pr.sincronizar(con)


def registrar_pld(con, usuario, proc_id: int, beneficiario: str, pep: bool, risco: str, meio: str, comunicar: bool, ip: str = "") -> None:
    _proc(con, proc_id, "notas")
    if risco not in ("baixo", "medio", "alto"):
        raise Erro("Risco inválido.")
    if len(beneficiario.strip()) < 3:
        raise Erro("Identifique o beneficiário final.")
    con.execute("INSERT INTO pld(procedimento_id, beneficiario_final, pep, risco, meio_pagamento, comunicar_coaf, registrado_por, registrado_em) VALUES (?,?,?,?,?,?,?,?)"
                " ON CONFLICT(procedimento_id) DO UPDATE SET beneficiario_final = excluded.beneficiario_final, pep = excluded.pep, risco = excluded.risco,"
                " meio_pagamento = excluded.meio_pagamento, comunicar_coaf = excluded.comunicar_coaf, aprovado_por = NULL, aprovado_em = NULL",
                (proc_id, beneficiario.strip()[:120], int(pep), risco, meio.strip()[:80], int(comunicar), usuario["id"], agora()))
    exige = pep or risco == "alto"
    pr.evento(con, proc_id, usuario, "pld", f"Risco {risco}; PEP: {'sim' if pep else 'não'}" + ("; aguarda aprovação do tabelião" if exige else ""))
    pr._tarefa(con, proc_id, "pld_aprovar", "PLD: aprovar PEP/risco alto", "oficial", ativa=exige)
    pr._tarefa(con, proc_id, "pld_coaf", "PLD: comunicar ao COAF", "oficial", ativa=bool(comunicar))
    auditoria.registrar(con, "notas.pld", usuario, "procedimento", proc_id, {"risco": risco, "pep": pep}, ip)


def aprovar_pld(con, usuario, proc_id: int, ip: str = "") -> None:
    if usuario["perfil"] not in ("oficial", "admin"):
        raise Erro("Só o tabelião/oficial aprova PLD de PEP ou risco alto.")
    r = um(con, "SELECT * FROM pld WHERE procedimento_id = ?", proc_id)
    if not r or r["aprovado_em"]:
        raise Erro("Não há PLD pendente.")
    con.execute("UPDATE pld SET aprovado_por = ?, aprovado_em = ? WHERE procedimento_id = ?", (usuario["id"], agora(), proc_id))
    pr._tarefa(con, proc_id, "pld_aprovar", "", "oficial", ativa=False)
    pr.evento(con, proc_id, usuario, "pld_aprovado", "Tabelião aprovou")
    auditoria.registrar(con, "notas.pld_aprovar", usuario, "procedimento", proc_id, {}, ip)


def registrar_coaf(con, usuario, proc_id: int, protocolo: str) -> None:
    r = um(con, "SELECT * FROM pld WHERE procedimento_id = ?", proc_id)
    if not r or not r["comunicar_coaf"]:
        raise Erro("Não há comunicação ao COAF marcada.")
    if len(protocolo.strip()) < 3:
        raise Erro("Informe o protocolo/recibo do COAF.")
    con.execute("UPDATE pld SET coaf_protocolo = ? WHERE procedimento_id = ?", (protocolo.strip()[:60], proc_id))
    pr._tarefa(con, proc_id, "pld_coaf", "", "oficial", ativa=False)
    pr.evento(con, proc_id, usuario, "coaf", f"Comunicação registrada: {protocolo.strip()[:40]} (sigilo: não informar às partes)")


def agendar(con, usuario, inicio: str, duracao_min: int, responsavel_id: int, titulo: str, pessoa: str, proc_id: int | None) -> int:
    try:
        ini = datetime.fromisoformat(inicio)
    except ValueError:
        raise Erro("Data e hora inválidas.")
    if duracao_min < 10 or duracao_min > 480:
        raise Erro("Duração de 10 a 480 minutos.")
    if len(titulo.strip()) < 3:
        raise Erro("Informe o assunto.")
    fim = ini + timedelta(minutes=duracao_min)
    if ini < datetime.now() - timedelta(minutes=5):
        raise Erro("Não se agenda no passado.")
    conflito = um(con, "SELECT titulo FROM agenda WHERE responsavel_id = ? AND situacao = 'agendado' AND inicio < ? AND fim > ?", responsavel_id, fim.isoformat(timespec="minutes"), ini.isoformat(timespec="minutes"))
    if conflito:
        raise Erro(f"Conflito de agenda com “{conflito['titulo']}”.")
    cur = con.execute("INSERT INTO agenda(inicio, fim, responsavel_id, titulo, pessoa_nome, procedimento_id, criado_em) VALUES (?,?,?,?,?,?,?)",
                      (ini.isoformat(timespec="minutes"), fim.isoformat(timespec="minutes"), responsavel_id, titulo.strip()[:120], pessoa.strip()[:120], proc_id, agora()))
    return cur.lastrowid


def emitir_traslado(con, usuario, proc_id: int, tipo: str, entregue_a: str) -> int:
    p = _proc(con, proc_id, "notas")
    ato = um(con, "SELECT situacao FROM atos WHERE id = ?", p["ato_id"])
    if ato["situacao"] != "selado":
        raise Erro("O traslado só sai depois da lavratura e do selo.")
    if tipo not in ("primeiro", "segundo", "certidao"):
        raise Erro("Tipo inválido.")
    if tipo == "primeiro" and um(con, "SELECT 1 FROM traslados WHERE procedimento_id = ? AND tipo = 'primeiro'", proc_id):
        raise Erro("O primeiro traslado já foi emitido: emita segundo traslado ou certidão.")
    if len(entregue_a.strip()) < 3:
        raise Erro("Informe a quem o traslado é entregue.")
    with transacao(con):
        n = numeracao.proximo_filho(con, "traslados", proc_id)
        cur = con.execute("INSERT INTO traslados(procedimento_id, numero, tipo, emitido_em, entregue_a, usuario_id) VALUES (?,?,?,?,?,?)", (proc_id, n, tipo, agora(), entregue_a.strip()[:120], usuario["id"]))
        pr.evento(con, proc_id, usuario, "traslado", f"{tipo} nº {n} entregue a {entregue_a.strip()[:50]}")
        return cur.lastrowid


# =================================================================== Onda 5 – Registro Civil

def abrir_habilitacao(con, usuario, proc_id: int, n1: str, n2: str, gratuita: bool, ip: str = "") -> None:
    _proc(con, proc_id, "rcpn")
    if um(con, "SELECT 1 FROM habilitacoes WHERE procedimento_id = ?", proc_id):
        raise Erro("Habilitação já aberta neste procedimento.")
    if len(n1.strip()) < 3 or len(n2.strip()) < 3:
        raise Erro("Informe o nome dos dois nubentes.")
    con.execute("INSERT INTO habilitacoes(procedimento_id, nubente1, nubente2, gratuita, criada_em) VALUES (?,?,?,?,?)", (proc_id, n1.strip()[:120], n2.strip()[:120], int(gratuita), agora()))
    pr.evento(con, proc_id, usuario, "habilitacao", f"Aberta para {n1.strip()[:40]} e {n2.strip()[:40]}" + (" (gratuita, CC art. 1.512)" if gratuita else ""))
    auditoria.registrar(con, "rcpn.habilitacao", usuario, "procedimento", proc_id, {}, ip)


def publicar_edital(con, usuario, proc_id: int) -> None:
    h = um(con, "SELECT * FROM habilitacoes WHERE procedimento_id = ?", proc_id)
    if not h or h["edital_em"]:
        raise Erro("Habilitação não encontrada ou edital já publicado.")
    serv = servicos.serventia(con)
    fim = date.today() + timedelta(days=serv["edital_oposicao_dias"])
    con.execute("UPDATE habilitacoes SET edital_em = ?, oposicao_ate = ? WHERE procedimento_id = ?", (agora(), fim.isoformat(), proc_id))
    site = f" em {serv['edital_site']}" if serv["edital_site"] else ""
    pr.evento(con, proc_id, usuario, "edital", f"Edital eletrônico publicado{site}; oposição até {fim.strftime('%d/%m/%Y')}")
    pr.sincronizar(con)


def registrar_oposicao(con, usuario, proc_id: int, texto: str) -> None:
    h = um(con, "SELECT * FROM habilitacoes WHERE procedimento_id = ?", proc_id)
    if not h or not h["edital_em"]:
        raise Erro("Publique o edital antes de registrar oposição.")
    if len(texto.strip()) < 10:
        raise Erro("Descreva a oposição/impugnação.")
    con.execute("UPDATE habilitacoes SET oposicao = ?, decisao = '' WHERE procedimento_id = ?", (texto.strip(), proc_id))
    pr.evento(con, proc_id, usuario, "oposicao", "Oposição/impugnação apresentada: segue ao Ministério Público e ao juízo (PEN-09)")


def decidir_oposicao(con, usuario, proc_id: int, decisao: str, obs: str) -> None:
    h = um(con, "SELECT * FROM habilitacoes WHERE procedimento_id = ?", proc_id)
    if not h or not h["oposicao"] or h["decisao"]:
        raise Erro("Não há oposição pendente.")
    if decisao not in ("improcedente", "procedente") or len(obs.strip()) < 10:
        raise Erro("Informe a decisão e o teor (mínimo de 10 caracteres).")
    con.execute("UPDATE habilitacoes SET decisao = ? WHERE procedimento_id = ?", (decisao, proc_id))
    pr.evento(con, proc_id, usuario, "oposicao_decidida", f"{decisao}: {obs.strip()[:100]}")


def emitir_certidao_habilitacao(con, usuario, proc_id: int) -> None:
    h = um(con, "SELECT * FROM habilitacoes WHERE procedimento_id = ?", proc_id)
    if not h or not h["edital_em"]:
        raise Erro("A certidão exige edital publicado.")
    if h["certidao_em"]:
        raise Erro("Certidão já emitida.")
    if h["oposicao_ate"] and date.today().isoformat() <= h["oposicao_ate"]:
        raise Erro(f"O prazo de oposição só termina em {date.fromisoformat(h['oposicao_ate']).strftime('%d/%m/%Y')}.")
    if h["oposicao"] and h["decisao"] != "improcedente":
        raise Erro("Há oposição sem decisão de improcedência: a certidão não pode ser emitida.")
    serv = servicos.serventia(con)
    val = date.today() + timedelta(days=serv["habilitacao_validade_dias"])
    con.execute("UPDATE habilitacoes SET certidao_em = ?, valida_ate = ? WHERE procedimento_id = ?", (agora(), val.isoformat(), proc_id))
    pr.evento(con, proc_id, usuario, "certidao_habilitacao", f"Válida até {val.strftime('%d/%m/%Y')} (90 dias, CC art. 1.532)")
    pr.sincronizar(con)


def anotacoes_pendentes(con) -> list:
    return todos(con, "SELECT an.*, a.tipo AS origem_tipo, a.numero_ato AS origem_numero FROM anotacoes an JOIN atos a ON a.id = an.origem_ato_id WHERE an.feita_em IS NULL AND an.comunicada_em IS NULL ORDER BY an.id")


def gerar_anotacoes(con, ato) -> None:
    """Casamento e óbito geram anotação no registro de nascimento (mesma serventia) ou comunicação ao cartório de origem."""
    if ato["situacao"] != "selado" or ato["tipo"] not in ("RCPN-CAS", "RCPN-OBITO", "RCPN-AV"):
        return
    d = json.loads(ato["dados"] or "{}")
    texto = {"RCPN-CAS": "Casamento", "RCPN-OBITO": "Óbito", "RCPN-AV": "Averbação"}[ato["tipo"]] + f" registrado(a) sob nº {ato['numero_ato'] or ato['id']}"
    ref = (d.get("nascimento_ref") or d.get("registro_anterior") or "").strip()
    if not ref:
        return
    destino = "local:" + ref
    alvo = um(con, "SELECT id FROM atos WHERE tipo = 'RCPN-NASC' AND numero_ato = ?", ref)
    cur = con.execute("INSERT OR IGNORE INTO anotacoes(registro_ato_id, origem_ato_id, destino, texto, criada_em) VALUES (?,?,?,?,?)", (alvo["id"] if alvo else None, ato["id"], destino if alvo else "outro_cartorio:" + ref, texto, agora()))
    if cur.rowcount:
        proc = um(con, "SELECT id FROM procedimentos WHERE ato_id = ?", ato["id"])
        if proc:
            pr._tarefa(con, proc["id"], f"anotacao:{cur.lastrowid}", ("Anotar no nascimento " + ref) if alvo else f"Comunicar ao cartório de origem do registro {ref}", "escrevente")


def concluir_anotacao(con, usuario, an_id: int) -> None:
    a = um(con, "SELECT * FROM anotacoes WHERE id = ?", an_id)
    if not a or a["feita_em"] or a["comunicada_em"]:
        raise Erro("Anotação não encontrada ou já concluída.")
    campo = "feita_em" if a["destino"].startswith("local:") else "comunicada_em"
    con.execute(f"UPDATE anotacoes SET {campo} = ? WHERE id = ?", (agora(), an_id))
    proc = um(con, "SELECT id FROM procedimentos WHERE ato_id = ?", a["origem_ato_id"])
    if proc:
        con.execute("UPDATE tarefas SET situacao = 'concluida', concluida_em = ? WHERE procedimento_id = ? AND chave = ?", (agora(), proc["id"], f"anotacao:{an_id}"))
        pr.evento(con, proc["id"], usuario, "anotacao", a["texto"])


# =================================================================== Onda 6 – RTD e RCPJ

RESULTADOS_DILIGENCIA = {"entregue": "Entregue ao destinatário", "ausente": "Destinatário ausente", "recusou": "Recusou o recebimento",
                         "nao_localizado": "Endereço não localizado", "hora_certa": "Hora certa"}


def registrar_diligencia(con, usuario, proc_id: int, endereco: str, resultado: str, obs: str, ip: str = "") -> int:
    _proc(con, proc_id, "rtd")
    if resultado not in RESULTADOS_DILIGENCIA:
        raise Erro("Resultado inválido.")
    ja = um(con, "SELECT COUNT(*) n, SUM(resultado = 'entregue') e FROM diligencias WHERE procedimento_id = ?", proc_id)
    if ja["e"]:
        raise Erro("A notificação já foi entregue: não cabem novas diligências.")
    serv = servicos.serventia(con)
    if ja["n"] >= serv["notif_max_tentativas"]:
        raise Erro(f"Limite de {serv['notif_max_tentativas']} tentativas atingido (PEN-13): emita a certidão negativa.")
    cur = con.execute("INSERT INTO diligencias(procedimento_id, tentativa, quando, endereco, resultado, observacao, agente_id) VALUES (?,?,?,?,?,?,?)",
                      (proc_id, ja["n"] + 1, agora(), endereco.strip()[:200], resultado, obs.strip()[:300], usuario["id"]))
    pr.evento(con, proc_id, usuario, "diligencia", f"Tentativa {ja['n'] + 1}: {RESULTADOS_DILIGENCIA[resultado]}")
    auditoria.registrar(con, "rtd.diligencia", usuario, "procedimento", proc_id, {"resultado": resultado}, ip)
    return cur.lastrowid


def situacao_notificacao(con, proc_id: int) -> str:
    serv = servicos.serventia(con)
    r = um(con, "SELECT COUNT(*) n, SUM(resultado = 'entregue') e FROM diligencias WHERE procedimento_id = ?", proc_id)
    if r["e"]:
        return "positiva"
    return "negativa" if r["n"] >= serv["notif_max_tentativas"] else "em_diligencia"


def criar_entidade(con, usuario, nome: str, cnpj: str, sede: str, finalidade: str) -> int:
    if len(nome.strip()) < 3:
        raise Erro("Informe o nome da entidade.")
    if cnpj.strip() and not v.cnpj_alfa_valido(cnpj):
        raise Erro("CNPJ inválido.")
    cur = con.execute("INSERT INTO entidades(nome, cnpj, sede, finalidade, criada_em) VALUES (?,?,?,?,?)", (nome.strip()[:150], v.cnpj_normalizar(cnpj), sede.strip()[:200], finalidade.strip()[:300], agora()))
    auditoria.registrar(con, "rcpj.entidade", usuario, "entidade", cur.lastrowid, {"nome": nome}, "")
    return cur.lastrowid


def adicionar_diretor(con, usuario, ent_id: int, nome: str, doc: str, cargo: str, inicio: str, fim: str) -> int:
    i, f = v.ler_data(inicio), v.ler_data(fim)
    if not i or not f or f <= i:
        raise Erro("Informe o início e o fim do mandato (fim depois do início).")
    if len(nome.strip()) < 3 or len(cargo.strip()) < 3:
        raise Erro("Informe nome e cargo.")
    if doc.strip() and not v.cpf_valido(doc):
        raise Erro("CPF do dirigente inválido.")
    if um(con, "SELECT 1 FROM diretoria WHERE entidade_id = ? AND cargo = ? AND inicio < ? AND fim > ? AND cargo IN ('Presidente','Diretor-Presidente')", ent_id, cargo.strip(), f.isoformat(), i.isoformat()):
        raise Erro("Já há dirigente neste cargo com mandato sobreposto.")
    cur = con.execute("INSERT INTO diretoria(entidade_id, nome, documento, cargo, inicio, fim) VALUES (?,?,?,?,?,?)", (ent_id, nome.strip()[:120], v.so_digitos(doc), cargo.strip()[:60], i.isoformat(), f.isoformat()))
    return cur.lastrowid


def diretoria_vigente(con, ent_id: int, em: date | None = None):
    em = (em or date.today()).isoformat()
    return todos(con, "SELECT * FROM diretoria WHERE entidade_id = ? AND inicio <= ? AND fim >= ? ORDER BY cargo, nome", ent_id, em, em)


# =================================================================== Onda 7 – relatórios, assinatura e centrais

def relatorio_mensal(con, ano: int, mes: int) -> dict:
    ini = date(ano, mes, 1).isoformat()
    fim = (date(ano + (mes == 12), (mes % 12) + 1, 1) - timedelta(days=1)).isoformat()
    atos = todos(con, "SELECT a.* FROM atos a WHERE a.situacao = 'selado' AND substr(a.concluido_em,1,10) BETWEEN ? AND ?", ini, fim)
    por_atr: dict = {}
    fundos = {k: 0 for k in ("emolumento", "fdj", "frmp", "fcrcpn", "funaf", "iss")}
    gratuitos = 0
    for a in atos:
        d = por_atr.setdefault(a["atribuicao"], {"atos": 0, "gratuitos": 0, "valor": 0})
        d["atos"] += 1
        if a["gratuito"]:
            d["gratuitos"] += 1
            gratuitos += 1
        else:
            d["valor"] += a["valor_total"]
            m = json.loads(a["memoria"] or "{}").get("componentes", {})
            for k in fundos:
                fundos[k] += m.get(k, 0)
    selos = um(con, "SELECT COUNT(*) total, SUM(situacao='cancelado') canc, SUM(transmissao='transmitido') transm, SUM(transmissao IN ('pendente','erro','nao_enviado')) pend,"
                    " SUM(transmissao='simulado') sim FROM selos WHERE substr(COALESCE(utilizado_em, ''),1,10) BETWEEN ? AND ?", ini, fim)
    caixa = um(con, "SELECT COALESCE(SUM(valor),0) v FROM pagamentos WHERE substr(quando,1,10) BETWEEN ? AND ?", ini, fim)["v"]
    total_atos = sum(d["valor"] for d in por_atr.values())
    return {"ano": ano, "mes": mes, "por_atribuicao": por_atr, "fundos": fundos, "gratuitos": gratuitos, "selos": dict(selos), "caixa": caixa,
            "valor_atos": total_atos, "diferenca": caixa - total_atos,
            "fecha": caixa == total_atos and not (selos["pend"] or 0)}


def csv_relatorio(r: dict) -> str:
    b = io.StringIO()
    w = csv.writer(b, delimiter=";")
    w.writerow(["secao", "item", "valor"])
    for k, d in r["por_atribuicao"].items():
        w.writerow(["atribuicao", k, f"{d['atos']} atos; {d['gratuitos']} gratuitos; R$ {d['valor'] / 100:.2f}"])
    for k, x in r["fundos"].items():
        w.writerow(["fundos", k, f"{x / 100:.2f}"])
    for k, x in r["selos"].items():
        w.writerow(["selos", k, x or 0])
    w.writerow(["caixa", "recebido", f"{r['caixa'] / 100:.2f}"])
    w.writerow(["caixa", "diferenca_para_atos", f"{r['diferenca'] / 100:.2f}"])
    return b.getvalue()


def assinar_documento(con, usuario, proc_id: int | None, nome: str, conteudo: str) -> int:
    """Assinatura SIMULADA (HMAC com a chave da instalação). A assinatura ICP-Brasil exige certificado A1/A3 e biblioteca de assinatura."""
    import hmac
    from .config import config
    if len(conteudo.strip()) < 10:
        raise Erro("Documento vazio.")
    sha = hashlib.sha256(conteudo.encode()).hexdigest()
    sig = hmac.new(config.chave_segredo.encode(), sha.encode(), "sha256").hexdigest()
    cur = con.execute("INSERT INTO assinaturas(procedimento_id, documento, sha256, tipo, assinatura, assinada_por, assinada_em) VALUES (?,?,?,?,?,?,?)",
                      (proc_id, nome[:120], sha, "simulada", sig, usuario["id"], agora()))
    if proc_id:
        pr.evento(con, proc_id, usuario, "assinatura_simulada", f"{nome[:60]} sha256 {sha[:12]} (NÃO é ICP-Brasil)")
    return cur.lastrowid


def conferir_assinatura(con, assinatura_id: int, conteudo: str) -> bool:
    import hmac
    from .config import config
    a = um(con, "SELECT * FROM assinaturas WHERE id = ?", assinatura_id)
    sha = hashlib.sha256(conteudo.encode()).hexdigest()
    return bool(a) and sha == a["sha256"] and hmac.compare_digest(a["assinatura"], hmac.new(config.chave_segredo.encode(), sha.encode(), "sha256").hexdigest())


CENTRAIS = ["SIEX", "CONECTA+RN", "ONR", "CNIB", "CENSEC", "e-Notariado", "DOI", "CRC", "SIRC", "CENPROT", "ONRTDPJ", "Receita Federal", "COAF"]


def definir_ambiente_central(con, usuario, sigla: str, ambiente: str, credencial_ok: bool) -> None:
    if sigla not in CENTRAIS or ambiente not in ("simulado", "homologacao", "producao"):
        raise Erro("Central ou ambiente inválido.")
    atual = um(con, "SELECT * FROM centrais_config WHERE sigla = ?", sigla)
    if ambiente != "simulado" and not credencial_ok:
        raise Erro("Sem credencial cadastrada, a central só pode ficar em modo simulado.")
    if ambiente != "simulado":
        from .integracoes.adaptadores import adaptador
        falta = adaptador(sigla).faltando(ambiente)
        if falta:
            raise Erro("Configure no servidor as variáveis da central antes de sair do simulado: " + ", ".join(falta))
    if ambiente == "producao" and not (atual and atual["homologacao_testada_em"]):
        raise Erro("Cada central é testada em homologação antes da produção: registre o teste de homologação primeiro.")
    con.execute("INSERT INTO centrais_config(sigla, ambiente, credencial_ok, atualizado_em) VALUES (?,?,?,?) ON CONFLICT(sigla) DO UPDATE SET ambiente = excluded.ambiente, credencial_ok = excluded.credencial_ok, atualizado_em = excluded.atualizado_em",
                (sigla, ambiente, int(credencial_ok), agora()))
    auditoria.registrar(con, "admin.central", usuario, "central", sigla, {"ambiente": ambiente})


def registrar_teste_homologacao(con, usuario, sigla: str) -> None:
    c = um(con, "SELECT * FROM centrais_config WHERE sigla = ?", sigla)
    if not c or c["ambiente"] != "homologacao":
        raise Erro("Ponha a central em homologação (com credencial) antes de registrar o teste.")
    con.execute("UPDATE centrais_config SET homologacao_testada_em = ? WHERE sigla = ?", (agora(), sigla))
    auditoria.registrar(con, "admin.central_teste", usuario, "central", sigla, {})
