"""Geração do arquivo de importação da DOI (Receita Federal, DOI-Web).

Leiaute: "Orientações DOI Importação" (RFB, abr/2025) (JSON Schema 2020-12). Raiz {"declaracoes": [...]}, uma declaração
por imóvel; campos vazios são omitidos; só se importa declaração Original (tipoDeclaracao 0). O DOI-Web grava
as declarações importadas como RASCUNHO; a transmissão é feita no portal, com gov.br e certificado.

O schema oficial fica em doi.rfb.gov.br/api/layout-doiweb.json. Antes de usar em produção, valide um arquivo
gerado contra esse schema. A estrutura é plana por declaração, com as listas "alienantes" e "adquirentes"
(confirmado pelas mensagens de erro do manual, ex.: /alienantes/0/motivoNaoIdentificacaoNi).
"""
from __future__ import annotations

import json
import re
from datetime import date

TIPO_SERVICO = {"notas": "1", "ri": "2", "rtd": "3"}
TIPO_ATO = {"notas": "1", "ri": "4", "rtd": "5"}          # escritura | registro | registro para publicidade
OPERACAO = {"NOT-ESC-CV": "11", "RI-REG-CV": "11"}         # 11 Compra e venda; demais: 39 Outras
FORMA_PAGAMENTO = {"à vista": "5", "a prazo": "7", "quitado a prazo": "10"}
TIPO_IMOVEL = {"loja": "15", "galpão": "31", "apartamento": "65", "casa": "67", "fazenda": "69", "sítio": "69", "chácara": "69",
               "terreno": "71", "sala": "90", "vaga": "93"}


def _so_digitos(v) -> str:
    return re.sub(r"\D", "", str(v or ""))


def cpf_valido(c: str) -> bool:
    c = _so_digitos(c)
    if len(c) != 11 or c == c[0] * 11:
        return False
    for n in (9, 10):
        s = sum(int(c[i]) * (n + 1 - i) for i in range(n))
        if (s * 10 % 11) % 10 != int(c[n]):
            return False
    return True


def cnpj_valido(c: str) -> bool:
    c = _so_digitos(c)
    if len(c) != 14 or c == c[0] * 14:
        return False
    for n, pesos in ((12, [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]), (13, [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])):
        r = sum(int(c[i]) * pesos[i] for i in range(n)) % 11
        if (0 if r < 2 else 11 - r) != int(c[n]):
            return False
    return True


def ni_valido(ni: str) -> bool:
    return cpf_valido(ni) if len(_so_digitos(ni)) == 11 else cnpj_valido(ni)


CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def cib_normalizar(c: str) -> str:
    c = re.sub(r"[\s-]", "", str(c or "")).upper()
    return c.replace("O", "0").replace("I", "1").replace("L", "1")


def cib_dv(base: str) -> str:
    """Dígito verificador do CIB (manual DOI Importação, abr/2025, tópico 4)."""
    if base.isdigit():
        r = sum(int(ch) * f for ch, f in zip(base, (8, 7, 6, 5, 4, 3, 2))) % 11
        return "0" if r < 2 else str(11 - r)
    return CROCKFORD[sum(CROCKFORD.index(ch) * f for ch, f in zip(base, (4, 3, 9, 5, 7, 1, 8))) % 31]


def cib_valido(c: str) -> bool:
    c = cib_normalizar(c)
    return len(c) == 8 and all(ch in CROCKFORD for ch in c) and cib_dv(c[:7]) == c[7]


def _valor(v) -> float | None:
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    s = str(v).replace("R$", "").strip()
    s = s.replace(".", "").replace(",", ".") if "," in s else s
    try:
        return round(float(s), 2)
    except ValueError:
        return None


def _parte(ni: str, participacao: float) -> dict:
    return {"indicadorNiIdentificado": True, "ni": _so_digitos(ni), "participacao": round(participacao, 4),
            "indicadorNaoConstaParticipacaoOperacao": False, "indicadorEstrangeiro": False, "indicadorEspolio": False,
            "indicadorConjuge": False, "indicadorRepresentante": False}


def _lista_nis(v) -> list[str]:
    return [x for x in re.split(r"[;,/\s]+", str(v or "")) if _so_digitos(x)]


def declaracao(ato: dict, dados: dict, codigo_ibge: str = "") -> tuple[dict, list[str]]:
    """Monta uma declaração a partir de um ato selado. Devolve (declaração, pendências)."""
    atrib = ato["atribuicao"]
    pend: list[str] = []
    data_ato = (ato.get("concluido_em") or ato.get("criado_em") or "")[:10]
    valor = _valor(dados.get("valor_negocio"))
    base = _valor(dados.get("valor_venal")) or _valor(dados.get("base_itbi"))
    forma = FORMA_PAGAMENTO.get(str(dados.get("forma_pagamento", "")).lower(), "11")
    d: dict = {
        "tipoDeclaracao": "0",
        "tipoServico": TIPO_SERVICO.get(atrib, "1"),
        "dataLavraturaRegistroAverbacao": data_ato,
        "tipoAto": TIPO_ATO.get(atrib, "1"),
        "folha": str(ato.get("folha") or "")[:7],
        "dataNegocioJuridico": str(dados.get("data_negocio") or data_ato)[:10],
        "tipoOperacaoImobiliaria": OPERACAO.get(ato["tipo"], "39"),
        "formaPagamento": forma,
        "indicadorPermutaBens": False,
        "indicadorPagamentoDinheiro": False,
        "tipoParteTransacionada": "1",
        "valorParteTransacionada": 100.0,
        "indicadorImovelPublicoUniao": False,
    }
    if d["tipoOperacaoImobiliaria"] == "39":
        d["descricaoOutrasOperacoesImobiliarias"] = ato["tipo"][:30]
    if atrib == "notas" and ato.get("livro"):
        d["numeroLivro"] = re.sub(r"^\D+", "", str(ato["livro"]))[:7] or None
    if atrib == "ri":
        d["tipoLivro"] = "1"
        d["naturezaTitulo"] = "2"
        d["existeDoiAnterior"] = dados.get("doi_tabeliao") == "Sim"
        d["numeroRegistroAverbacao"] = str(ato.get("numero_ato") or "")[:7]
    matricula = _so_digitos(dados.get("matricula") or dados.get("matriculas"))
    if matricula:
        d["matricula"] = matricula[:7].zfill(7)
    elif dados.get("cnm"):
        d["codigoNacionalMatricula"] = _so_digitos(dados["cnm"])
    else:
        pend.append("matrícula ou CNM do imóvel")
    if valor is None:
        d["indicadorNaoConstaValorOperacaoImobiliaria"] = True
    else:
        d["valorOperacaoImobiliaria"] = valor
    if base is None:
        d["indicadorNaoConstaValorBaseCalculoItbiItcmd"] = True
    else:
        d["valorBaseCalculoItbiItcmd"] = base
    if forma == "7":
        d["indicadorAlienacaoFiduciaria"] = dados.get("alienacao_fiduciaria") == "Sim"
    # imóvel
    rural = str(dados.get("destinacao") or dados.get("tipo_imovel_rural") or "").lower().startswith("rural") or bool(dados.get("ccir"))
    d["destinacao"] = "3" if rural else "1"
    if dados.get("cib"):   # só quando o imóvel tem CIB
        if cib_valido(dados["cib"]):
            d["cib"] = cib_normalizar(dados["cib"])
        else:
            pend.append("CIB com dígito verificador inválido")
    ibge = _so_digitos(dados.get("codigo_ibge") or codigo_ibge)
    if ibge:
        d["codigoIbge"] = ibge[:7]
    else:
        pend.append("código IBGE do município")
    if rural:
        for campo, chave in (("codigoIncra", "ccir"), ("denominacao", "denominacao"), ("localizacao", "localizacao")):
            if dados.get(chave):
                d[campo] = str(dados[chave])[:200]
            else:
                pend.append(f"{campo} (imóvel rural)")
        area = _valor(dados.get("area_ha") or dados.get("area"))
        if area is not None:
            d["areaImovel"] = area
        else:
            pend.append("área do imóvel em hectares")
    else:
        mapa = {"inscricaoMunicipal": "inscricao", "tipoLogradouro": "tipo_logradouro", "nomeLogradouro": "logradouro",
                "numeroImovel": "numero_imovel", "bairro": "bairro", "cep": "cep"}
        for campo, chave in mapa.items():
            v = dados.get(chave) or dados.get(campo)
            if v:
                d[campo] = _so_digitos(v) if campo == "cep" else str(v)
            else:
                pend.append(campo)
        area = _valor(dados.get("area") or dados.get("area_m2"))
        if area is None:
            d["indicadorAreaLoteNaoConsta"] = True
        else:
            d["areaImovel"], d["indicadorAreaLoteNaoConsta"] = area, False
        construida = _valor(dados.get("area_construida"))
        if construida is None:
            d["indicadorAreaConstruidaNaoConsta"] = True
        else:
            d["areaConstruida"], d["indicadorAreaConstruidaNaoConsta"] = construida, False
        tipo = str(dados.get("tipo_imovel", "")).lower()
        d["tipoImovel"] = next((c for k, c in TIPO_IMOVEL.items() if k in tipo), "89")
    # partes
    for papel, chaves in (("alienantes", ("vend_cpf", "trans_cpf")), ("adquirentes", ("comp_cpf", "adq_cpf"))):
        nis = [n for k in chaves for n in _lista_nis(dados.get(k))]
        if not nis:
            pend.append(f"CPF/CNPJ dos {papel}")
        invalidos = [n for n in nis if not ni_valido(n)]
        if invalidos:
            pend.append(f"CPF/CNPJ inválido em {papel}: {', '.join(invalidos)}")
        d[papel] = [_parte(n, 100 / len(nis)) for n in nis] if nis else []
    return {k: v for k, v in d.items() if v not in (None, "")}, pend


def arquivo_do_mes(con, ano: int, mes: int, codigo_ibge: str = "") -> tuple[str, list[dict]]:
    """Gera o JSON da DOI com os atos do mês que têm DOI na fila. Devolve (json, relatório por ato)."""
    from ..db import todos
    ini = date(ano, mes, 1).isoformat()
    fim = date(ano + (mes == 12), mes % 12 + 1, 1).isoformat()
    atos = todos(con, "SELECT DISTINCT a.* FROM atos a JOIN integracoes i ON i.ato_id = a.id AND i.central = 'DOI' "
                      "WHERE a.situacao = 'selado' AND a.concluido_em >= ? AND a.concluido_em < ? ORDER BY a.id", ini, fim)
    declaracoes, relatorio, vistos = [], [], set()
    for a in atos:
        a = dict(a)
        dec, pend = declaracao(a, json.loads(a["dados"] or "{}"), codigo_ibge)
        chave = (dec.get("matricula") or dec.get("codigoNacionalMatricula"), dec["dataLavraturaRegistroAverbacao"], dec["tipoServico"])
        if chave in vistos:
            pend.append("declaração duplicada no arquivo (mesmo imóvel, data e serviço)")
        vistos.add(chave)
        relatorio.append({"ato_id": a["id"], "tipo": a["tipo"], "numero": a["numero_ato"], "pendencias": pend})
        if not pend:
            declaracoes.append(dec)
    return json.dumps({"declaracoes": declaracoes}, ensure_ascii=False, indent=2), relatorio
