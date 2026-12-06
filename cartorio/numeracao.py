"""Numeração automática, sequencial e sem repetição (LRP arts. 11, 176, 182 e 186; Lei 9.492/1997, art. 5º).

Regras deste módulo (nenhum número de controle é digitado por pessoa):
- O número só é entregue dentro de uma transação de escrita (BEGIN IMMEDIATE): duas conexões nunca recebem o mesmo número.
- O contador nunca fica abaixo do que já existe nos atos realizados: antes de entregar o próximo, o sistema confere o maior
  número já usado nas tabelas dos atos (e no razão de números emitidos) e continua dali. Assim, restauração de backup,
  importação do acervo ou contador zerado não geram repetição.
- O razão `numeros_emitidos` tem UNIQUE (chave, numero): o banco recusa o segundo ato com o mesmo número.
- A numeração é feita na mesma transação do ato. Se o ato falha, o número volta (não há lacuna); se o ato é cancelado depois,
  o número permanece do ato cancelado (não é reutilizado).
- Protocolo geral recomeça a cada ano (LRP art. 11: número de ordem geral do ano); os livros e a matrícula seguem em
  sequência contínua (a matrícula "segue ao infinito", art. 176, §1º, II, 1). A virada de ano do Livro 1 e do protocolo do
  protesto depende de confirmação do oficial (docs/relatorio-chefia-correcoes.md, pendências).
"""
from __future__ import annotations

import re
import sqlite3
from datetime import date

from .db import um


def _max(con, sql: str, *args) -> int:
    r = con.execute(sql, args).fetchone()
    return int(r[0] or 0) if r else 0


def _livros() -> dict[str, list[str]]:
    from . import catalogo
    out: dict[str, list[str]] = {}
    for t in catalogo.TIPOS.values():
        if t.livro:
            out.setdefault(t.livro, []).append(t.codigo)
    return out


def piso(con, chave: str) -> int:
    """Maior número já usado pela série, lido dos atos realizados (não do contador)."""
    n = _max(con, "SELECT MAX(numero) FROM numeros_emitidos WHERE chave = ?", chave)
    m = re.fullmatch(r"PROTOCOLO-(\d{4})", chave)
    if m:
        n = max(n, _max(con, "SELECT MAX(CAST(substr(numero, 6) AS INTEGER)) FROM protocolos WHERE substr(numero, 1, 4) = ?", m.group(1)))
    elif chave == "RI-MATRICULA":
        n = max(n, _max(con, "SELECT MAX(numero) FROM matriculas"))
    elif chave == "CARTAO-AUTOGRAFO":
        n = max(n, _max(con, "SELECT MAX(numero) FROM cartoes_autografo"))
    elif chave == "TERMO-COMPARECIMENTO":
        n = max(n, _max(con, "SELECT MAX(numero) FROM termos_comparecimento"))
    elif chave.startswith("nfse:"):
        _p, amb, serie = (chave.split(":") + ["", ""])[:3]
        n = max(n, _max(con, "SELECT MAX(numero) FROM nfse WHERE ambiente = ? AND serie = ?", amb, serie))
    else:
        tipos = _livros().get(chave)
        if tipos:
            marcas = ",".join("?" * len(tipos))
            n = max(n, _max(con, f"SELECT MAX(CAST(numero_ato AS INTEGER)) FROM atos WHERE tipo IN ({marcas}) AND numero_ato IS NOT NULL AND numero_ato != ''", *tipos))
    return n


def proximo(con: sqlite3.Connection, chave: str) -> int:
    """Próximo número da série. Deve rodar dentro de transacao() (a transação de escrita serializa os chamadores)."""
    if not con.in_transaction:
        raise RuntimeError("Numeração fora de transação: use transacao(con)")
    con.execute("INSERT INTO numeracao(chave, valor) VALUES (?, 0) ON CONFLICT(chave) DO NOTHING", (chave,))
    atual = con.execute("SELECT valor FROM numeracao WHERE chave = ?", (chave,)).fetchone()[0]
    novo = max(atual, piso(con, chave)) + 1
    con.execute("UPDATE numeracao SET valor = ? WHERE chave = ?", (novo, chave))
    # UNIQUE (chave, numero): se alguma via contornar o contador, o banco recusa o número repetido
    con.execute("INSERT INTO numeros_emitidos(chave, numero, emitido_em) VALUES (?,?,datetime('now','localtime'))", (chave, novo))
    return novo


def proxima_sequencia_matricula(con, matricula_id: int) -> int:
    """R-n / AV-n: sequência única por matrícula (LRP art. 232). UNIQUE (matricula_id, sequencia) no banco."""
    return _max(con, "SELECT MAX(sequencia) FROM matricula_lancamentos WHERE matricula_id = ?", matricula_id) + 1


_FILHOS = {"notas_traslados": "ato_id", "traslados": "procedimento_id"}


def proximo_filho(con, tabela: str, pai_id: int) -> int:
    """Numeração por pai (2ª via, traslados): maior já gravado + 1, dentro da transação. UNIQUE no banco."""
    if tabela not in _FILHOS:
        raise ValueError("tabela não prevista")
    return _max(con, f"SELECT MAX(numero) FROM {tabela} WHERE {_FILHOS[tabela]} = ?", pai_id) + 1


def chave_protocolo(ano: int | None = None) -> str:
    return f"PROTOCOLO-{ano or date.today().year}"


def auditar(con) -> list[dict]:
    """Confere a numeração dos atos já realizados: repetidos, lacunas e contador abaixo do maior número usado."""
    achados: list[dict] = []
    # repetidos entre atos do mesmo livro (R/AV são por matrícula e ficam fora)
    for chave, tipos in _livros().items():
        if chave in ("RI-LIVRO2",):
            continue
        marcas = ",".join("?" * len(tipos))
        for r in con.execute(f"SELECT numero_ato n, COUNT(*) c FROM atos WHERE tipo IN ({marcas}) AND numero_ato != '' AND numero_ato IS NOT NULL "
                             "GROUP BY numero_ato HAVING c > 1", tipos).fetchall():
            achados.append({"nivel": "erro", "chave": chave, "numero": r["n"], "mensagem": f"Número {r['n']} do livro {chave} usado em {r['c']} atos"})
        nums = sorted({int(r[0]) for r in con.execute(f"SELECT numero_ato FROM atos WHERE tipo IN ({marcas}) AND numero_ato GLOB '[0-9]*'", tipos)})
        if nums:
            faltam = sorted(set(range(1, nums[-1] + 1)) - set(nums))
            if faltam:
                achados.append({"nivel": "aviso", "chave": chave, "numero": faltam[0],
                                "mensagem": f"Lacuna no livro {chave}: faltam os números {', '.join(map(str, faltam[:10]))}{'…' if len(faltam) > 10 else ''} (justifique em ata ou termo)"})
    # protocolos por ano
    for r in con.execute("SELECT substr(numero,1,4) ano, COUNT(*) c, MAX(CAST(substr(numero,6) AS INTEGER)) m FROM protocolos GROUP BY ano").fetchall():
        if r["c"] != r["m"]:
            achados.append({"nivel": "aviso", "chave": f"PROTOCOLO-{r['ano']}", "numero": r["m"],
                            "mensagem": f"Protocolo {r['ano']}: {r['c']} protocolos para o último número {r['m']} (há lacuna)"})
    # contador atrás dos atos
    for r in con.execute("SELECT chave, valor FROM numeracao WHERE chave NOT LIKE '%:folhas'").fetchall():
        p = piso(con, r["chave"])
        if p > r["valor"]:
            achados.append({"nivel": "erro", "chave": r["chave"], "numero": p,
                            "mensagem": f"Contador de {r['chave']} ({r['valor']}) está abaixo do maior número usado ({p}); será corrigido no próximo número"})
    return achados
