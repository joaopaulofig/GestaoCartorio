"""Cliente do SIEX – Selo Digital do TJRN (Manual de Integração v2.7, web service SOAP LoteDeSelos).

Operações implementadas (seção 3 do manual):
- gerarLote: retirada de selos (quantidade múltipla de 500, até 100.000; normal ou isento);
- transmitirLote: atualização (utilização) dos selos com os dados do ato e os lançamentos de custas;
- consultarSelos: situação de selos no Tribunal;
- cancelarLote: cancelamento de selos (1 não utilizado, 2 nulidade do ato, 3 falha técnica).

Ambientes (cadastro da serventia → SIEX):
- "simulado": nada sai do computador; respostas fictícias no formato do manual, para treino;
- "homologacao": http://siex.homologacao.tjrn.jus.br/webservice/LoteDeSelos?wsdl
- "producao":   http://selodigital.tjrn.jus.br/webservice/LoteDeSelos?wsdl

O login e a senha são os do SIEX da serventia (fornecidos pelo TJRN, chamado via Agile). A senha vai
na header SOAP codificada em base64, como exige o item 3.1.2 do manual.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import random
import re
import string
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from xml.sax.saxutils import escape

from ..config import config
from ..db import agora, todos, um

NS = "http://resources.soap.siex.tjrn/"
ENDPOINTS = {
    "homologacao": "http://siex.homologacao.tjrn.jus.br/webservice/LoteDeSelos",
    "producao": "http://selodigital.tjrn.jus.br/webservice/LoteDeSelos",
}
AMBIENTES = {"simulado": "Simulado (treinamento, nada é enviado)", "homologacao": "Homologação do TJRN", "producao": "Produção do TJRN"}
SISTEMA_CONSUMIDOR = "Sistema Cartorario RN"
TIMEOUT = 40

# ----------------------------------------------------------------- tabelas do manual

STATUS = {
    1: "Análise de título", 2: "Análise de loteamento", 3: "Análise de incorporação", 4: "Análise de retificação",
    5: "Consolidação da propriedade fiduciária", 6: "Título em exigência", 7: "Suscitação de dúvida", 8: "Prenotação cancelada",
    9: "Certidão emitida", 10: "Título registrado/averbado", 11: "Título devolvido", 12: "Reingresso", 13: "Certidão solicitada",
    14: "Reingresso de título", 19: "Título protocolizado e devolvido", 20: "Título protocolizado", 21: "Título retirado",
    22: "Título pago", 23: "Título protestado", 24: "Título cancelado", 25: "Título sustado judicialmente", 26: "Suspenso",
    27: "Certidões em forma de relação", 28: "Título postergado", 29: "Devolução por irregularidade formal",
    50: "Pedido de habilitação", 51: "Certidão de habilitação para casamento", 52: "Desistência", 53: "Casamento não realizado",
    54: "Impedido", 55: "Casamento realizado", 60: "Pedido de usucapião", 61: "Usucapião indeferido", 62: "Usucapião deferido",
    63: "Consolidação certificada", 64: "Mora purgada", 70: "Registro em livro", 71: "Diligência da notificação",
    72: "Averbação da diligência da notificação", 73: "Certidão da notificação", 99: "Não informado",
}


def _faixas(texto: str) -> list[tuple[str, str]]:
    r = []
    for p in texto.split(","):
        a, _, b = p.strip().partition("-")
        r.append((a, b or a))
    return r


def _em(servico: str, faixas: list[tuple[str, str]]) -> bool:
    return any(a <= servico <= b for a, b in faixas)


# Tabelas 14 a 26 do manual (códigos de serviço que exigem cada tag do lançamento)
EXIGE = {
    "livro": _faixas("2100101-2100214,2100216,2100219,2200101-2200557,2200560-2200562,2300101-2300102,2300104-2300107,2300110-2300112,"
                     "2300114,2400101-2400116,2500101-2500136,2500139,2600101-2600102,2600104-2600244,2600527-2600962,2601268-2601577,"
                     "2601585-2601592"),
    "protocolo": _faixas("2100101-2100214,2100216,2100219,2200553-2200554,2200558,2200563,2300101-2300102,2300104-2300107,2300110-2300112,"
                         "2300114,2400101-2400116,2500101-2500136,2500139,2601585-2601592"),
    "folhas": _faixas("2100101-2100214,2100216,2100219,2200101-2200557,2200560-2200562,2300101-2300102,2300104-2300107,2300110-2300112,"
                      "2300114,2400101-2400116,2500101-2500136,2500139,2601585-2601592"),
    "termo": _faixas("2300101-2300102,2300104-2300112,2300114"),
    "numerodeordem": _faixas("2100212-2100214,2400101-2400116,2500101-2500136,2500139"),
    "registro": _faixas("2600104-2600485,2600527-2600958,2601585-2601592"),
    "averbacao": _faixas("2600960-2601577"),
    "matricula": _faixas("2600102,2600104-2600485,2600527-2600961,2601580-2601592"),
    "partes": _faixas("2100101-2100216,2200101-2200565,2200568-2200569,2200575-2200577,2300101-2300114,2400101-2400114,2500101-2500139,"
                      "2600101-2601600"),
    "credor": _faixas("2100101-2100213,2100215-2100216"),
    "quantidadeunidades": _faixas("2600670-2600816"),
    "crlv": _faixas("2200577,2601598"),
}
EXIGE["dataprotocolo"] = EXIGE["protocolo"]
QUANTIDADE_LIVRE = _faixas("2100213,2100215,2100218,2200524-2200525,2200557,2200569-2200577,2400107,2600811-2600815,2601583")
QUANTIDADE_ATE_2 = _faixas("2200576-2200577")
STATUS_OBRIGATORIO = _faixas("2100101-2100219,2300102-2300103,2300108,2500136,2600101-2601600")


def quantidade_admitida(servico: str) -> int:
    """Maior quantidade de atos idênticos num mesmo selo (Tabela 23 do manual)."""
    if _em(servico, QUANTIDADE_ATE_2):
        return 2
    if _em(servico, QUANTIDADE_LIVRE):
        return 10 ** 6
    return 1


# ----------------------------------------------------------------- credenciais

def _chave() -> bytes:
    return hashlib.sha256(("siex|" + config.chave_segredo).encode()).digest()


def cifrar_senha(senha: str) -> str:
    """Guarda a senha do SIEX cifrada com a chave local da instalação (dados/.chave), nunca em texto puro."""
    if not senha:
        return ""
    raw = senha.encode()
    ks = (_chave() * (len(raw) // 32 + 1))[:len(raw)]
    return "v1:" + base64.b64encode(bytes(a ^ b for a, b in zip(raw, ks))).decode()


def decifrar_senha(guardada: str) -> str:
    if not guardada:
        return ""
    if not guardada.startswith("v1:"):
        return guardada
    raw = base64.b64decode(guardada[3:])
    ks = (_chave() * (len(raw) // 32 + 1))[:len(raw)]
    return bytes(a ^ b for a, b in zip(raw, ks)).decode()


def ambiente(serv) -> str:
    amb = (serv["siex_ambiente"] if serv and "siex_ambiente" in serv.keys() else "") or "simulado"
    if serv and serv["modo_demonstracao"]:
        return "simulado"
    return amb if amb in AMBIENTES else "simulado"


def credenciais(serv) -> tuple[str, str]:
    login = os.environ.get("CARTORIO_SIEX_LOGIN") or (serv["siex_login"] if serv else "")
    senha = os.environ.get("CARTORIO_SIEX_SENHA") or decifrar_senha(serv["siex_senha"] if serv else "")
    return login, senha


def pronto(serv) -> tuple[bool, str]:
    amb = ambiente(serv)
    if amb == "simulado":
        return False, "SIEX em modo simulado (configure em Administração → Serventia)"
    login, senha = credenciais(serv)
    if not (login and senha):
        return False, "Informe o login e a senha do SIEX em Administração → Serventia"
    if not serv["cns"]:
        return False, "Informe o CNS da serventia em Administração → Serventia"
    return True, AMBIENTES[amb]


# ----------------------------------------------------------------- SOAP

class ErroSiex(RuntimeError):
    pass


def _el(nome: str, valor) -> str:
    if valor is None or valor == "":
        return ""
    return f"<{nome}>{escape(str(valor))}</{nome}>"


def envelope(login: str, senha: str, corpo: str) -> str:
    senha64 = base64.b64encode(senha.encode("utf-8")).decode()
    return ('<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:res="http://resources.soap.siex.tjrn/">'
            f"<soapenv:Header>{_el('login', login)}{_el('senha', senha64)}</soapenv:Header>"
            f"<soapenv:Body>{corpo}</soapenv:Body></soapenv:Envelope>")


def _post(serv, corpo: str) -> ET.Element:
    login, senha = credenciais(serv)
    xml = envelope(login, senha, corpo).encode("utf-8")
    req = urllib.request.Request(ENDPOINTS[ambiente(serv)], data=xml, method="POST",
                                 headers={"Content-Type": "text/xml; charset=utf-8", "SOAPAction": '""'})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            resposta = r.read()
    except urllib.error.HTTPError as e:
        resposta = e.read()
        if not resposta:
            raise ErroSiex(f"SIEX respondeu HTTP {e.code}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ErroSiex(f"Sem comunicação com o SIEX ({e}). O selo fica pendente e será reenviado.") from e
    try:
        raiz = ET.fromstring(resposta)
    except ET.ParseError as e:
        raise ErroSiex(f"Resposta inválida do SIEX: {resposta[:300]!r}") from e
    falha = raiz.find(".//{http://schemas.xmlsoap.org/soap/envelope/}Fault")
    if falha is not None:
        raise ErroSiex("SIEX recusou a requisição: " + (falha.findtext("faultstring") or ET.tostring(falha, encoding="unicode")[:300]))
    return raiz


def _texto(el: ET.Element | None, tag: str) -> str:
    if el is None:
        return ""
    for x in el.iter():
        if x.tag.split("}")[-1] == tag:
            return (x.text or "").strip()
    return ""


def _filhos(el: ET.Element, tag: str) -> list[ET.Element]:
    return [x for x in el.iter() if x.tag.split("}")[-1] == tag]


def _cns(serv) -> str:
    return (serv["cns"] or "").strip()


# ----------------------------------------------------------------- gerarLote

def _simular_codigos(serv, quantidade: int, isento: bool, inicio: int) -> list[str]:
    ano = date.today().year
    cns6 = (re.sub(r"\D", "", serv["cns"] or "") + "000000")[:6]
    rnd = random.Random(f"{cns6}{isento}{inicio}")
    return [f"RN{ano}{int(isento)}{cns6}{inicio + i:07d}{''.join(rnd.choice(string.ascii_uppercase) for _ in range(3))}" for i in range(quantidade)]


def gerar_lote(con, serv, quantidade: int, isento: bool) -> tuple[list[str], str, bool]:
    """Retira selos no SIEX. Retorna (códigos, nº do lote no SIEX, simulado?)."""
    if quantidade <= 0 or quantidade % 500 or quantidade > 100000:
        raise ValueError("A quantidade deve ser múltipla de 500 e de no máximo 100.000 selos (manual SIEX, item 3.2.1.1)")
    ok, msg = pronto(serv)
    if not ok:
        if ambiente(serv) != "simulado":
            raise ErroSiex(msg)
        ultimo = um(con, "SELECT MAX(fim) m FROM selos_lotes WHERE isento = ?", int(isento))
        inicio = (ultimo["m"] or 0) + 1
        return _simular_codigos(serv, quantidade, isento, inicio), f"SIM-{agora()[:19]}", True
    corpo = f"<res:gerarLote>{_el('quantidade', quantidade)}{_el('isento', int(isento))}{_el('cartorio', _cns(serv))}</res:gerarLote>"
    raiz = _post(serv, corpo)
    codigos = [(_texto(s, "id") or (s.text or "")).strip() for s in _filhos(raiz, "selos")]
    codigos = [c for c in codigos if c]
    if not codigos:
        raise ErroSiex("O SIEX não devolveu selos. Resposta: " + ET.tostring(raiz, encoding="unicode")[:500])
    return codigos, _texto(raiz, "loteDeGeracao"), False


# ----------------------------------------------------------------- montagem do selo (transmitirLote)

def _dinheiro(c: int | None) -> str:
    return f"{(c or 0) / 100:.2f}"


def _data_iso(texto: str) -> str:
    t = (texto or "")[:10]
    if re.match(r"^\d{4}-\d{2}-\d{2}$", t):
        return t
    m = re.match(r"^(\d{2})/(\d{2})/(\d{4})$", t)
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else ""


def _docs(texto: str) -> str:
    docs = re.findall(r"\d{3}\.?\d{3}\.?\d{3}-?\d{2}|\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}", texto or "")
    return ",".join(re.sub(r"\D", "", d) for d in docs)


def montar_lancamento(lanc: dict, ato, dados: dict, tipo, protocolo, iso_data: str) -> dict:
    """Um <lancamentos> do manual a partir do lançamento calculado (emolumentos.lancamento)."""
    s = lanc["servico"]
    tab = lanc["tabelado"]
    efe = lanc["valores"]
    l = {
        "sistemaConsumidor": SISTEMA_CONSUMIDOR, "data": iso_data, "quantidade": lanc["quantidade"], "referenciaDeCustas": s,
        "valorEmolumentos": _dinheiro(tab["emolumento"]), "valorFundo": _dinheiro(tab["fcrcpn"]), "valorTjrn": _dinheiro(tab["fdj"]),
        "valorfpge": _dinheiro(tab["funaf"]), "valorfrmp": _dinheiro(tab["frmp"]), "valorissqn": _dinheiro(tab["iss"]),
        "valorPago": _dinheiro(sum(tab[k] for k in ("emolumento", "fcrcpn", "fdj", "funaf", "frmp", "iss"))),
    }
    if lanc.get("conteudo") is not None and lanc.get("unidade"):
        l["conteudo"] = f"{lanc['conteudo'] / 100:.2f}"
    if lanc.get("redutor"):
        l["redutorTributario"] = lanc["redutor"]
    if lanc.get("corrigido"):
        l.update({"valorEmolumentosCorrigido": _dinheiro(efe["emolumento"]), "valorfundoCorrigido": _dinheiro(efe["fcrcpn"]),
                  "valortjrnCorrigido": _dinheiro(efe["fdj"]), "valorfpgeCorrigido": _dinheiro(efe["funaf"]),
                  "valorfrmpCorrigido": _dinheiro(efe["frmp"]), "valorissqnCorrigido": _dinheiro(efe["iss"]),
                  "valorpagoCorrigido": _dinheiro(sum(efe.values()))})
    numero = ato["numero_ato"] or ""
    if _em(s, EXIGE["livro"]):
        l["livro"] = ato["livro"] or "1"
    if _em(s, EXIGE["folhas"]):
        l["folhas"] = re.sub(r"\D", "", ato["folha"] or "") or "1"
    if _em(s, EXIGE["protocolo"]):
        pren = dados.get("prenotacao") or dados.get("protocolo_titulo") or numero or (protocolo["numero"] if protocolo else "")
        l["protocolo"] = pren
        l["dataprotocolo"] = _data_iso(dados.get("data_protocolo", "")) or (protocolo["criado_em"][:10] if protocolo else iso_data)
    if _em(s, EXIGE["termo"]):
        l["termo"] = re.sub(r"\D", "", numero) or "1"
    if _em(s, EXIGE["numerodeordem"]):
        l["numerodeordem"] = re.sub(r"\D", "", numero) or "1"
    if _em(s, EXIGE["matricula"]):
        l["matricula"] = dados.get("matricula") or numero
    if _em(s, EXIGE["registro"]):
        l["registro"] = f"R-{dados.get('sequencia') or numero}"
    if _em(s, EXIGE["averbacao"]):
        l["averbacao"] = f"AV-{dados.get('sequencia') or numero}"
    if _em(s, EXIGE["crlv"]):
        l["crlv"] = dados.get("crlv", "")
    if tipo and tipo.partes:
        l["partes"] = ",".join(x for x in (_docs(dados.get(c, "")) for c in tipo.partes) if x)
    if tipo and tipo.credor:
        l["credor"] = _docs(dados.get(tipo.credor, ""))
    for k, val in (lanc.get("extra") or {}).items():
        if k == "dataDeCasamento":
            val = _data_iso(val)
        if val not in (None, ""):
            l[k] = val
    return l


def validar(selo: dict) -> list[str]:
    """Confere as tags obrigatórias antes de transmitir (para não perder o selo por recusa)."""
    erros = []
    if "status" not in selo and any(_em(l["referenciaDeCustas"], STATUS_OBRIGATORIO) for l in selo["lancamentos"]):
        erros.append("Falta o status do andamento do selo (Tabelas 1 a 5 do manual)")
    if selo.get("status") == 20 and not selo.get("tipoDeIntimacaoDeProtesto"):
        erros.append("Protesto protocolizado exige o tipo de intimação")
    if selo.get("status") == 24 and any(l["referenciaDeCustas"].startswith("21") for l in selo["lancamentos"]) \
            and not selo.get("motivoCancelamentoDeProtesto"):
        erros.append("Cancelamento de protesto exige o motivo do cancelamento")
    if selo.get("isento") == 1 and not selo.get("motivoDaIsencao"):
        erros.append("Selo isento exige o motivo da isenção (Tabela 10 do manual)")
    for i, l in enumerate(selo["lancamentos"], 1):
        s = l["referenciaDeCustas"]
        for tag in ("livro", "folhas", "protocolo", "dataprotocolo", "termo", "numerodeordem", "matricula", "registro", "averbacao", "partes",
                    "credor", "crlv"):
            if _em(s, EXIGE[tag]) and not str(l.get(tag, "")).strip():
                erros.append(f"Lançamento {i} ({s}): a tag <{tag}> é obrigatória para este serviço")
        if int(l.get("quantidade") or 1) > quantidade_admitida(s):
            erros.append(f"Lançamento {i} ({s}): quantidade maior que 1 não é admitida para este serviço (Tabela 23)")
    return erros


def xml_selo(selo: dict) -> str:
    ordem = ["id", "status", "tipoDeIntimacaoDeProtesto", "motivoCancelamentoDeProtesto", "cortesia", "valorcortesia", "isento",
             "motivoDaIsencao", "referenteSelo", "objeto", "origem", "servidor", "visivelinternet", "observacao"]
    partes = [_el(k, selo.get(k)) for k in ordem if k in selo]
    for l in selo["lancamentos"]:
        partes.append("<lancamentos>" + "".join(_el(k, val) for k, val in l.items()) + "</lancamentos>")
    for a in selo.get("lancamentoadicional", []):
        partes.append("<lancamentoadicional>" + _el("descricao", a["descricao"]) + _el("valor", _dinheiro(a["valor"])) + "</lancamentoadicional>")
    return "<selos>" + "".join(partes) + "</selos>"


# ----------------------------------------------------------------- transmissão, consulta e cancelamento

def _evento(con, selo_id: int, operacao: str, status, valido, mensagem: str, req: str = "", resp: str = "", usuario_id=None) -> None:
    con.execute("INSERT INTO selo_eventos(selo_id, quando, operacao, status_siex, valido, mensagem, requisicao, resposta, usuario_id)"
                " VALUES (?,?,?,?,?,?,?,?,?)", (selo_id, agora(), operacao, status, valido, mensagem[:2000], req[:20000], resp[:20000], usuario_id))


def transmitir(con, serv, selo_ids: list[int], usuario_id=None) -> dict:
    """Transmite (ou retransmite) os selos ao SIEX com o conteúdo guardado em selos.lancamentos."""
    linhas = [um(con, "SELECT * FROM selos WHERE id = ?", i) for i in selo_ids]
    linhas = [s for s in linhas if s and s["lancamentos"]]
    if not linhas:
        return {"ok": 0, "erro": 0, "simulado": 0, "mensagens": []}
    res = {"ok": 0, "erro": 0, "simulado": 0, "mensagens": []}
    cargas = []
    for s in linhas:
        carga = json.loads(s["lancamentos"])
        erros = validar(carga)
        if erros:
            con.execute("UPDATE selos SET transmissao = 'erro', siex_erro = ? WHERE id = ?", ("; ".join(erros), s["id"]))
            _evento(con, s["id"], "validacao_local", carga.get("status"), 0, "; ".join(erros), xml_selo(carga), "", usuario_id)
            res["erro"] += 1
            res["mensagens"].append(f"{s['codigo']}: " + "; ".join(erros))
        else:
            cargas.append((s, carga))
    if not cargas:
        return res
    ok, msg = pronto(serv)
    if not ok:
        for s, carga in cargas:
            situacao = "simulado" if ambiente(serv) == "simulado" else "pendente"
            con.execute("UPDATE selos SET transmissao = ?, transmitido_em = ?, status_siex = ?, siex_erro = ? WHERE id = ?",
                        (situacao, agora(), carga.get("status"), "" if situacao == "simulado" else msg, s["id"]))
            _evento(con, s["id"], "transmitirLote", carga.get("status"), None,
                    "MODO SIMULADO: nada foi enviado ao TJRN." if situacao == "simulado" else msg, xml_selo(carga), "", usuario_id)
            res["simulado" if situacao == "simulado" else "erro"] += 1
        if ambiente(serv) != "simulado":
            res["mensagens"].append(msg)
        return res
    corpo = "<res:transmitirLote><loteDeSelo>" + "".join(xml_selo(c) for _, c in cargas) + f"</loteDeSelo>{_el('cartorio', _cns(serv))}</res:transmitirLote>"
    try:
        raiz = _post(serv, corpo)
    except ErroSiex as e:
        for s, carga in cargas:
            con.execute("UPDATE selos SET transmissao = 'pendente', siex_erro = ? WHERE id = ?", (str(e), s["id"]))
            _evento(con, s["id"], "transmitirLote", carga.get("status"), None, str(e), xml_selo(carga), "", usuario_id)
            res["erro"] += 1
        res["mensagens"].append(str(e))
        return res
    resposta = ET.tostring(raiz, encoding="unicode")
    retorno = {(_texto(x, "codigo")): x for x in _filhos(raiz, "selo")}
    lote = _texto(raiz, "loteDeRecebimentoID")
    for s, carga in cargas:
        x = retorno.get(s["codigo"])
        valido = x is not None and _texto(x, "valido").lower() == "true"
        mensagem = (_texto(x, "mensagemErroGeral") or _texto(x, "mensagensErro")) if x is not None else _texto(raiz, "statusFinalDaTransmissao")
        con.execute("UPDATE selos SET transmissao = ?, transmitido_em = ?, status_siex = ?, siex_erro = ?, siex_lote = ?, resposta = ? WHERE id = ?",
                    ("transmitido" if valido else "erro", agora(), carga.get("status"), "" if valido else mensagem, lote, resposta[:4000], s["id"]))
        _evento(con, s["id"], "transmitirLote", carga.get("status"), int(valido), mensagem or "Atualizado", xml_selo(carga), resposta, usuario_id)
        res["ok" if valido else "erro"] += 1
        if not valido:
            res["mensagens"].append(f"{s['codigo']}: {mensagem}")
    return res


def pendentes(con) -> list:
    return todos(con, "SELECT * FROM selos WHERE situacao = 'utilizado' AND transmissao IN ('pendente','erro') ORDER BY utilizado_em")


def consultar(con, serv, codigos: list[str]) -> list[dict]:
    ok, msg = pronto(serv)
    if not ok:
        saida = []
        for c in codigos:
            s = um(con, "SELECT * FROM selos WHERE codigo = ?", c)
            saida.append({"codigo": c, "simulado": True, "situacao": (s["situacao"] if s else "desconhecido"), "mensagem": msg,
                          "status": s["status_siex"] if s else None})
        return saida
    corpo = "<res:consultarSelos><loteDeSelo>" + "".join(f"<selos>{_el('codigo', c)}</selos>" for c in codigos) + "</loteDeSelo></res:consultarSelos>"
    raiz = _post(serv, corpo)
    saida = []
    for x in _filhos(raiz, "selos"):
        saida.append({"codigo": _texto(x, "codigo"), "cartorio": _texto(x, "cartorio"), "isento": _texto(x, "isento"),
                      "dataAtualizacao": _texto(x, "dataAtualizacao"), "funcionario": _texto(x, "funcionarioQueUtilizou"),
                      "objeto": _texto(x, "objeto"), "status": _texto(x, "statusDoAndamentoDoSelo"), "lote": _texto(x, "loteDeGeracao"),
                      "guia_selo": _texto(x, "statusDaGuiaDoSelo"), "guia_taxas": _texto(x, "statusDaGuiaDeTaxas"), "simulado": False})
    return saida


def cancelar(con, serv, itens: list[tuple[int, str, int]], usuario_id=None) -> dict:
    """Cancela selos no SIEX. itens = [(selo_id, descrição, motivo 1|2|3)]."""
    linhas = [(um(con, "SELECT * FROM selos WHERE id = ?", i), d, m) for i, d, m in itens]
    ok, msg = pronto(serv)
    res = {"ok": 0, "erro": 0, "mensagens": []}
    if not ok:
        for s, d, m in linhas:
            _evento(con, s["id"], "cancelarLote", None, None, ("MODO SIMULADO: " if ambiente(serv) == "simulado" else "") + f"motivo {m} – {d}. {msg}",
                    "", "", usuario_id)
            res["ok" if ambiente(serv) == "simulado" else "erro"] += 1
        if ambiente(serv) != "simulado":
            res["mensagens"].append(msg)
        return res
    corpo = ("<res:cancelarLote><loteDeSelo>" + "".join(f"<selos>{_el('id', s['codigo'])}{_el('descricao', d[:250])}{_el('motivo', m)}</selos>"
                                                         for s, d, m in linhas)
             + f"</loteDeSelo>{_el('cartorio', _cns(serv))}</res:cancelarLote>")
    raiz = _post(serv, corpo)
    resposta = ET.tostring(raiz, encoding="unicode")
    retorno = {(_texto(x, "codigo")): x for x in _filhos(raiz, "selo")}
    for s, d, m in linhas:
        x = retorno.get(s["codigo"])
        valido = x is not None and _texto(x, "valido").lower() == "true"
        mensagem = (_texto(x, "mensagemErroGeral") if x is not None else _texto(raiz, "statusFinalDaTransmissao")) or "Cancelado"
        _evento(con, s["id"], "cancelarLote", None, int(valido), mensagem, corpo, resposta, usuario_id)
        res["ok" if valido else "erro"] += 1
        if not valido:
            res["mensagens"].append(f"{s['codigo']}: {mensagem}")
    return res
