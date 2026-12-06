"""Preenchimento automático: o atendente informa cada dado uma vez só.

O que já consta do protocolo, do cadastro de pessoas, do cadastro de matrículas, da serventia ou de outro ato do mesmo protocolo
entra sozinho nos campos vazios do passo a passo e, por consequência, nas minutas. Regras:
- só preenche campo vazio; o que o escrevente digitou nunca é trocado;
- cada campo é preenchido automaticamente uma única vez (fica registrado em dados["_auto"]): se o escrevente apagar, não volta;
- o campo preenchido é marcado na tela para conferência. O sistema sugere, quem conclui o ato confere.
"""
from __future__ import annotations

import json
import re

from . import notas
from . import validacao as v
from .db import todos, um

# Campos cujo conteúdo faz sentido repetir de um ato para outro do mesmo protocolo (mesmo nome em atos diferentes).
COPIAVEL = re.compile(
    r"^(.+_(nome|cpf|doc|cnpj|rg|nacionalidade|estado_civil|profissao|endereco|regime|conjuge|mae|pai|nascimento)"
    r"|matriculas?|prenotacao|descricao_imovel|zona|inscricao|ccir|car|proprietarios|valor_negocio|valor_venal|titulo"
    r"|credor|credor_doc|devedor_.+|numero_titulo|valor_titulo|vencimento|apresentante|apresentante_doc|requerente|requerente_doc"
    r"|declarante|declarante_doc|notificante|notificante_doc|notificado|endereco|denominacao|cnpj|sede|registro_ref|registrado"
    r"|livro_ref|folha_ref|termo_ref|protocolo_titulo)$")
# Partes que costumam ser a própria pessoa que está no balcão (o apresentante do protocolo).
PREFIXOS_APRESENTANTE = {"apresentante", "requerente", "declarante", "notificante", "interessado", "sig", "dep", "sol", "req"}
SUFIXOS_DOC = ("_cpf", "_doc", "_cnpj")


def _campos(tipo) -> dict:
    return {c.nome: c for e in tipo.etapas for c in e.campos}


def partes(tipo) -> list[tuple[str, str, str | None]]:
    """[(prefixo, campo do documento, campo do nome)] das partes do ato (campos de CPF/CNPJ com um campo de nome correspondente)."""
    campos = _campos(tipo)
    out = []
    for nome, c in campos.items():
        if c.tipo not in ("cpf", "cnpj", "doc"):
            continue
        for suf in SUFIXOS_DOC:
            if nome.endswith(suf):
                pref = nome[: -len(suf)]
                campo_nome = f"{pref}_nome" if f"{pref}_nome" in campos else (pref if pref in campos else None)
                out.append((pref, nome, campo_nome))
                break
    return out


def campos_da_pessoa(p) -> dict:
    """Valores do cadastro nos sufixos usados pelos campos das partes."""
    base = notas.pessoa_para_campos(p)
    rg = (p["rg"] or "").strip()
    if rg and (p["rg_orgao"] or "").strip() and p["rg_orgao"].lower() not in rg.lower():
        rg = f"{rg} {p['rg_orgao']}"
    return {**base, "rg": rg, "nascimento": p["nascimento"], "mae": p["filiacao_mae"], "pai": p["filiacao_pai"],
            "telefone": p["telefone"], "email": p["email"]}


def _matricula(con, dados: dict):
    num = v.so_digitos(str(dados.get("matricula") or ""))
    return um(con, "SELECT * FROM matriculas WHERE numero = ?", int(num)) if num else None


def _fonte(con, dados: dict, nome: str, cache: dict):
    """Valor de uma origem ('campo', '@serventia.coluna' ou '@matricula.coluna')."""
    if not nome.startswith("@"):
        return dados.get(nome)
    tabela, coluna = nome[1:].split(".", 1)
    if tabela == "serventia":
        if "serventia" not in cache:
            cache["serventia"] = um(con, "SELECT * FROM serventia WHERE id = 1")
        r = cache["serventia"]
    else:
        if "matricula" not in cache:
            cache["matricula"] = _matricula(con, dados)
        r = cache["matricula"]
    return r[coluna] if r is not None and coluna in r.keys() else None


def completar(con, protocolo_id: int, tipo, dados: dict, ato_id: int | None = None) -> list[str]:
    """Preenche os campos vazios de `dados` (no lugar) e devolve os nomes preenchidos agora."""
    campos = _campos(tipo)
    auto: list[str] = list(dados.get("_auto") or [])
    novos: list[str] = []

    def propor(nome: str, valor) -> None:
        c = campos.get(nome)
        if c is None or valor in (None, "") or nome in auto or str(dados.get(nome) or "").strip():
            return
        valor = v.normalizar(c.tipo, valor)
        if not valor or (c.tipo in ("opcoes", "sim_nao") and valor not in (c.opcoes or ["Sim", "Não"])):
            return
        dados[nome] = valor
        auto.append(nome)
        novos.append(nome)

    # 1) outros atos do mesmo protocolo (partes, imóvel, valores, título): o que já foi informado não se pergunta de novo
    ctx: dict = {}  # tudo o que o protocolo já sabe (o ato atual prevalece), para consultar matrícula e afins
    for r in todos(con, "SELECT dados FROM atos WHERE protocolo_id = ? AND id != ? AND situacao != 'cancelado' ORDER BY id DESC", protocolo_id, ato_id or 0):
        for k, val in json.loads(r["dados"] or "{}").items():
            if isinstance(val, str) and val.strip():
                ctx.setdefault(k, val)
                if k in campos and COPIAVEL.match(k):
                    propor(k, val)

    # 2) apresentante do protocolo nas partes que são a própria pessoa que atende
    prot = um(con, "SELECT * FROM protocolos WHERE id = ?", protocolo_id)
    pessoa = um(con, "SELECT * FROM pessoas WHERE id = ? AND anonimizada = 0", prot["apresentante_id"]) if prot and prot["apresentante_id"] else None
    pares = partes(tipo)
    if pessoa:
        usado = any(str(dados.get(d) or "").strip() for pref, d, _n in pares if pref in PREFIXOS_APRESENTANTE)
        if not usado:
            for pref, doc, nome in pares:
                if pref in PREFIXOS_APRESENTANTE:
                    propor(doc, pessoa["documento"])
                    if nome:
                        propor(nome, pessoa["nome"])
                    break

    # 3) cadastro de pessoas: com o CPF/CNPJ informado, o restante da qualificação vem do cadastro
    for pref, doc, nome in pares:
        valor = str(dados.get(doc) or "").strip()
        if not valor or not (v.cpf_valido(valor) or v.cnpj_valido(valor)):
            continue
        p = um(con, "SELECT * FROM pessoas WHERE documento = ? AND anonimizada = 0", v.formatar_documento(valor))
        if not p:
            continue
        for suf, val in campos_da_pessoa(p).items():
            if suf == "cpf":
                continue
            propor(nome if suf == "nome" and nome else f"{pref}_{suf}", val)

    # 4) cadastro de matrículas: com o nº da matrícula, descrição, proprietários e indicadores
    m = _matricula(con, {**ctx, **{k: x for k, x in dados.items() if isinstance(x, str) and x.strip()}}) if "matricula" in campos else None
    if m is not None:
        for k, val in notas.matricula_para_campos(con, m).items():
            if k != "matricula":
                propor(k, val)

    # 5) prenotação do mesmo protocolo (RI)
    if "prenotacao" in campos:
        pren = um(con, "SELECT numero_ato FROM atos WHERE protocolo_id = ? AND tipo = 'RI-PREN' AND numero_ato IS NOT NULL ORDER BY id DESC", protocolo_id)
        if pren:
            propor("prenotacao", str(pren["numero_ato"]))

    # 6) campos que repetem outro campo do mesmo ato ou um dado da serventia (declarados no catálogo com `de=`)
    cache: dict = {}
    for nome, c in campos.items():
        if c.de:
            origem, modelo = c.de
            val = _fonte(con, {**ctx, **{k: x for k, x in dados.items() if isinstance(x, str) and x.strip()}}, origem, cache)
            if val not in (None, ""):
                propor(nome, modelo.replace("{}", str(val)))

    if novos:
        dados["_auto"] = auto
    return novos
