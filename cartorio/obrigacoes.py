"""Obrigações de organização do serviço: documentos digitalizados e pesquisas que precisam estar registrados antes de seguir.

Complementam o check-list de qualificação (cartorio/qualificacao.py): o check-list é o exame do título; as obrigações
garantem que o acervo fique organizado (matrícula digitalizada guardada com o protocolo, indicadores real e pessoal
consultados e com o resultado registrado, pesquisas das centrais declaradas).

Espécies:
- documento: arquivo digitalizado anexado ao ato/protocolo (SHA-256), com o rótulo da obrigação;
- indicador_real: pesquisa no indicador real (matrículas) de cada matrícula citada no ato;
- indicador_pessoal: pesquisa no indicador pessoal (índices e cadastros) de cada parte do ato, por CPF/CNPJ ou nome;
- declaracao: pesquisa feita fora do sistema (central), com resultado e referência declarados.

Cada obrigação tem um momento (antes da conferência ou antes da selagem/registro) e um modo configurável pelo oficial em
Administração → Obrigações: bloqueia, só alerta ou desligada. As regras abaixo são PROPOSTAS de organização: os textos e o
fundamento normativo dependem de revisão do oficial (PEN-33 a PEN-36, capítulo 12 da documentação).
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from . import auditoria, catalogo
from . import validacao as v
from .config import config
from .db import agora, todos, transacao, um

MODOS = {"bloqueia": "Bloqueia o ato", "alerta": "Só alerta", "desligada": "Desligada"}
MOMENTOS = {"conferencia": "Antes de enviar à conferência", "selar": "Antes de registrar/selar"}
TIPOS_ARQUIVO = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png", "image/tiff": "tif"}
LIMITE = 15 * 1024 * 1024
VALIDADE_PADRAO = 5  # dias de validade da pesquisa registrada (PEN-35)

FUND_ORG = "Regra de organização proposta para a serventia; fundamento normativo a confirmar pelo oficial"
FUND_IND = "LRP arts. 173, 179 e 180 (Livros 4 e 5, indicadores real e pessoal); a exigência de registrar a pesquisa antes do ato é regra interna proposta"


@dataclass
class Ob:
    id: str
    tipos: tuple[str, ...]
    texto: str
    especie: str  # documento | indicador_real | indicador_pessoal | declaracao
    momento: str  # conferencia | selar
    padrao: str  # bloqueia | alerta
    fundamento: str = FUND_ORG
    pen: str = ""
    item: str = ""  # rótulo do anexo (espécie documento)
    indice: str = ""  # atribuição do índice pessoal pesquisado


RI3 = ("RI-REG-CV", "RI-AV", "RI-MAT", "RI-REG-OUT", "RI-L3", "RI-PROC")

OBRIGACOES: list[Ob] = [
    # Registro de Imóveis
    Ob("OB-RI-01", ("RI-REG-CV", "RI-AV", "RI-REG-OUT", "RI-ENC"), "Matrícula digitalizada (cópia atual do imóvel) guardada com o protocolo", "documento", "selar", "bloqueia",
       item="Matrícula digitalizada", pen="PEN-33"),
    Ob("OB-RI-01b", ("RI-MAT",), "Matrícula ou transcrição de origem digitalizada, guardada com o protocolo", "documento", "selar", "bloqueia",
       item="Matrícula/transcrição de origem digitalizada", pen="PEN-33"),
    Ob("OB-RI-02", ("RI-REG-CV", "RI-AV", "RI-REG-OUT"), "Indicador real pesquisado para cada matrícula citada, com o resultado registrado", "indicador_real", "conferencia", "bloqueia",
       fundamento=FUND_IND, pen="PEN-34", indice="ri"),
    Ob("OB-RI-03", RI3, "Indicador pessoal pesquisado para cada parte (CPF/CNPJ), com o resultado registrado", "indicador_pessoal", "conferencia", "bloqueia",
       fundamento=FUND_IND, pen="PEN-34", indice="ri"),
    Ob("OB-RI-04", ("RI-REG-CV", "RI-AV", "RI-REG-OUT"), "Título (escritura, contrato ou mandado) digitalizado e guardado com o protocolo", "documento", "selar", "alerta",
       item="Título digitalizado", pen="PEN-33"),
    # Notas
    Ob("OB-NT-01", ("NOT-ESC-CV", "NOT-ESC-DOA", "NOT-PROC", "NOT-INV", "NOT-DIV"), "Índice pessoal de Notas pesquisado para cada parte (atos, procurações e revogações anteriores)",
       "indicador_pessoal", "conferencia", "alerta", fundamento="CC arts. 682 a 688 (revogação de mandato); " + FUND_ORG, pen="PEN-35", indice="notas"),
    Ob("OB-NT-02", ("NOT-INV", "NOT-TEST"), "Consulta ao RCTO/CENSEC feita, com o resultado e o número do recibo declarados", "declaracao", "selar", "bloqueia",
       fundamento="CNN (Prov. CNJ 149/2023), consulta ao RCTO; " + FUND_ORG, pen="PEN-36"),
    # Registro Civil
    Ob("OB-RC-01a", ("RCPN-NASC",), "Declaração de nascido vivo (DNV) digitalizada, guardada com o protocolo", "documento", "selar", "bloqueia",
       fundamento="LRP arts. 50 a 54; " + FUND_ORG, item="DNV digitalizada", pen="PEN-33"),
    Ob("OB-RC-01b", ("RCPN-OBITO",), "Declaração de óbito (DO) digitalizada, guardada com o protocolo", "documento", "selar", "bloqueia",
       fundamento="LRP arts. 77 a 88; " + FUND_ORG, item="DO digitalizada", pen="PEN-33"),
    Ob("OB-RC-01c", ("RCPN-CAS",), "Documentos dos nubentes digitalizados, guardados com o protocolo", "documento", "selar", "bloqueia",
       fundamento="CC art. 1.525; " + FUND_ORG, item="Documentos dos nubentes digitalizados", pen="PEN-33"),
    Ob("OB-RC-02", ("RCPN-NASC", "RCPN-OBITO", "RCPN-CAS"), "Índice do Registro Civil pesquisado (registrando e declarante) para evitar assento em duplicidade", "indicador_pessoal",
       "conferencia", "bloqueia", fundamento="LRP arts. 33 e 34 (índices); " + FUND_ORG, pen="PEN-35", indice="rcpn"),
    # Protesto
    Ob("OB-PT-01", ("PROT-APONT",), "Título ou documento de dívida digitalizado, guardado com o protocolo", "documento", "conferencia", "bloqueia",
       fundamento="Lei 9.492/1997 art. 9º; " + FUND_ORG, item="Título digitalizado", pen="PEN-33"),
    Ob("OB-PT-02", ("PROT-APONT",), "Índice de protestos pesquisado para o devedor (apontamentos e protestos anteriores)", "indicador_pessoal", "conferencia", "bloqueia",
       fundamento="Lei 9.492/1997 arts. 27 e 29; " + FUND_ORG, pen="PEN-35", indice="protesto"),
    # RTD e RCPJ
    Ob("OB-TD-01a", ("RTD-REG",), "Documento a registrar digitalizado, guardado com o protocolo", "documento", "selar", "bloqueia",
       fundamento="LRP art. 148; " + FUND_ORG, item="Documento a registrar digitalizado", pen="PEN-33"),
    Ob("OB-TD-01b", ("RCPJ-CONST",), "Ato constitutivo, estatuto e ata digitalizados, guardados com o protocolo", "documento", "selar", "bloqueia",
       fundamento="LRP arts. 120 e 121; " + FUND_ORG, item="Ato constitutivo digitalizado", pen="PEN-33"),
    Ob("OB-TD-02", ("RTD-REG",), "Índice pessoal de Títulos e Documentos pesquisado para cada parte", "indicador_pessoal", "conferencia", "alerta",
       fundamento="LRP arts. 132 e 161; " + FUND_ORG, pen="PEN-35", indice="rtd"),
    Ob("OB-PJ-02", ("RCPJ-CONST",), "Pesquisa de denominação idêntica já registrada (entidades e índice do RCPJ)", "indicador_pessoal", "conferencia", "bloqueia",
       fundamento="CN RN art. 207; LRP art. 115; " + FUND_ORG, pen="PEN-35", indice="rcpj"),
]
POR_ID = {o.id: o for o in OBRIGACOES}
assert len(POR_ID) == len(OBRIGACOES)

# Campos de nome usados na pesquisa do indicador pessoal quando o ato não tem CPF/CNPJ do registrando.
NOMES_BUSCA = {"RCPN-NASC": ["reg_nome"], "RCPN-OBITO": ["fal_nome"], "PROT-APONT": ["devedor_nome"], "RCPJ-CONST": ["denominacao"],
               "RI-MAT": ["proprietarios"]}


class ErroObrigacao(ValueError):
    pass


# ------------------------------------------------------------------ configuração

def modo(con, ob_id: str) -> str:
    r = um(con, "SELECT modo FROM obrigacoes_config WHERE id = ?", ob_id)
    return r["modo"] if r and r["modo"] in MODOS else POR_ID[ob_id].padrao


def validade_dias(con) -> int:
    r = um(con, "SELECT modo FROM obrigacoes_config WHERE id = 'validade_dias'")
    try:
        return max(0, int(r["modo"])) if r else VALIDADE_PADRAO
    except ValueError:
        return VALIDADE_PADRAO


def salvar_config(con, usuario, modos: dict[str, str], validade: str, ip: str = "") -> None:
    try:
        dias = int(validade)
        if not 0 <= dias <= 90:
            raise ValueError
    except ValueError:
        raise ErroObrigacao("A validade da pesquisa deve ficar entre 0 (sem validade) e 90 dias.")
    for k, m in modos.items():
        if k not in POR_ID or m not in MODOS:
            raise ErroObrigacao("Opção inválida.")
    with transacao(con):
        for k, m in modos.items():
            con.execute("INSERT INTO obrigacoes_config(id, modo) VALUES (?,?) ON CONFLICT(id) DO UPDATE SET modo = excluded.modo", (k, m))
        con.execute("INSERT INTO obrigacoes_config(id, modo) VALUES ('validade_dias',?) ON CONFLICT(id) DO UPDATE SET modo = excluded.modo", (str(dias),))
        auditoria.registrar(con, "admin.obrigacoes", usuario, "serventia", 1, {**modos, "validade_dias": dias}, ip)


# ------------------------------------------------------------------ alvos das pesquisas

def _digitos(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def _dados(ato) -> dict:
    return json.loads(ato["dados"] or "{}")


def alvos_pessoais(ato) -> list[tuple[str, str, str]]:
    """(chave, rótulo, termo) de cada parte a pesquisar: CPF/CNPJ das partes do tipo e nomes de busca do tipo."""
    d = _dados(ato)
    t = catalogo.tipo(ato["tipo"])
    out: list[tuple[str, str, str]] = []
    vistos = set()
    for campo in (t.partes if t else ()):
        pref = campo.rsplit("_", 1)[0] if campo.count("_") else campo
        nome = str(d.get(f"{pref}_nome") or d.get(pref) or "").strip()[:40] if pref != campo else ""
        for doc in re.split(r"[;,\n]+", str(d.get(campo) or "")):
            dg = _digitos(doc)
            if len(dg) in (11, 14) and dg not in vistos:
                vistos.add(dg)
                out.append((f"doc:{dg}", f"{nome + ' – ' if nome else ''}{doc.strip()}", dg))
    for campo in NOMES_BUSCA.get(ato["tipo"], []):
        for nome in re.split(r"[;\n]+", str(d.get(campo) or "")):
            nome = nome.strip()
            if len(nome) >= 3 and f"nome:{nome.lower()}" not in vistos:
                vistos.add(f"nome:{nome.lower()}")
                out.append((f"nome:{nome.lower()}", nome, nome))
    return out


def alvos(ob: Ob, ato) -> list[tuple[str, str, str]]:
    if ob.especie == "indicador_real":
        from . import acervo
        return [(f"mat:{n}", f"Matrícula {n}", str(n)) for n in acervo.matriculas_citadas(_dados(ato))]
    if ob.especie == "indicador_pessoal":
        return alvos_pessoais(ato)
    return [("", ob.texto, "")]


# ------------------------------------------------------------------ pesquisas

def pesquisar_real(con, termo: str) -> tuple[str, int, str]:
    m = um(con, "SELECT * FROM matriculas WHERE numero = ?", int(termo))
    if not m:
        return "nada_consta", 0, f"Matrícula {termo} não localizada no acervo digital do sistema."
    n = um(con, "SELECT COUNT(*) c FROM matricula_lancamentos WHERE matricula_id = ?", m["id"])["c"]
    return "consta", 1, (f"Matrícula {m['numero']} ({m['situacao']}): {m['descricao_imovel'][:90]}; proprietário(s): {m['proprietarios'][:90] or '—'}; "
                         f"{n} lançamento(s).")


def pesquisar_pessoal(con, ob: Ob, chave: str, termo: str) -> tuple[str, int, str]:
    achados: list[str] = []
    if chave.startswith("doc:"):
        norm = "REPLACE(REPLACE(REPLACE(REPLACE(i.documento,'.',''),'-',''),'/',''),' ','')"
        rows = todos(con, f"SELECT i.nome, i.papel, a.tipo, a.numero_ato, a.livro, a.folha FROM indices i JOIN atos a ON a.id = i.ato_id"
                          f" WHERE i.atribuicao = ? AND {norm} = ? ORDER BY i.id DESC LIMIT 50", ob.indice, termo)
    else:
        rows = todos(con, "SELECT i.nome, i.papel, a.tipo, a.numero_ato, a.livro, a.folha FROM indices i JOIN atos a ON a.id = i.ato_id"
                          " WHERE i.atribuicao = ? AND i.nome LIKE ? ORDER BY i.id DESC LIMIT 50", ob.indice, f"%{termo}%")
    achados += [f"{r['nome']} – {r['papel'] or r['tipo']} no ato {r['numero_ato']} ({r['livro']} fl. {r['folha']})" for r in rows]
    if ob.indice == "ri":  # proprietários das matrículas (indicador pessoal do RI)
        cond, arg = ("matriculas.proprietarios LIKE ?", f"%{termo}%") if chave.startswith("nome:") else (None, None)
        ms = todos(con, f"SELECT numero, proprietarios FROM matriculas WHERE {cond} LIMIT 20", arg) if cond else [
            m for m in todos(con, "SELECT numero, proprietarios FROM matriculas") if termo in _digitos(m["proprietarios"])]
        achados += [f"Matrícula {m['numero']}: {m['proprietarios'][:80]}" for m in ms]
    if ob.indice == "rcpj":
        ents = todos(con, "SELECT nome, cnpj, situacao FROM entidades WHERE nome LIKE ? OR REPLACE(REPLACE(REPLACE(cnpj,'.',''),'-',''),'/','') = ? LIMIT 20", f"%{termo}%", _digitos(termo))
        achados += [f"Entidade {e['nome']} ({e['situacao']})" for e in ents]
    if not achados:
        return "nada_consta", 0, "Nada consta no índice pesquisado."
    mais = f" (+{len(achados) - 5})" if len(achados) > 5 else ""
    return "consta", len(achados), "; ".join(achados[:5]) + mais


def _validar_estado(ato) -> None:
    if ato["situacao"] in ("selado", "cancelado"):
        raise ErroObrigacao("O ato já foi formalizado ou cancelado: as obrigações não podem mais ser alteradas.")


def _ob_do_ato(ato, ob_id: str) -> Ob:
    ob = POR_ID.get(ob_id)
    if not ob or ato["tipo"] not in ob.tipos:
        raise ErroObrigacao("Esta obrigação não se aplica a este ato.")
    return ob


def registrar_pesquisa(con, usuario, ato_id: int, ob_id: str, ip: str = "") -> int:
    """Executa a pesquisa para todos os alvos da obrigação e grava o resultado (cada pesquisa fica registrada, com data e usuário)."""
    ato = um(con, "SELECT * FROM atos WHERE id = ?", ato_id)
    if not ato:
        raise ErroObrigacao("Ato não encontrado.")
    _validar_estado(ato)
    ob = _ob_do_ato(ato, ob_id)
    if ob.especie not in ("indicador_real", "indicador_pessoal"):
        raise ErroObrigacao("Esta obrigação não é uma pesquisa de indicador.")
    lista = alvos(ob, ato)
    if not lista:
        raise ErroObrigacao("O ato ainda não tem " + ("matrícula citada" if ob.especie == "indicador_real" else "CPF/CNPJ ou nome de parte") +
                            " para pesquisar. Preencha o passo a passo antes.")
    with transacao(con):
        for chave, rotulo, termo in lista:
            res, qtd, resumo = pesquisar_real(con, termo) if ob.especie == "indicador_real" else pesquisar_pessoal(con, ob, chave, termo)
            con.execute("INSERT INTO obrigacoes_registro(ato_id, obrigacao_id, chave, rotulo, resultado, qtd, resumo, observacao, usuario_id, realizada_em)"
                        " VALUES (?,?,?,?,?,?,?,?,?,?)", (ato_id, ob_id, chave, rotulo[:120], res, qtd, resumo[:600], "", usuario["id"], agora()))
        from . import servicos
        servicos.evento(con, ato_id, usuario, "obrigacao_pesquisa", f"{ob.id}: {len(lista)} pesquisa(s) registrada(s)")
        auditoria.registrar(con, "obrigacao.pesquisa", usuario, "ato", ato_id, {"obrigacao": ob_id, "alvos": len(lista)}, ip)
    return len(lista)


def registrar_declaracao(con, usuario, ato_id: int, ob_id: str, resultado: str, referencia: str, ip: str = "") -> None:
    ato = um(con, "SELECT * FROM atos WHERE id = ?", ato_id)
    if not ato:
        raise ErroObrigacao("Ato não encontrado.")
    _validar_estado(ato)
    ob = _ob_do_ato(ato, ob_id)
    if ob.especie != "declaracao":
        raise ErroObrigacao("Esta obrigação não é uma declaração de consulta externa.")
    if resultado not in ("nada_consta", "consta"):
        raise ErroObrigacao("Informe o resultado da consulta.")
    if len(referencia.strip()) < 3:
        raise ErroObrigacao("Informe o número do recibo ou da certidão da consulta.")
    with transacao(con):
        con.execute("INSERT INTO obrigacoes_registro(ato_id, obrigacao_id, chave, rotulo, resultado, qtd, resumo, observacao, usuario_id, realizada_em)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?)", (ato_id, ob_id, "", ob.texto[:120], resultado, 0, f"Consulta declarada. Referência: {referencia.strip()[:120]}", "", usuario["id"], agora()))
        from . import servicos
        servicos.evento(con, ato_id, usuario, "obrigacao_declaracao", f"{ob.id}: {resultado}, referência {referencia.strip()[:60]}")
        auditoria.registrar(con, "obrigacao.declaracao", usuario, "ato", ato_id, {"obrigacao": ob_id, "resultado": resultado}, ip)


def anexar(con, usuario, ato_id: int, ob_id: str, nome: str, tipo: str, conteudo: bytes, ip: str = "") -> int:
    """Guarda o documento digitalizado com o rótulo da obrigação (mesma tabela e regras dos anexos do ato)."""
    ato = um(con, "SELECT * FROM atos WHERE id = ?", ato_id)
    if not ato:
        raise ErroObrigacao("Ato não encontrado.")
    _validar_estado(ato)
    ob = _ob_do_ato(ato, ob_id)
    if ob.especie != "documento":
        raise ErroObrigacao("Esta obrigação não é de documento digitalizado.")
    if not conteudo:
        raise ErroObrigacao("Arquivo vazio.")
    if len(conteudo) > LIMITE:
        raise ErroObrigacao("Arquivo maior que 15 MB.")
    if tipo not in TIPOS_ARQUIVO:
        raise ErroObrigacao("Envie PDF, JPG, PNG ou TIFF.")
    if not v.conteudo_confere(tipo, conteudo):
        raise ErroObrigacao("O conteúdo do arquivo não corresponde ao formato informado (PDF, JPG, PNG ou TIFF).")
    sha = hashlib.sha256(conteudo).hexdigest()
    pasta = config.banco.parent / "anexos" / str(ato_id)
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / f"{sha}.{TIPOS_ARQUIVO[tipo]}"
    destino.write_bytes(conteudo)
    nome = re.sub(r"[^\w.\- ]", "_", nome or "documento")[:120]
    with transacao(con):
        cur = con.execute("INSERT INTO anexos(ato_id, item, nome, sha256, tamanho, tipo, caminho, enviado_por, enviado_em) VALUES (?,?,?,?,?,?,?,?,?)",
                          (ato_id, ob.item, nome, sha, len(conteudo), tipo, str(destino), usuario["id"], agora()))
        from . import servicos
        servicos.evento(con, ato_id, usuario, "anexo", f"{ob.item}: {nome} (SHA-256 {sha[:16]}…)")
        auditoria.registrar(con, "obrigacao.documento", usuario, "ato", ato_id, {"obrigacao": ob_id, "sha256": sha}, ip)
    return cur.lastrowid


# ------------------------------------------------------------------ situação e bloqueios

def _vigente(r, dias: int) -> bool:
    if not dias:
        return True
    try:
        return datetime.fromisoformat(r["realizada_em"]) >= datetime.now() - timedelta(days=dias)
    except ValueError:
        return False


def status(con, ato) -> list[dict]:
    """Obrigações aplicáveis ao ato (as desligadas ficam de fora), com o cumprimento de cada uma."""
    dias = validade_dias(con)
    out = []
    for ob in OBRIGACOES:
        if ato["tipo"] not in ob.tipos:
            continue
        m = modo(con, ob.id)
        if m == "desligada":
            continue
        item = {"ob": ob, "modo": m, "ok": False, "detalhe": "", "linhas": [], "vazio": False}
        if ob.especie == "documento":
            docs = todos(con, "SELECT * FROM anexos WHERE ato_id = ? AND item = ? ORDER BY id DESC", ato["id"], ob.item)
            item["ok"], item["linhas"] = bool(docs), [{"rotulo": d["nome"], "resumo": f"SHA-256 {d['sha256'][:12]}… · {d['enviado_em']}", "anexo": d["id"]} for d in docs]
            item["detalhe"] = "Digitalização anexada." if docs else "Nenhum documento digitalizado anexado."
        else:
            lista = alvos(ob, ato)
            regs = []
            for chave, rotulo, _ in lista:
                r = um(con, "SELECT * FROM obrigacoes_registro WHERE ato_id = ? AND obrigacao_id = ? AND chave = ? ORDER BY id DESC", ato["id"], ob.id, chave)
                regs.append((rotulo, r))
            item["linhas"] = [{"rotulo": ro, "resumo": (f"{'CONSTA' if r['resultado'] == 'consta' else 'Nada consta'} – {r['resumo']} ({r['realizada_em']})"
                                                       + ("" if _vigente(r, dias) else " – pesquisa vencida, refaça") if r else "Ainda não pesquisado.")}
                              for ro, r in regs]
            if not lista and ob.especie != "declaracao":
                item["vazio"], item["ok"] = True, True
                item["detalhe"] = "Sem alvo para pesquisar no ato (ex.: nenhuma matrícula citada)."
            elif ob.especie == "declaracao":
                r = um(con, "SELECT * FROM obrigacoes_registro WHERE ato_id = ? AND obrigacao_id = ? ORDER BY id DESC", ato["id"], ob.id)
                item["ok"] = bool(r) and _vigente(r, dias)
                item["linhas"] = [{"rotulo": "Consulta declarada", "resumo": f"{'CONSTA' if r['resultado'] == 'consta' else 'Nada consta'} – {r['resumo']} ({r['realizada_em']})"}] if r else []
                item["detalhe"] = "" if item["ok"] else ("Declaração vencida, refaça." if r else "Consulta ainda não declarada.")
            else:
                item["ok"] = all(r and _vigente(r, dias) for _, r in regs)
                item["detalhe"] = "" if item["ok"] else "Falta pesquisar ou refazer a pesquisa vencida."
        out.append(item)
    return out


def pendencias(con, ato, momento: str = "selar") -> list[dict]:
    """Obrigações não cumpridas que valem no momento. 'conferencia' vê só as do início; 'selar' vê todas."""
    lim = {"conferencia": {"conferencia"}, "selar": {"conferencia", "selar"}}[momento]
    return [s for s in status(con, ato) if not s["ok"] and s["ob"].momento in lim]


def bloqueios(con, ato, momento: str = "selar") -> list[str]:
    return [f"Obrigação {s['ob'].id} não cumprida: {s['ob'].texto}. Registre no procedimento (Obrigações do serviço)."
            for s in pendencias(con, ato, momento) if s["modo"] == "bloqueia"]
