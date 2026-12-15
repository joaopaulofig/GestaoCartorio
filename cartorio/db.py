"""Banco SQLite: esquema, conexão e numeração sequencial.

Valores em dinheiro são guardados em centavos (inteiros), nunca em ponto flutuante.
Tabelas de histórico (auditoria, eventos de ato) são append-only: gatilhos impedem UPDATE e DELETE.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator

from .config import config

ESQUEMA = r"""
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS serventia (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    nome TEXT NOT NULL,
    cns TEXT NOT NULL DEFAULT '',
    municipio TEXT NOT NULL DEFAULT '',
    uf TEXT NOT NULL DEFAULT 'RN',
    endereco TEXT NOT NULL DEFAULT '',
    oficial TEXT NOT NULL DEFAULT '',
    substituto TEXT NOT NULL DEFAULT '',
    atribuicoes TEXT NOT NULL DEFAULT 'notas,ri,rcpn,protesto,rtd,rcpj',
    encarregado_nome TEXT NOT NULL DEFAULT '',
    encarregado_email TEXT NOT NULL DEFAULT '',
    classe_prov213 TEXT NOT NULL DEFAULT '1',
    iss_percentual REAL NOT NULL DEFAULT 0.0,
    url_validacao_selo TEXT NOT NULL DEFAULT '',
    exigir_dupla_conferencia INTEGER NOT NULL DEFAULT 0,
    mfa_obrigatorio INTEGER NOT NULL DEFAULT 1,
    modo_demonstracao INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY,
    login TEXT NOT NULL UNIQUE COLLATE NOCASE,
    nome TEXT NOT NULL,
    email TEXT NOT NULL DEFAULT '',
    perfil TEXT NOT NULL,
    atribuicoes TEXT NOT NULL DEFAULT '',
    senha_hash TEXT NOT NULL,
    ativo INTEGER NOT NULL DEFAULT 1,
    trocar_senha INTEGER NOT NULL DEFAULT 1,
    mfa_segredo TEXT,
    mfa_ativo INTEGER NOT NULL DEFAULT 0,
    tentativas INTEGER NOT NULL DEFAULT 0,
    bloqueado_ate TEXT,
    criado_em TEXT NOT NULL,
    ultimo_login TEXT
);

CREATE TABLE IF NOT EXISTS sessoes (
    token_hash TEXT PRIMARY KEY,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    csrf TEXT NOT NULL,
    criado_em TEXT NOT NULL,
    expira_em TEXT NOT NULL,
    ip TEXT,
    agente TEXT,
    mfa_pendente INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS auditoria (
    id INTEGER PRIMARY KEY,
    quando TEXT NOT NULL,
    usuario_id INTEGER,
    login TEXT,
    acao TEXT NOT NULL,
    entidade TEXT,
    entidade_id TEXT,
    detalhes TEXT,
    ip TEXT,
    resultado TEXT NOT NULL DEFAULT 'ok',
    hash_anterior TEXT NOT NULL,
    hash TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_auditoria_entidade ON auditoria(entidade, entidade_id);
CREATE TRIGGER IF NOT EXISTS auditoria_sem_update BEFORE UPDATE ON auditoria
BEGIN SELECT RAISE(ABORT, 'auditoria é somente inclusão'); END;
CREATE TRIGGER IF NOT EXISTS auditoria_sem_delete BEFORE DELETE ON auditoria
BEGIN SELECT RAISE(ABORT, 'auditoria é somente inclusão'); END;

CREATE TABLE IF NOT EXISTS pessoas (
    id INTEGER PRIMARY KEY,
    tipo TEXT NOT NULL CHECK (tipo IN ('PF','PJ')),
    nome TEXT NOT NULL,
    documento TEXT NOT NULL DEFAULT '',
    rg TEXT NOT NULL DEFAULT '',
    nascimento TEXT NOT NULL DEFAULT '',
    estado_civil TEXT NOT NULL DEFAULT '',
    profissao TEXT NOT NULL DEFAULT '',
    nacionalidade TEXT NOT NULL DEFAULT '',
    endereco TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    telefone TEXT NOT NULL DEFAULT '',
    base_legal TEXT NOT NULL DEFAULT 'Cumprimento de obrigação legal ou regulatória (LGPD art. 7º, II, e art. 23, §4º)',
    anonimizada INTEGER NOT NULL DEFAULT 0,
    criado_em TEXT NOT NULL,
    criado_por INTEGER
);
CREATE INDEX IF NOT EXISTS idx_pessoas_documento ON pessoas(documento);
CREATE INDEX IF NOT EXISTS idx_pessoas_nome ON pessoas(nome);

CREATE TABLE IF NOT EXISTS consentimentos (
    id INTEGER PRIMARY KEY,
    pessoa_id INTEGER NOT NULL REFERENCES pessoas(id),
    finalidade TEXT NOT NULL,
    canal TEXT NOT NULL,
    concedido_em TEXT NOT NULL,
    revogado_em TEXT,
    usuario_id INTEGER,
    evidencia TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS numeracao (
    chave TEXT PRIMARY KEY,
    valor INTEGER NOT NULL
);

-- razão dos números entregues: o banco recusa o mesmo número duas vezes na mesma série
CREATE TABLE IF NOT EXISTS numeros_emitidos (
    id INTEGER PRIMARY KEY,
    chave TEXT NOT NULL,
    numero INTEGER NOT NULL,
    emitido_em TEXT NOT NULL,
    UNIQUE (chave, numero)
);

CREATE TABLE IF NOT EXISTS protocolos (
    id INTEGER PRIMARY KEY,
    numero TEXT NOT NULL UNIQUE,
    atribuicao TEXT NOT NULL,
    apresentante_id INTEGER REFERENCES pessoas(id),
    descricao TEXT NOT NULL DEFAULT '',
    situacao TEXT NOT NULL DEFAULT 'aberto',
    criado_em TEXT NOT NULL,
    criado_por INTEGER,
    concluido_em TEXT
);

CREATE TABLE IF NOT EXISTS atos (
    id INTEGER PRIMARY KEY,
    protocolo_id INTEGER NOT NULL REFERENCES protocolos(id),
    atribuicao TEXT NOT NULL,
    tipo TEXT NOT NULL,
    versao_catalogo TEXT NOT NULL,
    etapa INTEGER NOT NULL DEFAULT 0,
    situacao TEXT NOT NULL DEFAULT 'rascunho',
    dados TEXT NOT NULL DEFAULT '{}',
    checklist TEXT NOT NULL DEFAULT '{}',
    valor_total INTEGER NOT NULL DEFAULT 0,
    gratuito INTEGER NOT NULL DEFAULT 0,
    fundamento_gratuidade TEXT NOT NULL DEFAULT '',
    livro TEXT NOT NULL DEFAULT '',
    folha TEXT NOT NULL DEFAULT '',
    numero_ato TEXT NOT NULL DEFAULT '',
    criado_em TEXT NOT NULL,
    criado_por INTEGER,
    conferido_por INTEGER,
    conferido_em TEXT,
    concluido_em TEXT,
    cancelado_motivo TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_atos_protocolo ON atos(protocolo_id);

CREATE TABLE IF NOT EXISTS ato_eventos (
    id INTEGER PRIMARY KEY,
    ato_id INTEGER NOT NULL REFERENCES atos(id),
    quando TEXT NOT NULL,
    usuario_id INTEGER,
    evento TEXT NOT NULL,
    detalhes TEXT NOT NULL DEFAULT ''
);
CREATE TRIGGER IF NOT EXISTS ato_eventos_sem_update BEFORE UPDATE ON ato_eventos
BEGIN SELECT RAISE(ABORT, 'histórico do ato é somente inclusão'); END;
CREATE TRIGGER IF NOT EXISTS ato_eventos_sem_delete BEFORE DELETE ON ato_eventos
BEGIN SELECT RAISE(ABORT, 'histórico do ato é somente inclusão'); END;

CREATE TABLE IF NOT EXISTS anexos (
    id INTEGER PRIMARY KEY,
    ato_id INTEGER NOT NULL REFERENCES atos(id),
    item TEXT NOT NULL DEFAULT '',
    nome TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    tamanho INTEGER NOT NULL,
    tipo TEXT NOT NULL,
    caminho TEXT NOT NULL,
    enviado_por INTEGER,
    enviado_em TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tabela_emolumentos (
    id INTEGER PRIMARY KEY,
    versao TEXT NOT NULL,
    codigo TEXT NOT NULL,
    atribuicao TEXT NOT NULL,
    descricao TEXT NOT NULL,
    emolumento INTEGER NOT NULL,
    fdj INTEGER NOT NULL DEFAULT 0,
    frmp INTEGER NOT NULL DEFAULT 0,
    fcrcpn INTEGER NOT NULL DEFAULT 0,
    selo INTEGER NOT NULL DEFAULT 0,
    tipo_selo TEXT NOT NULL DEFAULT '',
    base_min INTEGER,
    base_max INTEGER,
    vigencia_inicio TEXT NOT NULL,
    vigencia_fim TEXT,
    fonte TEXT NOT NULL DEFAULT '',
    homologada INTEGER NOT NULL DEFAULT 0,
    UNIQUE (versao, codigo)
);

CREATE TABLE IF NOT EXISTS cobrancas (
    id INTEGER PRIMARY KEY,
    protocolo_id INTEGER NOT NULL REFERENCES protocolos(id),
    ato_id INTEGER REFERENCES atos(id),
    descricao TEXT NOT NULL,
    valor INTEGER NOT NULL,
    situacao TEXT NOT NULL DEFAULT 'pendente',
    memoria TEXT NOT NULL DEFAULT '{}',
    criado_em TEXT NOT NULL,
    criado_por INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_cobranca_ato_ativa ON cobrancas(ato_id) WHERE situacao IN ('pendente','paga');

CREATE TABLE IF NOT EXISTS sessoes_caixa (
    id INTEGER PRIMARY KEY,
    operador_id INTEGER NOT NULL REFERENCES usuarios(id),
    aberta_em TEXT NOT NULL,
    fechada_em TEXT,
    saldo_inicial INTEGER NOT NULL DEFAULT 0,
    saldo_informado INTEGER,
    situacao TEXT NOT NULL DEFAULT 'aberta',
    observacao TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS pagamentos (
    id INTEGER PRIMARY KEY,
    sessao_id INTEGER NOT NULL REFERENCES sessoes_caixa(id),
    protocolo_id INTEGER NOT NULL REFERENCES protocolos(id),
    valor INTEGER NOT NULL,
    meio TEXT NOT NULL,
    comprovante TEXT NOT NULL DEFAULT '',
    quando TEXT NOT NULL,
    usuario_id INTEGER,
    estorno_de INTEGER REFERENCES pagamentos(id),
    motivo TEXT NOT NULL DEFAULT ''
);
CREATE TRIGGER IF NOT EXISTS pagamentos_sem_delete BEFORE DELETE ON pagamentos
BEGIN SELECT RAISE(ABORT, 'pagamento não se apaga: lance um estorno'); END;

CREATE TABLE IF NOT EXISTS alocacoes (
    id INTEGER PRIMARY KEY,
    pagamento_id INTEGER NOT NULL REFERENCES pagamentos(id),
    cobranca_id INTEGER NOT NULL REFERENCES cobrancas(id),
    valor INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS selos_lotes (
    id INTEGER PRIMARY KEY,
    tipo TEXT NOT NULL,
    prefixo TEXT NOT NULL,
    inicio INTEGER NOT NULL,
    fim INTEGER NOT NULL,
    recebido_em TEXT NOT NULL,
    origem TEXT NOT NULL DEFAULT 'SIEX',
    usuario_id INTEGER
);

CREATE TABLE IF NOT EXISTS selos (
    id INTEGER PRIMARY KEY,
    codigo TEXT NOT NULL UNIQUE,
    tipo TEXT NOT NULL,
    lote_id INTEGER REFERENCES selos_lotes(id),
    situacao TEXT NOT NULL DEFAULT 'disponivel',
    ato_id INTEGER REFERENCES atos(id),
    protocolo_id INTEGER REFERENCES protocolos(id),
    codigo_validacao TEXT NOT NULL DEFAULT '',
    selo_referencia TEXT NOT NULL DEFAULT '',
    utilizado_em TEXT,
    usuario_id INTEGER,
    transmissao TEXT NOT NULL DEFAULT 'nao_enviado',
    transmitido_em TEXT,
    resposta TEXT NOT NULL DEFAULT '',
    cancelado_motivo TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_selos_ato ON selos(ato_id);
CREATE INDEX IF NOT EXISTS idx_selos_situacao ON selos(tipo, situacao);

CREATE TABLE IF NOT EXISTS integracoes (
    id INTEGER PRIMARY KEY,
    central TEXT NOT NULL,
    operacao TEXT NOT NULL,
    ato_id INTEGER REFERENCES atos(id),
    protocolo_id INTEGER REFERENCES protocolos(id),
    payload TEXT NOT NULL,
    situacao TEXT NOT NULL DEFAULT 'pendente',
    tentativas INTEGER NOT NULL DEFAULT 0,
    resposta TEXT NOT NULL DEFAULT '',
    chave_idempotencia TEXT NOT NULL UNIQUE,
    prazo TEXT,
    criado_em TEXT NOT NULL,
    atualizado_em TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS matriculas (
    id INTEGER PRIMARY KEY,
    numero INTEGER NOT NULL UNIQUE,
    descricao_imovel TEXT NOT NULL,
    inscricao_municipal TEXT NOT NULL DEFAULT '',
    ccir TEXT NOT NULL DEFAULT '',
    car TEXT NOT NULL DEFAULT '',
    proprietarios TEXT NOT NULL DEFAULT '',
    situacao TEXT NOT NULL DEFAULT 'ativa',
    criado_em TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS matricula_lancamentos (
    id INTEGER PRIMARY KEY,
    matricula_id INTEGER NOT NULL REFERENCES matriculas(id),
    sequencia INTEGER NOT NULL,
    tipo TEXT NOT NULL CHECK (tipo IN ('R','AV')),
    ato_id INTEGER REFERENCES atos(id),
    texto TEXT NOT NULL,
    data TEXT NOT NULL,
    UNIQUE (matricula_id, sequencia)
);
CREATE TRIGGER IF NOT EXISTS matricula_lanc_sem_update BEFORE UPDATE ON matricula_lancamentos
BEGIN SELECT RAISE(ABORT, 'lançamento de matrícula não se altera: faça averbação retificadora'); END;

CREATE TABLE IF NOT EXISTS lgpd_solicitacoes (
    id INTEGER PRIMARY KEY,
    nome_titular TEXT NOT NULL,
    documento TEXT NOT NULL DEFAULT '',
    pessoa_id INTEGER REFERENCES pessoas(id),
    tipo TEXT NOT NULL,
    descricao TEXT NOT NULL DEFAULT '',
    recebida_em TEXT NOT NULL,
    prazo TEXT NOT NULL,
    situacao TEXT NOT NULL DEFAULT 'aberta',
    resposta TEXT NOT NULL DEFAULT '',
    respondida_em TEXT,
    usuario_id INTEGER
);

CREATE TABLE IF NOT EXISTS lgpd_incidentes (
    id INTEGER PRIMARY KEY,
    descricao TEXT NOT NULL,
    detectado_em TEXT NOT NULL,
    gravidade TEXT NOT NULL,
    dados_afetados TEXT NOT NULL DEFAULT '',
    medidas TEXT NOT NULL DEFAULT '',
    comunicado_anpd TEXT,
    comunicado_corregedoria TEXT,
    situacao TEXT NOT NULL DEFAULT 'aberto',
    usuario_id INTEGER
);

CREATE TABLE IF NOT EXISTS backups (
    id INTEGER PRIMARY KEY,
    quando TEXT NOT NULL,
    arquivo TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    tamanho INTEGER NOT NULL,
    usuario_id INTEGER,
    restauracao_testada INTEGER NOT NULL DEFAULT 0
);
"""


def agora() -> str:
    return datetime.now().replace(microsecond=0).isoformat(sep=" ")


def conectar(caminho: Path | None = None) -> sqlite3.Connection:
    caminho = Path(caminho or config.banco)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(caminho, timeout=15, isolation_level=None, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    con.execute("PRAGMA busy_timeout = 15000")
    return con


# Colunas acrescentadas na versão 2 (tabela oficial do TJRN e integração SIEX 2.7). Bancos criados
# na versão 1 recebem as colunas sem perder dados.
COLUNAS_V2 = {
    "pagamentos": {
        "recebido": "INTEGER NOT NULL DEFAULT 0",
        "troco": "INTEGER NOT NULL DEFAULT 0",
    },
    "serventia": {
        "iss_configurado": "INTEGER NOT NULL DEFAULT 0",
        "siex_login": "TEXT NOT NULL DEFAULT ''",
        "siex_senha": "TEXT NOT NULL DEFAULT ''",
        "siex_ambiente": "TEXT NOT NULL DEFAULT 'simulado'",
        "siex_transmissao_automatica": "INTEGER NOT NULL DEFAULT 1",
        # versão 4: NFS-e (modo simulado/homologação) e identificação técnica do sistema emissor
        "nfse_ambiente": "TEXT NOT NULL DEFAULT 'simulado'",
        "nfse_emitente_tipo": "TEXT NOT NULL DEFAULT 'cnpj'",
        "nfse_emitente_doc": "TEXT NOT NULL DEFAULT ''",
        "nfse_im": "TEXT NOT NULL DEFAULT ''",
        "nfse_cod_municipio": "TEXT NOT NULL DEFAULT ''",
        "nfse_serie": "TEXT NOT NULL DEFAULT '1'",
        "nfse_ctribnac": "TEXT NOT NULL DEFAULT '210101'",
        "nfse_nbs": "TEXT NOT NULL DEFAULT ''",
        "nfse_destacar_ibscbs": "INTEGER NOT NULL DEFAULT 0",
        "nfse_ibs_pct": "REAL NOT NULL DEFAULT 0.1",
        "nfse_cbs_pct": "REAL NOT NULL DEFAULT 0.9",
        "tec_cnpj": "TEXT NOT NULL DEFAULT ''",
        "tec_razao": "TEXT NOT NULL DEFAULT ''",
        "tec_sistema": "TEXT NOT NULL DEFAULT 'Sistema Cartorário RN'",
        "tec_versao": "TEXT NOT NULL DEFAULT 'v4.0'",
        "tec_contato": "TEXT NOT NULL DEFAULT ''",
        "livro_ano_abertura": "TEXT NOT NULL DEFAULT ''",
        "prazo_retirada_dias": "INTEGER NOT NULL DEFAULT 30",
        "repasse_dias_uteis": "INTEGER NOT NULL DEFAULT 5",
        "notif_max_tentativas": "INTEGER NOT NULL DEFAULT 3",
        "edital_oposicao_dias": "INTEGER NOT NULL DEFAULT 15",
        "habilitacao_validade_dias": "INTEGER NOT NULL DEFAULT 90",
        "certidao_validade_dias": "INTEGER NOT NULL DEFAULT 30",
        "censec_dias_uteis": "INTEGER NOT NULL DEFAULT 5",
        "saldo_206a_dias": "INTEGER NOT NULL DEFAULT 5",
        # check-lists de qualificação: parâmetros dos conflitos CN RN x lei (cartorio/qualificacao.py)
        "par_itbi_escritura": "TEXT NOT NULL DEFAULT 'exigir'",
        "par_prazos_ri": "TEXT NOT NULL DEFAULT 'lei'",
        "par_mp_habilitacao": "TEXT NOT NULL DEFAULT 'lei'",
        "par_intimacao_eletronica": "TEXT NOT NULL DEFAULT 'permitir'",
        "par_segregacao_funcoes": "TEXT NOT NULL DEFAULT 'conferencia'",
        "par_traslado": "TEXT NOT NULL DEFAULT 'tabela'",
        # fluxo único em 7 etapas (cartorio/fluxo.py)
        # decisões do oficial em 12/12/2026 (docs/decisoes-oficial-2026-12-12.md)
        "expediente_inicio": "TEXT NOT NULL DEFAULT '08:00'",
        "expediente_fim": "TEXT NOT NULL DEFAULT '17:00'",
        "edital_site": "TEXT NOT NULL DEFAULT ''",
        "par_fluxo_sete_etapas": "TEXT NOT NULL DEFAULT 'obrigatorio'",
        "par_linhas_folha": "TEXT NOT NULL DEFAULT '40'",
        "par_colunas_linha": "TEXT NOT NULL DEFAULT '90'",
        # versão 5: cadastro da serventia alinhado ao Justiça Aberta (CNJ, Prov. 218/2026)
        "cnpj": "TEXT NOT NULL DEFAULT ''",
        "ja_denominacao_padrao": "TEXT NOT NULL DEFAULT ''",
        "ja_situacao_serventia": "TEXT NOT NULL DEFAULT 'provida'",
        "ja_data_instalacao": "TEXT NOT NULL DEFAULT ''",
        "cep": "TEXT NOT NULL DEFAULT ''",
        "bairro": "TEXT NOT NULL DEFAULT ''",
        "comarca": "TEXT NOT NULL DEFAULT ''",
        "distrito": "TEXT NOT NULL DEFAULT ''",
        "telefone": "TEXT NOT NULL DEFAULT ''",
        "email": "TEXT NOT NULL DEFAULT ''",
        "site": "TEXT NOT NULL DEFAULT ''",
        "horario_funcionamento": "TEXT NOT NULL DEFAULT ''",
        "oficial_cpf": "TEXT NOT NULL DEFAULT ''",
        "ja_situacao_responsavel": "TEXT NOT NULL DEFAULT 'titular'",
        "oficial_ato": "TEXT NOT NULL DEFAULT ''",
        "oficial_inicio": "TEXT NOT NULL DEFAULT ''",
        "ja_unidade_interligada": "TEXT NOT NULL DEFAULT ''",
        "ja_conferido_em": "TEXT NOT NULL DEFAULT ''",
        "ja_conferido_por": "TEXT NOT NULL DEFAULT ''",
        "ja_ultima_consulta": "TEXT NOT NULL DEFAULT ''",
    },
    "usuarios": {
        "permissoes_mais": "TEXT NOT NULL DEFAULT ''",
        "permissoes_menos": "TEXT NOT NULL DEFAULT ''",
    },
    "tabela_emolumentos": {
        "servico": "TEXT NOT NULL DEFAULT ''",
        "funaf": "INTEGER NOT NULL DEFAULT 0",
        "unidade": "TEXT NOT NULL DEFAULT ''",
        "variante": "TEXT NOT NULL DEFAULT ''",
        "tabela": "TEXT NOT NULL DEFAULT ''",
        "item": "TEXT NOT NULL DEFAULT ''",
    },
    "atos": {
        "memoria": "TEXT NOT NULL DEFAULT ''",
        "motivo_isencao": "INTEGER",
        "opcoes_cobranca": "TEXT NOT NULL DEFAULT '{}'",
        "postergado_quitado_por": "INTEGER",
    },
    "selos_lotes": {
        "quantidade": "INTEGER NOT NULL DEFAULT 0",
        "isento": "INTEGER NOT NULL DEFAULT 0",
        "lote_siex": "TEXT NOT NULL DEFAULT ''",
    },
    "selos": {
        "isento": "INTEGER NOT NULL DEFAULT 0",
        "servico": "TEXT NOT NULL DEFAULT ''",
        "status_siex": "INTEGER",
        "objeto": "TEXT NOT NULL DEFAULT ''",
        "lancamentos": "TEXT NOT NULL DEFAULT ''",
        "motivo_isencao": "INTEGER",
        "siex_erro": "TEXT NOT NULL DEFAULT ''",
        "siex_lote": "TEXT NOT NULL DEFAULT ''",
        "ordem": "INTEGER NOT NULL DEFAULT 0",
    },
    # versão 3: dados do tomador da nota fiscal e da ficha de firma (CN TJRN, art. 566)
    "pessoas": {
        "cep": "TEXT NOT NULL DEFAULT ''",
        "logradouro": "TEXT NOT NULL DEFAULT ''",
        "numero_end": "TEXT NOT NULL DEFAULT ''",
        "complemento": "TEXT NOT NULL DEFAULT ''",
        "bairro": "TEXT NOT NULL DEFAULT ''",
        "municipio": "TEXT NOT NULL DEFAULT ''",
        "uf": "TEXT NOT NULL DEFAULT ''",
        "filiacao": "TEXT NOT NULL DEFAULT ''",  # legado: campo único, não é mais usado (ver filiacao_pai/filiacao_mae)
        "filiacao_pai": "TEXT NOT NULL DEFAULT ''",
        "filiacao_mae": "TEXT NOT NULL DEFAULT ''",
        "rg_orgao": "TEXT NOT NULL DEFAULT ''",
        "rg_emissao": "TEXT NOT NULL DEFAULT ''",
    },
}

ESQUEMA_V2 = r"""
CREATE TABLE IF NOT EXISTS serventia_substitutos (
    id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL,
    cpf TEXT NOT NULL DEFAULT '',
    cargo TEXT NOT NULL DEFAULT 'substituto',
    ato_designacao TEXT NOT NULL DEFAULT '',
    inicio TEXT NOT NULL DEFAULT '',
    fim TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS justica_aberta_envios (
    id INTEGER PRIMARY KEY,
    tipo TEXT NOT NULL,
    referencia TEXT NOT NULL,
    lancado_em TEXT NOT NULL,
    usuario_id INTEGER,
    resumo TEXT NOT NULL DEFAULT '{}',
    observacao TEXT NOT NULL DEFAULT '',
    UNIQUE (tipo, referencia)
);
CREATE TABLE IF NOT EXISTS selo_eventos (
    id INTEGER PRIMARY KEY,
    selo_id INTEGER NOT NULL REFERENCES selos(id),
    quando TEXT NOT NULL,
    operacao TEXT NOT NULL,
    status_siex INTEGER,
    valido INTEGER,
    mensagem TEXT NOT NULL DEFAULT '',
    requisicao TEXT NOT NULL DEFAULT '',
    resposta TEXT NOT NULL DEFAULT '',
    usuario_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_selo_eventos ON selo_eventos(selo_id);
CREATE INDEX IF NOT EXISTS idx_tabela_servico ON tabela_emolumentos(servico, versao);

-- versão 3: balcão de firmas e autenticações
CREATE TABLE IF NOT EXISTS atendimentos (
    id INTEGER PRIMARY KEY,
    protocolo_id INTEGER NOT NULL UNIQUE REFERENCES protocolos(id),
    pessoa_id INTEGER NOT NULL REFERENCES pessoas(id),
    situacao TEXT NOT NULL DEFAULT 'aberto',
    pedido TEXT NOT NULL DEFAULT '{}',
    previa_total INTEGER NOT NULL DEFAULT 0,
    previa_confirmada_em TEXT,
    rascunho TEXT NOT NULL DEFAULT '',
    aberto_em TEXT NOT NULL,
    aberto_por INTEGER,
    encerrado_em TEXT,
    encerrado_por INTEGER
);
CREATE INDEX IF NOT EXISTS idx_atendimentos_situacao ON atendimentos(situacao);

CREATE TABLE IF NOT EXISTS cartoes_autografo (
    id INTEGER PRIMARY KEY,
    numero INTEGER NOT NULL UNIQUE,
    pessoa_id INTEGER NOT NULL REFERENCES pessoas(id),
    situacao TEXT NOT NULL DEFAULT 'ativo',
    doc_tipo TEXT NOT NULL DEFAULT '',
    doc_numero TEXT NOT NULL DEFAULT '',
    doc_orgao TEXT NOT NULL DEFAULT '',
    doc_emissao TEXT NOT NULL DEFAULT '',
    entregue_em TEXT NOT NULL,
    deficiencia_visual INTEGER NOT NULL DEFAULT 0,
    digital_coletada INTEGER NOT NULL DEFAULT 0,
    requisitos TEXT NOT NULL DEFAULT '{}',
    observacao TEXT NOT NULL DEFAULT '',
    atendimento_id INTEGER REFERENCES atendimentos(id),
    ato_id INTEGER REFERENCES atos(id),
    conferido_por INTEGER,
    criado_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cartoes_pessoa ON cartoes_autografo(pessoa_id);

CREATE TABLE IF NOT EXISTS termos_comparecimento (
    id INTEGER PRIMARY KEY,
    numero INTEGER NOT NULL UNIQUE,
    livro TEXT NOT NULL,
    folha TEXT NOT NULL,
    atendimento_id INTEGER NOT NULL REFERENCES atendimentos(id),
    ato_id INTEGER REFERENCES atos(id),
    cartao_id INTEGER NOT NULL REFERENCES cartoes_autografo(id),
    pessoa_id INTEGER NOT NULL REFERENCES pessoas(id),
    natureza TEXT NOT NULL,
    documento TEXT NOT NULL DEFAULT '',
    dados TEXT NOT NULL DEFAULT '{}',
    situacao TEXT NOT NULL DEFAULT 'aguardando_assinatura',
    lavrado_em TEXT NOT NULL,
    assinado_em TEXT,
    usuario_id INTEGER
);

CREATE TABLE IF NOT EXISTS digitalizacoes (
    id INTEGER PRIMARY KEY,
    atendimento_id INTEGER REFERENCES atendimentos(id),
    ato_id INTEGER REFERENCES atos(id),
    cartao_id INTEGER REFERENCES cartoes_autografo(id),
    finalidade TEXT NOT NULL,
    nome TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    tamanho INTEGER NOT NULL,
    tipo TEXT NOT NULL,
    caminho TEXT NOT NULL,
    enviado_por INTEGER,
    enviado_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_digitalizacoes_atendimento ON digitalizacoes(atendimento_id);

-- versão 4: nota fiscal de serviço e Livro Diário Auxiliar da Receita e da Despesa
CREATE TABLE IF NOT EXISTS nfse (
    id INTEGER PRIMARY KEY,
    numero INTEGER NOT NULL,
    serie TEXT NOT NULL,
    protocolo_id INTEGER NOT NULL REFERENCES protocolos(id),
    ato_id INTEGER REFERENCES atos(id),
    ambiente TEXT NOT NULL,
    situacao TEXT NOT NULL DEFAULT 'emitida',
    competencia TEXT NOT NULL,
    emitida_em TEXT NOT NULL,
    emitente_tipo TEXT NOT NULL,
    emitente_doc TEXT NOT NULL,
    tec_cnpj TEXT NOT NULL DEFAULT '',
    tomador_nome TEXT NOT NULL DEFAULT '',
    tomador_doc TEXT NOT NULL DEFAULT '',
    descricao TEXT NOT NULL,
    valor_servico INTEGER NOT NULL,
    valor_repasses INTEGER NOT NULL DEFAULT 0,
    aliquota_iss REAL NOT NULL DEFAULT 0,
    valor_iss INTEGER NOT NULL DEFAULT 0,
    ibs_pct REAL NOT NULL DEFAULT 0,
    cbs_pct REAL NOT NULL DEFAULT 0,
    valor_ibs INTEGER NOT NULL DEFAULT 0,
    valor_cbs INTEGER NOT NULL DEFAULT 0,
    chave TEXT NOT NULL,
    xml TEXT NOT NULL,
    hash TEXT NOT NULL,
    selo_codigo TEXT NOT NULL DEFAULT '',
    cancelada_em TEXT,
    cancelamento_motivo TEXT NOT NULL DEFAULT '',
    usuario_id INTEGER,
    UNIQUE (ambiente, serie, numero)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_nfse_ato_ativa ON nfse(ato_id) WHERE situacao = 'emitida' AND ato_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_nfse_protocolo ON nfse(protocolo_id);

CREATE TABLE IF NOT EXISTS livro_despesas (
    id INTEGER PRIMARY KEY,
    data TEXT NOT NULL,
    categoria TEXT NOT NULL,
    descricao TEXT NOT NULL,
    fornecedor TEXT NOT NULL DEFAULT '',
    comprovante TEXT NOT NULL DEFAULT '',
    valor INTEGER NOT NULL,
    dedutivel_ir INTEGER NOT NULL DEFAULT 1,
    estorno_de INTEGER REFERENCES livro_despesas(id),
    motivo TEXT NOT NULL DEFAULT '',
    usuario_id INTEGER,
    criado_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_livro_despesas_data ON livro_despesas(data);
CREATE TRIGGER IF NOT EXISTS livro_despesas_sem_delete BEFORE DELETE ON livro_despesas
BEGIN SELECT RAISE(ABORT, 'despesa não se apaga: lance um estorno'); END;
CREATE TRIGGER IF NOT EXISTS livro_despesas_sem_update BEFORE UPDATE ON livro_despesas
BEGIN SELECT RAISE(ABORT, 'despesa não se altera: lance um estorno e um novo lançamento'); END;

-- versão 4, onda 1: motor de procedimento (o protocolo atual é o Pedido; ver docs/03)
CREATE VIEW IF NOT EXISTS pedidos AS SELECT * FROM protocolos;

CREATE TABLE IF NOT EXISTS procedimentos (
    id INTEGER PRIMARY KEY,
    pedido_id INTEGER NOT NULL REFERENCES protocolos(id),
    ato_id INTEGER NOT NULL UNIQUE REFERENCES atos(id),
    atribuicao TEXT NOT NULL,
    tipo TEXT NOT NULL,
    numero_juridico TEXT NOT NULL,
    responsavel_id INTEGER REFERENCES usuarios(id),
    rodada INTEGER NOT NULL DEFAULT 1,
    entrega_em TEXT,
    entregue_nome TEXT NOT NULL DEFAULT '',
    entregue_documento TEXT NOT NULL DEFAULT '',
    entregue_por INTEGER,
    pai_id INTEGER REFERENCES procedimentos(id),
    encerramento TEXT NOT NULL DEFAULT '',
    encerramento_causa TEXT NOT NULL DEFAULT '',
    encerrado_em TEXT,
    avisado_em TEXT,
    avisado_canal TEXT NOT NULL DEFAULT '',
    apto_em TEXT,
    qualificacao_ok_rodada INTEGER NOT NULL DEFAULT 0,
    criado_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_proc_pedido ON procedimentos(pedido_id);

CREATE TABLE IF NOT EXISTS procedimento_eventos (
    id INTEGER PRIMARY KEY,
    procedimento_id INTEGER NOT NULL REFERENCES procedimentos(id),
    quando TEXT NOT NULL,
    usuario_id INTEGER,
    evento TEXT NOT NULL,
    detalhes TEXT NOT NULL DEFAULT ''
);
CREATE TRIGGER IF NOT EXISTS proc_eventos_sem_update BEFORE UPDATE ON procedimento_eventos BEGIN SELECT RAISE(ABORT, 'histórico somente inclusão'); END;
CREATE TRIGGER IF NOT EXISTS proc_eventos_sem_delete BEFORE DELETE ON procedimento_eventos BEGIN SELECT RAISE(ABORT, 'histórico somente inclusão'); END;

CREATE TABLE IF NOT EXISTS prazos (
    id INTEGER PRIMARY KEY,
    procedimento_id INTEGER NOT NULL REFERENCES procedimentos(id),
    chave TEXT NOT NULL,
    tipo TEXT NOT NULL,
    base_legal TEXT NOT NULL DEFAULT '',
    inicio TEXT NOT NULL,
    fim TEXT NOT NULL,
    regra TEXT NOT NULL DEFAULT '',
    cumprido_em TEXT,
    cumprido_por INTEGER,
    UNIQUE (procedimento_id, chave)
);

CREATE TABLE IF NOT EXISTS tarefas (
    id INTEGER PRIMARY KEY,
    procedimento_id INTEGER NOT NULL REFERENCES procedimentos(id),
    chave TEXT NOT NULL,
    titulo TEXT NOT NULL,
    papel TEXT NOT NULL,
    pessoa_id INTEGER REFERENCES usuarios(id),
    vencimento TEXT,
    situacao TEXT NOT NULL DEFAULT 'aberta',
    criada_em TEXT NOT NULL,
    concluida_em TEXT,
    UNIQUE (procedimento_id, chave)
);
CREATE INDEX IF NOT EXISTS idx_tarefas_situacao ON tarefas(situacao, papel);

CREATE TABLE IF NOT EXISTS exigencias (
    id INTEGER PRIMARY KEY,
    procedimento_id INTEGER NOT NULL REFERENCES procedimentos(id),
    rodada INTEGER NOT NULL,
    item TEXT NOT NULL,
    fundamento TEXT NOT NULL,
    justificativa TEXT NOT NULL DEFAULT '',
    prazo_ate TEXT,
    situacao TEXT NOT NULL DEFAULT 'aberta',
    formulada_por INTEGER,
    formulada_em TEXT NOT NULL,
    resolvida_por INTEGER,
    resolvida_em TEXT,
    observacao TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_exigencias_proc ON exigencias(procedimento_id);

-- ===== ondas 0 a 7 =====
CREATE TABLE IF NOT EXISTS livro_volumes (
    id INTEGER PRIMARY KEY,
    chave TEXT NOT NULL,
    volume INTEGER NOT NULL,
    tipo TEXT NOT NULL,
    folhas INTEGER NOT NULL DEFAULT 0,
    lavrado_em TEXT NOT NULL,
    usuario_id INTEGER,
    UNIQUE (chave, volume, tipo)
);
CREATE TABLE IF NOT EXISTS documentos (
    id INTEGER PRIMARY KEY,
    procedimento_id INTEGER REFERENCES procedimentos(id),
    pessoa_id INTEGER REFERENCES pessoas(id),
    nome TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    tamanho INTEGER NOT NULL,
    tipo TEXT NOT NULL,
    caminho TEXT NOT NULL,
    face TEXT NOT NULL DEFAULT 'unica',
    conferencia TEXT NOT NULL DEFAULT 'nao_conferido',
    conferido_por INTEGER,
    enviado_por INTEGER,
    enviado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS representacoes (
    id INTEGER PRIMARY KEY,
    representado_id INTEGER NOT NULL REFERENCES pessoas(id),
    representante_id INTEGER NOT NULL REFERENCES pessoas(id),
    tipo TEXT NOT NULL,
    poderes TEXT NOT NULL DEFAULT '',
    documento TEXT NOT NULL DEFAULT '',
    validade TEXT,
    revogada_em TEXT,
    criado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS participacoes (
    id INTEGER PRIMARY KEY,
    procedimento_id INTEGER NOT NULL REFERENCES procedimentos(id),
    pessoa_id INTEGER NOT NULL REFERENCES pessoas(id),
    papel TEXT NOT NULL,
    representante_id INTEGER REFERENCES pessoas(id),
    snapshot TEXT NOT NULL,
    criado_em TEXT NOT NULL,
    criado_por INTEGER
);
CREATE TABLE IF NOT EXISTS minutas (
    id INTEGER PRIMARY KEY,
    procedimento_id INTEGER NOT NULL REFERENCES procedimentos(id),
    versao INTEGER NOT NULL,
    texto TEXT NOT NULL,
    autor_id INTEGER,
    criada_em TEXT NOT NULL,
    base_marca INTEGER NOT NULL DEFAULT 0,
    aprovada_por INTEGER,
    aprovada_em TEXT,
    UNIQUE (procedimento_id, versao)
);
CREATE TABLE IF NOT EXISTS modelos_minuta (
    id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL UNIQUE,
    atribuicao TEXT NOT NULL,
    tipo_ato TEXT NOT NULL DEFAULT '',
    texto TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS duvidas (
    id INTEGER PRIMARY KEY,
    procedimento_id INTEGER NOT NULL REFERENCES procedimentos(id),
    suscitada_em TEXT NOT NULL,
    suscitada_por INTEGER,
    juizo TEXT NOT NULL DEFAULT '',
    remessa_em TEXT,
    decisao TEXT NOT NULL DEFAULT '',
    decidida_em TEXT,
    observacao TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS encerramentos_diarios (
    id INTEGER PRIMARY KEY,
    livro TEXT NOT NULL,
    data TEXT NOT NULL,
    total_titulos INTEGER NOT NULL,
    primeiro TEXT NOT NULL DEFAULT '',
    ultimo TEXT NOT NULL DEFAULT '',
    lavrado_em TEXT NOT NULL,
    usuario_id INTEGER,
    UNIQUE (livro, data)
);
CREATE TABLE IF NOT EXISTS devolucoes (
    id INTEGER PRIMARY KEY,
    procedimento_id INTEGER NOT NULL REFERENCES procedimentos(id),
    valor INTEGER NOT NULL,
    motivo TEXT NOT NULL,
    base_legal TEXT NOT NULL DEFAULT '',
    registrada_em TEXT NOT NULL,
    registrada_por INTEGER,
    paga_em TEXT
);
CREATE TABLE IF NOT EXISTS intimacoes (
    id INTEGER PRIMARY KEY,
    procedimento_id INTEGER NOT NULL REFERENCES procedimentos(id),
    tipo TEXT NOT NULL,
    expedida_em TEXT NOT NULL,
    rastreio TEXT NOT NULL DEFAULT '',
    retorno TEXT NOT NULL DEFAULT '',
    retorno_em TEXT,
    motivo_edital TEXT NOT NULL DEFAULT '',
    publicado_em TEXT,
    usuario_id INTEGER
);
CREATE TABLE IF NOT EXISTS repasses (
    id INTEGER PRIMARY KEY,
    procedimento_id INTEGER NOT NULL REFERENCES procedimentos(id),
    credor TEXT NOT NULL,
    valor INTEGER NOT NULL,
    prazo_ate TEXT NOT NULL,
    repassado_em TEXT,
    comprovante TEXT NOT NULL DEFAULT '',
    usuario_id INTEGER
);
CREATE TABLE IF NOT EXISTS sustacoes (
    id INTEGER PRIMARY KEY,
    procedimento_id INTEGER NOT NULL REFERENCES procedimentos(id),
    ordem TEXT NOT NULL,
    inicio TEXT NOT NULL,
    fim TEXT,
    resultado TEXT NOT NULL DEFAULT '',
    usuario_id INTEGER
);
CREATE TABLE IF NOT EXISTS lotes_titulos (
    id INTEGER PRIMARY KEY,
    nome_arquivo TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    recebido_em TEXT NOT NULL,
    usuario_id INTEGER,
    total INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS lote_itens (
    id INTEGER PRIMARY KEY,
    lote_id INTEGER NOT NULL REFERENCES lotes_titulos(id),
    linha INTEGER NOT NULL,
    dados TEXT NOT NULL,
    erro TEXT NOT NULL DEFAULT '',
    ato_id INTEGER REFERENCES atos(id)
);
CREATE TABLE IF NOT EXISTS agenda (
    id INTEGER PRIMARY KEY,
    inicio TEXT NOT NULL,
    fim TEXT NOT NULL,
    responsavel_id INTEGER NOT NULL REFERENCES usuarios(id),
    titulo TEXT NOT NULL,
    pessoa_nome TEXT NOT NULL DEFAULT '',
    procedimento_id INTEGER REFERENCES procedimentos(id),
    situacao TEXT NOT NULL DEFAULT 'agendado',
    criado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS verificacoes (
    id INTEGER PRIMARY KEY,
    procedimento_id INTEGER NOT NULL REFERENCES procedimentos(id),
    tipo TEXT NOT NULL,
    resultado TEXT NOT NULL DEFAULT '',
    realizada_em TEXT,
    validade_ate TEXT,
    realizada_por INTEGER
);
CREATE TABLE IF NOT EXISTS pld (
    id INTEGER PRIMARY KEY,
    procedimento_id INTEGER NOT NULL UNIQUE REFERENCES procedimentos(id),
    beneficiario_final TEXT NOT NULL,
    pep INTEGER NOT NULL DEFAULT 0,
    risco TEXT NOT NULL,
    meio_pagamento TEXT NOT NULL DEFAULT '',
    comunicar_coaf INTEGER NOT NULL DEFAULT 0,
    coaf_protocolo TEXT NOT NULL DEFAULT '',
    aprovado_por INTEGER,
    aprovado_em TEXT,
    registrado_por INTEGER,
    registrado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS traslados (
    id INTEGER PRIMARY KEY,
    procedimento_id INTEGER NOT NULL REFERENCES procedimentos(id),
    numero INTEGER NOT NULL,
    tipo TEXT NOT NULL,
    emitido_em TEXT NOT NULL,
    entregue_a TEXT NOT NULL DEFAULT '',
    usuario_id INTEGER
);
CREATE TABLE IF NOT EXISTS habilitacoes (
    id INTEGER PRIMARY KEY,
    procedimento_id INTEGER NOT NULL UNIQUE REFERENCES procedimentos(id),
    nubente1 TEXT NOT NULL,
    nubente2 TEXT NOT NULL,
    gratuita INTEGER NOT NULL DEFAULT 0,
    edital_em TEXT,
    oposicao_ate TEXT,
    oposicao TEXT NOT NULL DEFAULT '',
    decisao TEXT NOT NULL DEFAULT '',
    certidao_em TEXT,
    valida_ate TEXT,
    criada_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS anotacoes (
    id INTEGER PRIMARY KEY,
    registro_ato_id INTEGER REFERENCES atos(id),
    origem_ato_id INTEGER NOT NULL REFERENCES atos(id),
    destino TEXT NOT NULL,
    texto TEXT NOT NULL,
    criada_em TEXT NOT NULL,
    feita_em TEXT,
    comunicada_em TEXT,
    UNIQUE (origem_ato_id, destino)
);
CREATE TABLE IF NOT EXISTS diligencias (
    id INTEGER PRIMARY KEY,
    procedimento_id INTEGER NOT NULL REFERENCES procedimentos(id),
    tentativa INTEGER NOT NULL,
    quando TEXT NOT NULL,
    endereco TEXT NOT NULL DEFAULT '',
    resultado TEXT NOT NULL,
    observacao TEXT NOT NULL DEFAULT '',
    agente_id INTEGER
);
CREATE TABLE IF NOT EXISTS entidades (
    id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL,
    cnpj TEXT NOT NULL DEFAULT '',
    sede TEXT NOT NULL DEFAULT '',
    finalidade TEXT NOT NULL DEFAULT '',
    registro_ato_id INTEGER REFERENCES atos(id),
    situacao TEXT NOT NULL DEFAULT 'ativa',
    criada_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS diretoria (
    id INTEGER PRIMARY KEY,
    entidade_id INTEGER NOT NULL REFERENCES entidades(id),
    nome TEXT NOT NULL,
    documento TEXT NOT NULL DEFAULT '',
    cargo TEXT NOT NULL,
    inicio TEXT NOT NULL,
    fim TEXT NOT NULL,
    ato_id INTEGER REFERENCES atos(id)
);
CREATE TABLE IF NOT EXISTS indices (
    id INTEGER PRIMARY KEY,
    atribuicao TEXT NOT NULL,
    ato_id INTEGER NOT NULL REFERENCES atos(id),
    nome TEXT NOT NULL,
    documento TEXT NOT NULL DEFAULT '',
    papel TEXT NOT NULL DEFAULT '',
    referencia TEXT NOT NULL DEFAULT '',
    criado_em TEXT NOT NULL,
    UNIQUE (ato_id, nome, papel)
);
CREATE INDEX IF NOT EXISTS idx_indices_nome ON indices(atribuicao, nome COLLATE NOCASE);
CREATE TABLE IF NOT EXISTS assinaturas (
    id INTEGER PRIMARY KEY,
    procedimento_id INTEGER REFERENCES procedimentos(id),
    documento TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    tipo TEXT NOT NULL,
    assinatura TEXT NOT NULL,
    assinada_por INTEGER,
    assinada_em TEXT NOT NULL
);
-- credenciais das centrais cadastradas na tela (cifradas com a chave local; o ambiente do sistema continua valendo primeiro)
CREATE TABLE IF NOT EXISTS credenciais_centrais (
    sigla TEXT NOT NULL,
    campo TEXT NOT NULL,
    valor TEXT NOT NULL DEFAULT '',
    atualizado_em TEXT NOT NULL,
    PRIMARY KEY (sigla, campo)
);
CREATE TABLE IF NOT EXISTS centrais_config (
    sigla TEXT PRIMARY KEY,
    ambiente TEXT NOT NULL DEFAULT 'simulado',
    credencial_ok INTEGER NOT NULL DEFAULT 0,
    homologacao_testada_em TEXT,
    atualizado_em TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS feriados (
    data TEXT PRIMARY KEY,
    descricao TEXT NOT NULL,
    tipo TEXT NOT NULL DEFAULT 'municipal',
    criado_em TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS livro_termos (
    id INTEGER PRIMARY KEY,
    ano INTEGER NOT NULL,
    tipo TEXT NOT NULL,
    numero_livro TEXT NOT NULL DEFAULT '',
    folhas INTEGER NOT NULL DEFAULT 0,
    lavrado_em TEXT NOT NULL,
    usuario_id INTEGER,
    UNIQUE (ano, tipo)
);
"""


COLUNAS_V3 = {"procedimentos": {"qualificacao_ok_rodada": "INTEGER NOT NULL DEFAULT 0"},
              "atendimentos": {"signatarios": "TEXT NOT NULL DEFAULT '[]'"}}
ESQUEMA_V3 = r"""
CREATE TABLE IF NOT EXISTS qualificacao_itens (
    id INTEGER PRIMARY KEY,
    procedimento_id INTEGER NOT NULL REFERENCES procedimentos(id),
    rodada INTEGER NOT NULL,
    item_id TEXT NOT NULL,
    estado TEXT NOT NULL DEFAULT '',
    observacao TEXT NOT NULL DEFAULT '',
    marcado_por INTEGER REFERENCES usuarios(id),
    marcado_em TEXT,
    UNIQUE(procedimento_id, rodada, item_id)
);
CREATE TABLE IF NOT EXISTS notas_lavraturas (
    id INTEGER PRIMARY KEY,
    ato_id INTEGER NOT NULL UNIQUE REFERENCES atos(id),
    livro_chave TEXT NOT NULL,
    volume INTEGER NOT NULL,
    folha_inicial INTEGER NOT NULL,
    folha_final INTEGER NOT NULL,
    numero INTEGER NOT NULL,
    texto TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    lavrado_em TEXT NOT NULL,
    usuario_id INTEGER
);
CREATE TRIGGER IF NOT EXISTS notas_lavraturas_sem_update BEFORE UPDATE ON notas_lavraturas
BEGIN SELECT RAISE(ABORT, 'ato lavrado no livro não se altera: lavre escritura de retificação'); END;
CREATE TABLE IF NOT EXISTS notas_traslados (
    id INTEGER PRIMARY KEY,
    ato_id INTEGER NOT NULL REFERENCES atos(id),
    numero INTEGER NOT NULL,
    tipo TEXT NOT NULL,
    entregue_a TEXT NOT NULL DEFAULT '',
    sha256_texto TEXT NOT NULL,
    emitido_em TEXT NOT NULL,
    usuario_id INTEGER
);
CREATE TABLE IF NOT EXISTS obrigacoes_config (
    id TEXT PRIMARY KEY,
    modo TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS obrigacoes_registro (
    id INTEGER PRIMARY KEY,
    ato_id INTEGER NOT NULL REFERENCES atos(id),
    obrigacao_id TEXT NOT NULL,
    chave TEXT NOT NULL DEFAULT '',
    rotulo TEXT NOT NULL DEFAULT '',
    resultado TEXT NOT NULL,
    qtd INTEGER NOT NULL DEFAULT 0,
    resumo TEXT NOT NULL DEFAULT '',
    observacao TEXT NOT NULL DEFAULT '',
    usuario_id INTEGER,
    realizada_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_obrig_reg ON obrigacoes_registro(ato_id, obrigacao_id, chave);
CREATE TRIGGER IF NOT EXISTS obrigacoes_registro_sem_update BEFORE UPDATE ON obrigacoes_registro
BEGIN SELECT RAISE(ABORT, 'a pesquisa registrada não se altera: faça nova pesquisa'); END;
CREATE TRIGGER IF NOT EXISTS obrigacoes_registro_sem_delete BEFORE DELETE ON obrigacoes_registro
BEGIN SELECT RAISE(ABORT, 'a pesquisa registrada não se exclui'); END;

-- fluxo único em 7 etapas: marcos de cada etapa por procedimento, escolha dos signatários, selos reservados, espaço do ato e digitalização
CREATE TABLE IF NOT EXISTS fluxo (
    procedimento_id INTEGER PRIMARY KEY REFERENCES procedimentos(id),
    etapa1_em TEXT, etapa1_por INTEGER,
    precota INTEGER NOT NULL DEFAULT 0,
    etapa2_em TEXT, etapa2_por INTEGER,
    etapa4_em TEXT, etapa4_por INTEGER,
    signatarios TEXT NOT NULL DEFAULT '[]',
    selos_reservados TEXT NOT NULL DEFAULT '[]',
    impresso_em TEXT, impresso_por INTEGER,
    linha_inicial INTEGER NOT NULL DEFAULT 0,
    linhas_devidas INTEGER NOT NULL DEFAULT 0,
    folhas_devidas INTEGER NOT NULL DEFAULT 0,
    digitalizacao_em TEXT, digitalizacao_por INTEGER,
    digitalizacao_documento INTEGER REFERENCES documentos(id),
    digitalizacao_resultado TEXT NOT NULL DEFAULT '',
    pronto_em TEXT, pronto_por INTEGER,
    entrega_forma TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS contraditorios (
    id INTEGER PRIMARY KEY,
    procedimento_id INTEGER NOT NULL REFERENCES procedimentos(id),
    matricula INTEGER NOT NULL,
    cadastrado_em TEXT NOT NULL,
    cadastrado_por INTEGER,
    aviso TEXT NOT NULL DEFAULT '',
    UNIQUE (procedimento_id, matricula)
);
"""


def _colunas(con: sqlite3.Connection, tabela: str) -> set[str]:
    return {r[1] for r in con.execute(f"PRAGMA table_info({tabela})")}


def criar_esquema(con: sqlite3.Connection) -> None:
    con.executescript(ESQUEMA)
    for tabela, cols in COLUNAS_V2.items():
        existentes = _colunas(con, tabela)
        for nome, decl in cols.items():
            if nome not in existentes:
                con.execute(f"ALTER TABLE {tabela} ADD COLUMN {nome} {decl}")
    con.executescript(ESQUEMA_V2)
    for tabela, cols in COLUNAS_V3.items():
        existentes = _colunas(con, tabela)
        for nome, decl in cols.items():
            if nome not in existentes:
                con.execute(f"ALTER TABLE {tabela} ADD COLUMN {nome} {decl}")
    con.executescript(ESQUEMA_V3)
    _migrar_filiacao(con)
    _indices_numeracao(con)


def _indices_numeracao(con: sqlite3.Connection) -> None:
    """Restrições de unicidade da numeração. Em bancos antigos com número repetido o índice não é criado (o auditor da numeração aponta)."""
    for nome, sql in (("uq_traslados_num", "CREATE UNIQUE INDEX IF NOT EXISTS uq_traslados_num ON traslados(procedimento_id, numero)"),
                      ("uq_notas_traslados_num", "CREATE UNIQUE INDEX IF NOT EXISTS uq_notas_traslados_num ON notas_traslados(ato_id, numero)")):
        try:
            con.execute(sql)
        except sqlite3.IntegrityError:
            pass


def _migrar_filiacao(con: sqlite3.Connection) -> None:
    """Filiação sempre em pai e mãe separados: o campo único antigo é dividido uma vez (idempotente)."""
    from . import validacao
    for r in con.execute("SELECT id, filiacao FROM pessoas WHERE filiacao != '' AND filiacao_pai = '' AND filiacao_mae = ''").fetchall():
        pai, mae = validacao.dividir_filiacao(r["filiacao"])
        con.execute("UPDATE pessoas SET filiacao_pai = ?, filiacao_mae = ? WHERE id = ?", (pai, mae, r["id"]))
    # fichas de firma ainda em elaboração (assistente de Notas) guardavam "dep_filiacao"
    import json
    for r in con.execute("SELECT id, dados FROM atos WHERE tipo = 'NOT-FICHA' AND dados LIKE '%dep_filiacao%'").fetchall():
        d = json.loads(r["dados"] or "{}")
        if "dep_filiacao" in d:
            pai, mae = validacao.dividir_filiacao(d.pop("dep_filiacao"))
            d.setdefault("dep_pai", pai)
            d.setdefault("dep_mae", mae)
            con.execute("UPDATE atos SET dados = ? WHERE id = ?", (json.dumps(d, ensure_ascii=False), r["id"]))


@contextmanager
def transacao(con: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Transação explícita. BEGIN IMMEDIATE evita duas numerações concorrentes iguais."""
    if con.in_transaction:
        yield con
        return
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    else:
        con.execute("COMMIT")


def proximo_numero(con: sqlite3.Connection, chave: str) -> int:
    """Número sequencial contínuo (livros, protocolos). Deve rodar dentro de transacao(). Ver cartorio/numeracao.py."""
    from . import numeracao
    return numeracao.proximo(con, chave)


def um(con: sqlite3.Connection, sql: str, *args) -> sqlite3.Row | None:
    return con.execute(sql, args).fetchone()


def todos(con: sqlite3.Connection, sql: str, *args) -> list[sqlite3.Row]:
    return con.execute(sql, args).fetchall()
