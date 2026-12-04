"""Integrações com o SIEX/TJRN e as centrais nacionais.

O SIEX tem cliente próprio em `integracoes/siex.py` (SOAP, manual 2.7). As demais centrais usam uma fila persistente (tabela `integracoes`, padrão outbox) com chave de idempotência,
tentativas e resposta. Nenhuma central é acessada sem credenciamento: por padrão o sistema roda em
modo SIMULADO, que registra o evento, o prazo e o conteúdo que seria enviado, sem fingir que o envio
real aconteceu. A serventia pode registrar o envio feito manualmente no portal da central, com o
número do protocolo recebido. Para o modo de produção, cada adaptador precisa da especificação
técnica vigente e das credenciais fornecidas pela central (ver README, seção Integrações).
"""
from __future__ import annotations

import hashlib
import json
import os

from ..config import config
from ..db import agora, um

from .adaptadores import AMBIENTES, FICHAS, adaptador  # noqa: E402

# sigla: (nome, finalidade, quem credencia, variáveis de ambiente de produção) – derivado das fichas técnicas
CENTRAIS = {s: (f.nome, f.finalidade, f.gestor, [f"CARTORIO_{f.prefixo}_{c}" for c in f.campos]) for s, f in FICHAS.items()}

SITUACOES = {
    "pendente": "Pendente",
    "simulado": "Simulado (não enviado de verdade)",
    "enviado_manual": "Enviado manualmente",
    "enviado": "Enviado",
    "aguardando_manual": "Aguardando envio no portal da central",
    "erro": "Erro",
}


def ambiente_da_central(con, sigla: str) -> str:
    """Ambiente escolhido em Administração → Centrais; sem escolha, segue CARTORIO_INTEGRACOES (simulado por padrão)."""
    if con is not None:
        try:
            c = um(con, "SELECT ambiente FROM centrais_config WHERE sigla = ?", sigla)
            if c and c["ambiente"] in AMBIENTES:
                return c["ambiente"]
        except Exception:
            pass
    return "producao" if config.modo_integracoes == "producao" else "simulado"


def credenciado(sigla: str, ambiente: str = "producao") -> bool:
    return sigla in FICHAS and not adaptador(sigla).faltando(ambiente)


def enfileirar(con, central: str, operacao: str, payload: dict, ato_id=None, protocolo_id=None, prazo: str = "") -> int:
    corpo = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    chave = hashlib.sha256(f"{central}|{operacao}|{ato_id}|{protocolo_id}|{corpo}".encode()).hexdigest()
    existente = um(con, "SELECT id FROM integracoes WHERE chave_idempotencia = ?", chave)
    if existente:
        return existente["id"]
    cur = con.execute(
        "INSERT INTO integracoes(central, operacao, ato_id, protocolo_id, payload, situacao, chave_idempotencia, prazo, criado_em, atualizado_em)"
        " VALUES (?,?,?,?,?,'pendente',?,?,?,?)",
        (central, operacao, ato_id, protocolo_id, corpo, chave, prazo, agora(), agora()),
    )
    return cur.lastrowid


def processar(con, integracao_id: int, transporte=None) -> str:
    """Tenta enviar um item da fila. Em modo simulado, registra a simulação de forma explícita."""
    it = um(con, "SELECT * FROM integracoes WHERE id = ?", integracao_id)
    if not it or it["situacao"] in ("enviado", "enviado_manual"):
        return it["situacao"] if it else "inexistente"
    if it["central"] not in FICHAS:
        sit, resp = "erro", f"Central desconhecida: {it['central']}"
    else:
        r = adaptador(it["central"]).enviar(it["operacao"], json.loads(it["payload"]), ambiente_da_central(con, it["central"]), transporte)
        sit, resp = r.situacao, (r.resposta + (f" | protocolo {r.protocolo_externo}" if r.protocolo_externo else ""))
    con.execute("UPDATE integracoes SET situacao = ?, resposta = ?, tentativas = tentativas + 1, atualizado_em = ? WHERE id = ?",
                (sit, resp, agora(), integracao_id))
    return sit


def registrar_envio_manual(con, integracao_id: int, protocolo_externo: str, usuario_login: str) -> None:
    con.execute("UPDATE integracoes SET situacao = 'enviado_manual', resposta = ?, atualizado_em = ? WHERE id = ?",
                (f"Enviado manualmente por {usuario_login}. Protocolo/recibo da central: {protocolo_externo}", agora(), integracao_id))
