"""Consultas por especialidade: campos de busca de cada serventia sobre atos, protocolos, índices e acervo.

Cada especialidade expõe os campos que o balcão realmente usa (RI: matrícula, proprietário, CPF/CNPJ, endereço, protocolo,
indicadores real e pessoal; Notas: livro, folha, ato, parte, tipo; Registro Civil: nome, data, livro, termo; Protesto: devedor,
título, apresentante, protocolo; RTD/RCPJ: parte, título, entidade). Toda consulta fica na trilha de auditoria (LGPD): só os
nomes dos campos usados e a quantidade de resultados, nunca o conteúdo pesquisado.
"""
from __future__ import annotations

import re

from . import auditoria, catalogo, validacao as v
from .db import todos

Campo = tuple[str, str, str]  # nome, rótulo, dica

CAMPOS: dict[str, list[Campo]] = {
    "ri": [("matricula", "Nº da matrícula", "ex.: 1234"), ("proprietario", "Proprietário (nome)", ""), ("documento", "CPF/CNPJ", ""),
           ("endereco", "Endereço ou descrição do imóvel", "rua, bairro, inscrição municipal"), ("protocolo", "Nº do protocolo / prenotação", "")],
    "notas": [("livro", "Livro", "nº"), ("folha", "Folha", "nº"), ("numero", "Nº do ato", ""), ("parte", "Parte (nome)", ""), ("documento", "CPF/CNPJ da parte", ""),
              ("de", "Data inicial", "AAAA-MM-DD"), ("ate", "Data final", "AAAA-MM-DD")],
    "rcpn": [("nome", "Nome (registrado, cônjuge, falecido ou declarante)", ""), ("data", "Data do fato ou do registro", "AAAA-MM-DD"), ("livro", "Livro", "nº"),
             ("numero", "Nº do termo/assento", ""), ("documento", "CPF", "")],
    "protesto": [("devedor", "Devedor (nome)", ""), ("documento", "CPF/CNPJ do devedor ou credor", ""), ("titulo", "Nº do título", ""), ("apresentante", "Apresentante / credor", ""),
                 ("protocolo", "Nº do protocolo", "")],
    "rtd": [("parte", "Parte (nome)", ""), ("documento", "CPF/CNPJ", ""), ("titulo", "Título / natureza / descrição", ""), ("protocolo", "Nº do protocolo", "")],
    "rcpj": [("entidade", "Entidade (denominação)", ""), ("documento", "CNPJ ou CPF de diretor", ""), ("parte", "Parte / administrador", ""), ("titulo", "Título / descrição", ""),
             ("protocolo", "Nº do protocolo", "")],
}
TIPOS_FILTRAVEIS = True  # todas as especialidades aceitam filtrar pelo tipo de ato


def _like(s: str) -> str:
    return "%" + s.replace("%", "").replace("_", "") + "%"


def _variantes_doc(doc: str) -> list[str]:
    dg = re.sub(r"\D", "", doc)
    return list({doc.strip(), dg, v.formatar_documento(dg)} - {""})


def _norm_sql(col: str) -> str:
    return f"REPLACE(REPLACE(REPLACE(REPLACE({col},'.',''),'-',''),'/',''),' ','')"


def matriculas(con, f: dict) -> list:
    """Indicador real: matrículas por número, proprietário, CPF/CNPJ, endereço ou protocolo."""
    conds, args = [], []
    if f.get("matricula"):
        dg = re.sub(r"\D", "", f["matricula"])
        conds.append("m.numero = ?")
        args.append(int(dg) if dg else -1)
    if f.get("proprietario"):
        conds.append("m.proprietarios LIKE ?")
        args.append(_like(f["proprietario"]))
    if f.get("documento"):
        dg = re.sub(r"\D", "", f["documento"])
        conds.append(f"({_norm_sql('m.proprietarios')} LIKE ? OR m.id IN (SELECT matricula_id FROM matricula_lancamentos WHERE {_norm_sql('texto')} LIKE ?))")
        args += [_like(dg), _like(dg)]
    if f.get("endereco"):
        conds.append("(m.descricao_imovel LIKE ? OR m.inscricao_municipal LIKE ?)")
        args += [_like(f["endereco"])] * 2
    if f.get("protocolo"):
        from . import acervo
        nums: set[int] = set()
        for a in todos(con, "SELECT a.dados FROM atos a JOIN protocolos p ON p.id = a.protocolo_id WHERE p.numero LIKE ?", _like(f["protocolo"])):
            import json
            nums |= set(acervo.matriculas_citadas(json.loads(a["dados"] or "{}")))
        if not nums:
            return []
        conds.append(f"m.numero IN ({','.join('?' * len(nums))})")
        args += sorted(nums)
    if not conds:
        return []
    return todos(con, "SELECT m.*, (SELECT COUNT(*) FROM matricula_lancamentos l WHERE l.matricula_id = m.id) AS lancamentos FROM matriculas m WHERE "
                      + " AND ".join(conds) + " ORDER BY m.numero LIMIT 100", *args)


def pessoal(con, atr: str, nome: str = "", documento: str = "") -> list:
    """Indicador pessoal da especialidade: nomes e documentos indexados nos atos selados."""
    conds, args = ["i.atribuicao = ?"], [atr]
    if nome:
        conds.append("i.nome LIKE ?")
        args.append(_like(nome))
    if documento:
        conds.append(f"{_norm_sql('i.documento')} LIKE ?")
        args.append(_like(re.sub(r"\D", "", documento)))
    if len(conds) == 1:
        return []
    return todos(con, "SELECT i.nome, i.documento, i.papel, a.id AS ato_id, a.tipo, a.numero_ato, a.livro, a.folha, a.situacao FROM indices i JOIN atos a ON a.id = i.ato_id WHERE "
                      + " AND ".join(conds) + " ORDER BY i.nome, i.id DESC LIMIT 200", *args)


def atos(con, atr: str, f: dict) -> list:
    """Atos da especialidade (inclusive em elaboração) pelos campos preenchidos."""
    conds, args = ["a.atribuicao = ?", "a.situacao != 'cancelado'"], [atr]

    def dados_like(s: str):
        return "a.dados LIKE ?", _like(s)

    if f.get("tipo"):
        conds.append("a.tipo = ?")
        args.append(f["tipo"])
    for campo, col in (("livro", "a.livro"), ("folha", "a.folha")):
        if f.get(campo):
            conds.append(f"{col} = ?")
            args.append(f[campo].strip())
    if f.get("numero"):
        conds.append("a.numero_ato LIKE ?")
        args.append(_like(f["numero"]))
    if f.get("protocolo"):
        conds.append("p.numero LIKE ?")
        args.append(_like(f["protocolo"]))
    if f.get("de"):
        conds.append("substr(a.criado_em,1,10) >= ?")
        args.append(f["de"])
    if f.get("ate"):
        conds.append("substr(a.criado_em,1,10) <= ?")
        args.append(f["ate"])
    if f.get("data"):
        conds.append("(a.dados LIKE ? OR substr(a.criado_em,1,10) = ? OR substr(a.concluido_em,1,10) = ?)")
        args += [_like(f["data"]), f["data"], f["data"]]
    for campo in ("parte", "nome", "devedor", "proprietario"):
        if f.get(campo):
            conds.append("(a.dados LIKE ? OR a.id IN (SELECT ato_id FROM indices WHERE atribuicao = a.atribuicao AND nome LIKE ?))")
            args += [_like(f[campo])] * 2
    if f.get("documento"):
        vs = _variantes_doc(f["documento"])
        dg = re.sub(r"\D", "", f["documento"])
        conds.append("(" + " OR ".join(["a.dados LIKE ?"] * len(vs)) + f" OR a.id IN (SELECT ato_id FROM indices WHERE atribuicao = a.atribuicao AND {_norm_sql('documento')} LIKE ?))")
        args += [_like(x) for x in vs] + [_like(dg)]
    for campo in ("titulo", "apresentante", "endereco"):
        if f.get(campo):
            extra = " OR pe.nome LIKE ?" if campo == "apresentante" else ""
            conds.append(f"(a.dados LIKE ?{extra}{' OR p.descricao LIKE ?' if campo == 'titulo' else ''})")
            args.append(_like(f[campo]))
            if campo == "apresentante":
                args.append(_like(f[campo]))
            if campo == "titulo":
                args.append(_like(f[campo]))
    if f.get("matricula"):
        conds.append("(a.dados LIKE ?)")
        args.append(_like(re.sub(r"\D", "", f["matricula"])))
    if f.get("entidade"):
        conds.append("(a.dados LIKE ? OR a.id IN (SELECT registro_ato_id FROM entidades WHERE nome LIKE ? OR " + _norm_sql("cnpj") + " LIKE ?))")
        args += [_like(f["entidade"]), _like(f["entidade"]), _like(re.sub(r"\D", "", f["entidade"]) or "§")]
    if len(conds) == 2 and not f.get("tipo"):
        return []
    return todos(con, "SELECT a.id, a.tipo, a.situacao, a.livro, a.folha, a.numero_ato, a.criado_em, a.concluido_em, p.numero AS protocolo, p.id AS protocolo_id, pe.nome AS apresentante "
                      "FROM atos a JOIN protocolos p ON p.id = a.protocolo_id LEFT JOIN pessoas pe ON pe.id = p.apresentante_id WHERE "
                      + " AND ".join(conds) + " ORDER BY a.id DESC LIMIT 200", *args)


def entidades(con, f: dict) -> list:
    if not (f.get("entidade") or f.get("documento")):
        return []
    conds, args = [], []
    if f.get("entidade"):
        conds.append("e.nome LIKE ?")
        args.append(_like(f["entidade"]))
    if f.get("documento"):
        dg = re.sub(r"\D", "", f["documento"])
        conds.append(f"({_norm_sql('e.cnpj')} LIKE ? OR e.id IN (SELECT entidade_id FROM diretoria WHERE {_norm_sql('documento')} LIKE ?))")
        args += [_like(dg)] * 2
    return todos(con, "SELECT e.* FROM entidades e WHERE " + " AND ".join(conds) + " ORDER BY e.nome LIMIT 100", *args)


def buscar(con, usuario, atr: str, f: dict, ip: str = "") -> dict:
    f = {k: (val or "").strip()[:80] for k, val in f.items() if (val or "").strip()}
    res = {"filtros": f, "matriculas": [], "pessoal": [], "atos": [], "entidades": []}
    if not f:
        return res
    if atr == "ri":
        res["matriculas"] = matriculas(con, f)
    if f.get("nome") or f.get("parte") or f.get("devedor") or f.get("proprietario") or f.get("documento"):
        res["pessoal"] = pessoal(con, atr, f.get("nome") or f.get("parte") or f.get("devedor") or f.get("proprietario") or "", f.get("documento", ""))
    res["atos"] = atos(con, atr, f)
    if atr == "rcpj":
        res["entidades"] = entidades(con, f)
    auditoria.registrar(con, "consulta.buscar", usuario, "consulta", atr, {"campos": sorted(f), "atos": len(res["atos"]), "matriculas": len(res["matriculas"]),
                                                                          "pessoal": len(res["pessoal"])}, ip)
    return res


def tipos_da(atr: str):
    return catalogo.por_atribuicao(atr, menu=False)
