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

# sigla: (nome, finalidade, quem credencia, variáveis de ambiente necessárias)
CENTRAIS = {
    "SIEX": ("SIEX – Selo Digital do TJRN", "Selos digitais (manual de integração 2.7): gerarLote, transmitirLote, consultarSelos e cancelarLote. "
             "Configure login, senha e ambiente em Administração → Serventia", "Corregedoria-Geral de Justiça do TJRN (chamado via Agile)",
             ["CARTORIO_SIEX_LOGIN", "CARTORIO_SIEX_SENHA"]),
    "CONECTA+RN": ("CONECTA+RN", "Plataforma estadual de serviços eletrônicos dos cartórios do RN (CN TJRN, arts. 60-L a 60-Q)",
                   "Corregedoria-Geral de Justiça do TJRN", ["CARTORIO_CONECTA_URL", "CARTORIO_CONECTA_TOKEN"]),
    "ONR": ("ONR – SAEC / SREI", "Títulos eletrônicos, pedidos de certidão e escrituração eletrônica do Registro de Imóveis",
            "Operador Nacional do Registro Eletrônico de Imóveis", ["CARTORIO_ONR_URL", "CARTORIO_ONR_TOKEN"]),
    "CNIB": ("CNIB – Indisponibilidade de Bens", "Consulta obrigatória de indisponibilidade antes de atos de alienação/oneração",
             "ONR / CNJ", ["CARTORIO_CNIB_URL", "CARTORIO_CNIB_TOKEN"]),
    "CENSEC": ("CENSEC – CEP, RCTO e CESDI", "Comunicação de escrituras, procurações, testamentos, separações, divórcios e inventários",
               "Colégio Notarial do Brasil – Conselho Federal", ["CARTORIO_CENSEC_URL", "CARTORIO_CENSEC_TOKEN"]),
    "e-Notariado": ("e-Notariado", "Atos notariais eletrônicos, videoconferência e assinatura notarizada",
                    "Colégio Notarial do Brasil – Conselho Federal", ["CARTORIO_ENOTARIADO_TOKEN"]),
    "DOI": ("DOI – Receita Federal", "Declaração sobre Operações Imobiliárias (notas e registro de imóveis)",
            "Receita Federal do Brasil (certificado digital da serventia)", ["CARTORIO_DOI_CERTIFICADO"]),
    "CRC": ("CRC / ON-RCPN", "Central de Informações do Registro Civil: comunicações, certidões e averbações entre cartórios",
            "Operador Nacional do Registro Civil de Pessoas Naturais / ARPEN-Brasil", ["CARTORIO_CRC_URL", "CARTORIO_CRC_TOKEN"]),
    "SIRC": ("SIRC – Governo Federal", "Envio de nascimentos, casamentos e óbitos (INSS, IBGE, TSE, RFB)",
             "Ministério da Previdência / INSS (certificado digital)", ["CARTORIO_SIRC_CERTIFICADO"]),
    "CENPROT": ("CENPROT – IEPTB", "Central de protestos: protestos, cancelamentos e ordens judiciais (Prov. CNJ 225/2026)",
                "Instituto de Estudos de Protesto de Títulos do Brasil", ["CARTORIO_CENPROT_URL", "CARTORIO_CENPROT_TOKEN"]),
    "ONRTDPJ": ("ONRTDPJ – Central RTDPJ", "Registros e pedidos eletrônicos de Títulos e Documentos e Pessoas Jurídicas",
                "Operador Nacional do RTDPJ", ["CARTORIO_ONRTDPJ_URL", "CARTORIO_ONRTDPJ_TOKEN"]),
    "Receita Federal": ("Receita Federal – CPF/CNPJ", "Inscrição de CPF no registro de nascimento e CNPJ de pessoas jurídicas",
                        "Receita Federal (convênio)", ["CARTORIO_RFB_CERTIFICADO"]),
    "COAF": ("COAF – SISCOAF", "Comunicação de operações suspeitas (PLD/FTP)", "Conselho de Controle de Atividades Financeiras",
             ["CARTORIO_SISCOAF_USUARIO"]),
}

SITUACOES = {
    "pendente": "Pendente",
    "simulado": "Simulado (não enviado de verdade)",
    "enviado_manual": "Enviado manualmente",
    "enviado": "Enviado",
    "erro": "Erro",
}


def credenciado(sigla: str) -> bool:
    return all(os.environ.get(v) for v in CENTRAIS.get(sigla, ("", "", "", ["X"]))[3])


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


def processar(con, integracao_id: int) -> str:
    """Tenta enviar um item da fila. Em modo simulado, registra a simulação de forma explícita."""
    it = um(con, "SELECT * FROM integracoes WHERE id = ?", integracao_id)
    if not it or it["situacao"] in ("enviado", "enviado_manual"):
        return it["situacao"] if it else "inexistente"
    if config.modo_integracoes != "producao":
        sit, resp = "simulado", (f"MODO SIMULADO: nada foi enviado a {it['central']}. O envio real exige credenciamento junto a "
                                 f"{CENTRAIS.get(it['central'], ('', '', 'a central'))[2]} e a especificação técnica vigente.")
    elif not credenciado(it["central"]):
        sit, resp = "erro", "Credenciais ausentes: configure " + ", ".join(CENTRAIS[it["central"]][3])
    else:
        sit, resp = "erro", ("Adaptador de produção não habilitado nesta versão: implemente o cliente conforme o manual técnico vigente "
                             "da central (ver cartorio/integracoes/__init__.py) ou registre o envio manual.")
    con.execute("UPDATE integracoes SET situacao = ?, resposta = ?, tentativas = tentativas + 1, atualizado_em = ? WHERE id = ?",
                (sit, resp, agora(), integracao_id))
    return sit


def registrar_envio_manual(con, integracao_id: int, protocolo_externo: str, usuario_login: str) -> None:
    con.execute("UPDATE integracoes SET situacao = 'enviado_manual', resposta = ?, atualizado_em = ? WHERE id = ?",
                (f"Enviado manualmente por {usuario_login}. Protocolo/recibo da central: {protocolo_externo}", agora(), integracao_id))
