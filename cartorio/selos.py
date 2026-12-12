"""Estoque e utilização de selos digitais do TJRN (CN TJRN, arts. 110 a 121-N; manual SIEX 2.7).

- O selo tem 23 caracteres: RN + ano (4) + isento (1) + CNS (6) + sequencial (7) + 3 letras.
- Há dois tipos (CN TJRN, arts. 121-G, III, e 121-K): Selo Normal e Selo Isento. O tipo vem no próprio número.
- Cada ato recebe o seu selo; selo utilizado não pode ser reaproveitado (art. 121-C).
- O selo é vinculado ao ato e ao protocolo; o caixa é encontrado pelas alocações do pagamento,
  nunca por um campo fixo no selo.
"""
from __future__ import annotations

import hashlib
import hmac
import re
from datetime import date

from .config import config
from .db import agora, todos, um

TIPOS_SELO = ["Normal", "Isento"]
SITUACOES = {"disponivel": "Disponível", "reservado": "Reservado (minuta)", "utilizado": "Utilizado", "cancelado": "Cancelado"}
TRANSMISSAO = {"nao_enviado": "Não enviado", "simulado": "Simulado (não enviado ao TJRN)", "pendente": "Pendente de transmissão",
               "transmitido": "Transmitido ao SIEX", "erro": "Recusado pelo SIEX"}
# Motivos de cancelamento do selo (cancelarLote, manual SIEX 2.7; CN TJRN, art. 121-E)
MOTIVOS_CANCELAMENTO = {1: "Selo não utilizado (extravio, dano ou inutilização)", 2: "Nulidade do ato", 3: "Falha técnica"}
FORMATO = re.compile(r"^RN(\d{4})([01])(\d{6})(\d{7})([A-Z]{3})$")
URL_CONSULTA = ("https://selodigital.tjrn.jus.br/siex/siexnet?visaoId=tjdf.siex.cadastro.consulta.apresentacao."
                "VisaoConsultaPorCodigoNaInternet&idDoIndice=7&comando=abrirConsultaComCodigo&codigo={codigo}")


def formato_valido(codigo: str) -> bool:
    return bool(FORMATO.match((codigo or "").strip().upper()))


def partes_do_codigo(codigo: str) -> dict | None:
    m = FORMATO.match((codigo or "").strip().upper())
    if not m:
        return None
    return {"ano": int(m.group(1)), "isento": m.group(2) == "1", "cns": m.group(3), "sequencial": int(m.group(4))}


def cns_digitos(cns: str) -> str:
    return re.sub(r"\D", "", cns or "")[:6]


def url_consulta(codigo: str) -> str:
    return URL_CONSULTA.format(codigo=codigo)


def codigo_validacao(codigo: str, ato_id: int) -> str:
    """Código interno de conferência (não substitui a consulta oficial no portal do TJRN)."""
    h = hmac.new(config.chave_segredo.encode(), f"{codigo}|{ato_id}".encode(), hashlib.sha256).hexdigest().upper()
    return f"{h[:4]}-{h[4:8]}"


def cadastrar_codigos(con, codigos: list[str], usuario_id, origem: str = "SIEX", lote_siex: str = "", cns: str = "") -> int:
    """Grava no estoque os selos entregues pelo SIEX (gerarLote) ou digitados a partir do portal."""
    limpos = []
    for c in codigos:
        c = (c or "").strip().upper()
        if not c:
            continue
        if not formato_valido(c):
            raise ValueError(f"“{c}” não está no formato do selo digital do TJRN (RN + ano + isento + CNS + sequencial + 3 letras, 23 caracteres)")
        limpos.append(c)
    if not limpos:
        raise ValueError("Nenhum selo informado")
    if len(set(limpos)) != len(limpos):
        raise ValueError("Há selos repetidos na lista")
    tipos = {partes_do_codigo(c)["isento"] for c in limpos}
    if len(tipos) > 1:
        raise ValueError("Cadastre selos normais e isentos em lotes separados")
    cns6 = cns_digitos(cns)
    if cns6:
        outro = next((c for c in limpos if partes_do_codigo(c)["cns"] != cns6), None)
        if outro:
            raise ValueError(f"O selo {outro} não pertence ao CNS desta serventia ({cns})")
    for i in range(0, len(limpos), 900):
        bloco = limpos[i:i + 900]
        dup = um(con, f"SELECT codigo FROM selos WHERE codigo IN ({','.join('?' * len(bloco))})", *bloco)
        if dup:
            raise ValueError(f"O selo {dup['codigo']} já está cadastrado")
    isento = tipos.pop()
    tipo = "Isento" if isento else "Normal"
    seqs = sorted(partes_do_codigo(c)["sequencial"] for c in limpos)
    cur = con.execute("INSERT INTO selos_lotes(tipo, prefixo, inicio, fim, recebido_em, origem, usuario_id, quantidade, isento, lote_siex)"
                      " VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (tipo, limpos[0][:13], seqs[0], seqs[-1], agora(), origem, usuario_id, len(limpos), int(isento), lote_siex))
    lote = cur.lastrowid
    con.executemany("INSERT INTO selos(codigo, tipo, lote_id, isento) VALUES (?,?,?,?)", [(c, tipo, lote, int(isento)) for c in limpos])
    return lote


def ano_corrente() -> int:
    return date.today().year


def _ano_do_codigo(codigo: str) -> int:
    p = partes_do_codigo(codigo)
    return p["ano"] if p else 0


def encerrar_vencidos(con, usuario_id=None) -> int:
    """Selos não utilizados no ano da solicitação são cancelados no ano seguinte (CN TJRN, art. 121-E, p. único).
    Aqui eles saem do estoque local e deixam de ser sorteados; o TJRN faz o cancelamento oficial."""
    ano = ano_corrente()
    ids = [r["id"] for r in todos(con, "SELECT id, codigo FROM selos WHERE situacao = 'disponivel'") if _ano_do_codigo(r["codigo"]) < ano]
    for i in ids:
        con.execute("UPDATE selos SET situacao = 'cancelado', cancelado_motivo = ? WHERE id = ? AND situacao = 'disponivel'",
                    ("Vencido: não utilizado no ano da solicitação (CN TJRN, art. 121-E, parágrafo único)", i))
    if ids:
        from . import auditoria
        auditoria.registrar(con, "selo.vencidos_retirados", None, "selo", None, {"quantidade": len(ids), "ano": ano})
    return len(ids)


def proximo_disponivel(con, isento: bool, preferido: str = ""):
    """Próximo selo do estoque (do ano corrente). Selos de anos anteriores nunca são sorteados: só valem os do ano da solicitação."""
    ano = f"{ano_corrente():04d}"
    if preferido:
        s = um(con, "SELECT id, codigo FROM selos WHERE codigo = ? AND isento = ? AND situacao = 'disponivel' AND substr(codigo, 3, 4) = ?",
               preferido, int(isento), ano)
        if s:
            return s
    s = um(con, "SELECT id, codigo FROM selos WHERE isento = ? AND situacao = 'disponivel' AND substr(codigo, 3, 4) = ? ORDER BY codigo LIMIT 1",
           int(isento), ano)
    if s:
        return s
    tipo = "Isento" if isento else "Normal"
    velho = um(con, "SELECT codigo FROM selos WHERE isento = ? AND situacao = 'disponivel' LIMIT 1", int(isento))
    extra = (f" Há selos de anos anteriores ({velho['codigo']}…), que não valem mais (CN TJRN, art. 121-E, parágrafo único)." if velho else "")
    raise ValueError(f"Não há Selo {tipo} disponível no estoque do ano {ano}.{extra} Solicite um novo lote ao SIEX em Selos → Lotes (CN TJRN, art. 112).")


def estoque(con) -> dict[str, int]:
    base = {t: 0 for t in TIPOS_SELO}
    for r in todos(con, "SELECT isento, COUNT(*) n FROM selos WHERE situacao = 'disponivel' AND substr(codigo, 3, 4) = ? GROUP BY isento",
                   f"{ano_corrente():04d}"):
        base["Isento" if r["isento"] else "Normal"] = r["n"]
    return base


def situacao_do_estoque(con) -> dict[str, int]:
    """Contagens para o painel: reservados na minuta e disponíveis de anos anteriores (vencidos)."""
    ano = f"{ano_corrente():04d}"
    return {"reservados": um(con, "SELECT COUNT(*) n FROM selos WHERE situacao = 'reservado'")["n"],
            "vencidos": um(con, "SELECT COUNT(*) n FROM selos WHERE situacao = 'disponivel' AND substr(codigo, 3, 4) < ?", ano)["n"]}


def utilizar(con, isento: bool, ato, usuario_id, referencia: str = "", servico: str = "", ordem: int = 0, preferido: str = "") -> str:
    """Consome um selo do estoque (ou o preferido, já reservado ao ato na minuta). Deve rodar dentro de transação (BEGIN IMMEDIATE)."""
    s = proximo_disponivel(con, isento, preferido)
    cur = con.execute("UPDATE selos SET situacao = 'utilizado', ato_id = ?, protocolo_id = ?, codigo_validacao = ?, selo_referencia = ?,"
                      " utilizado_em = ?, usuario_id = ?, servico = ?, ordem = ?, transmissao = 'pendente' WHERE id = ? AND situacao = 'disponivel'",
                      (ato["id"], ato["protocolo_id"], codigo_validacao(s["codigo"], ato["id"]), referencia, agora(), usuario_id, servico, ordem, s["id"]))
    if cur.rowcount != 1:
        raise ValueError("O selo escolhido foi usado por outra operação ao mesmo tempo. Tente novamente.")
    return s["codigo"]


def eventos(con, selo_id: int):
    return todos(con, "SELECT e.*, u.nome AS usuario FROM selo_eventos e LEFT JOIN usuarios u ON u.id = e.usuario_id WHERE selo_id = ? ORDER BY e.id DESC",
                 selo_id)


def rastrear(con, codigo: str) -> dict | None:
    s = um(con, "SELECT * FROM selos WHERE codigo = ?", codigo.strip().upper())
    if not s:
        return None
    ato = um(con, "SELECT * FROM atos WHERE id = ?", s["ato_id"]) if s["ato_id"] else None
    prot = um(con, "SELECT * FROM protocolos WHERE id = ?", s["protocolo_id"]) if s["protocolo_id"] else None
    cobrancas = todos(con, "SELECT * FROM cobrancas WHERE ato_id = ?", s["ato_id"]) if s["ato_id"] else []
    pagamentos = []
    for c in cobrancas:
        pagamentos += todos(con, "SELECT p.*, a.valor AS alocado, sc.id AS sessao, u.nome AS operador FROM alocacoes a"
                                 " JOIN pagamentos p ON p.id = a.pagamento_id JOIN sessoes_caixa sc ON sc.id = p.sessao_id"
                                 " JOIN usuarios u ON u.id = sc.operador_id WHERE a.cobranca_id = ?", c["id"])
    usuario = um(con, "SELECT nome FROM usuarios WHERE id = ?", s["usuario_id"]) if s["usuario_id"] else None
    integ = todos(con, "SELECT * FROM integracoes WHERE central = 'SIEX' AND ato_id = ? ORDER BY id", s["ato_id"]) if s["ato_id"] else []
    lote = um(con, "SELECT * FROM selos_lotes WHERE id = ?", s["lote_id"])
    return {"selo": s, "ato": ato, "protocolo": prot, "cobrancas": cobrancas, "pagamentos": pagamentos, "usuario": usuario,
            "integracoes": integ, "lote": lote, "eventos": eventos(con, s["id"])}
