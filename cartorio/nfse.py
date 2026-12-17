"""NFS-e dos serviços notariais e registrais (modo simulado e de homologação).

Contexto normativo (pesquisa de 04/12/2026; conferir antes da produção, ver docs/12):
- A NFS-e nacional (Comitê Gestor da NFS-e) tem layout DPS/NFS-e, atualizado pela NT 009 para IBS/CBS (LC 214/2025)
  e para identificadores alfanuméricos de CNPJ.
- A ANOREG/BR (Recomendação 002/2026) orienta emitir NFS-e individualizada por operação, usar o CNPJ já existente da
  serventia (o CPF do titular é admitido em caráter transitório) e manter a guia/nota mensal do ISS quando o município exigir.
- Não existe, nas fontes oficiais lidas, o termo "CNPJ técnico". Interpretação adotada: identificação do desenvolvedor
  (software house/integrador) do sistema emissor, gravada junto com a nota para rastreio. É distinto do CNPJ do emitente.

Nada aqui transmite à Prefeitura ou ao Ambiente Nacional: sem credenciais e certificado, o XML é gerado e guardado
com a marca de SIMULAÇÃO. A transmissão real entra na onda 7 do plano.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from decimal import ROUND_HALF_EVEN, Decimal
from xml.sax.saxutils import escape

from . import validacao as v
from .db import agora, proximo_numero, todos, transacao, um

AMBIENTES = {"simulado": "Simulado (nada é transmitido)", "homologacao": "Homologação (XML pronto para o ambiente de testes)"}


class ErroNfse(Exception):
    pass


def _q(x: Decimal) -> int:
    return int(x.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def emitente_pronto(serv) -> list[str]:
    """Pendências de configuração que impedem a emissão."""
    p = []
    doc = v.cnpj_normalizar(serv["nfse_emitente_doc"]) if serv["nfse_emitente_tipo"] == "cnpj" else v.so_digitos(serv["nfse_emitente_doc"])
    if serv["nfse_emitente_tipo"] == "cnpj":
        if not v.cnpj_alfa_valido(doc):
            p.append("CNPJ da serventia ausente ou inválido")
    elif not v.cpf_valido(doc):
        p.append("CPF do titular ausente ou inválido")
    if len(v.so_digitos(serv["nfse_cod_municipio"])) != 7:
        p.append("código IBGE do município (7 dígitos)")
    if not serv["iss_configurado"]:
        p.append("alíquota do ISS")
    if serv["tec_cnpj"] and not v.cnpj_alfa_valido(serv["tec_cnpj"]):
        p.append("CNPJ técnico informado é inválido")
    return p


def emitente_doc(serv) -> str:
    return v.cnpj_normalizar(serv["nfse_emitente_doc"]) if serv["nfse_emitente_tipo"] == "cnpj" else v.so_digitos(serv["nfse_emitente_doc"])


def atos_emitiveis(con, protocolo_id: int):
    """Atos com valor de emolumentos, concluídos e integralmente pagos, que ainda não têm nota ativa."""
    out = []
    for a in todos(con, "SELECT * FROM atos WHERE protocolo_id = ? AND situacao = 'selado' AND gratuito = 0 AND valor_total > 0 ORDER BY id", protocolo_id):
        cob = um(con, "SELECT situacao FROM cobrancas WHERE ato_id = ? AND situacao IN ('pendente','paga')", a["id"])
        if not cob or cob["situacao"] != "paga":
            continue
        if um(con, "SELECT 1 FROM nfse WHERE ato_id = ? AND situacao = 'emitida'", a["id"]):
            continue
        out.append(a)
    return out


def calcular_valores(serv, memoria: dict) -> dict:
    """Valor do serviço = emolumentos + ISS cobrado do usuário (decisão do oficial, 12/12/2026: o ISS integra o valor do serviço).
    A base do ISS e do IBS/CBS continua sendo o emolumento. Taxas e fundos são repasses e ficam fora do valor do serviço."""
    comp = memoria["componentes"]
    base = comp["emolumento"]
    iss = comp.get("iss", 0)
    repasses = sum(comp.get(k, 0) for k in ("fdj", "frmp", "fcrcpn", "funaf"))
    ibs = cbs = 0
    if serv["nfse_destacar_ibscbs"]:
        ibs = _q(Decimal(base) * Decimal(str(serv["nfse_ibs_pct"])) / 100)
        cbs = _q(Decimal(base) * Decimal(str(serv["nfse_cbs_pct"])) / 100)
    return {"servico": base + iss, "iss": iss, "repasses": repasses, "ibs": ibs, "cbs": cbs}


def _dec(c: int) -> str:
    return f"{c / 100:.2f}"


def montar_xml(serv, nota: dict) -> str:
    """DPS/NFS-e simplificada, no espírito do layout nacional. NÃO é o XML oficial assinado."""
    tipo = "CNPJ" if nota["emitente_tipo"] == "cnpj" else "CPF"
    tom = v.so_digitos(nota["tomador_doc"])
    tom_tag = "" if not tom else f"<{'CNPJ' if len(tom) == 14 else 'CPF'}>{tom}</{'CNPJ' if len(tom) == 14 else 'CPF'}>"
    ibscbs = ""
    if serv["nfse_destacar_ibscbs"]:
        ibscbs = (f"<IBSCBS><pIBS>{nota['ibs_pct']:.2f}</pIBS><vIBS>{_dec(nota['valor_ibs'])}</vIBS>"
                  f"<pCBS>{nota['cbs_pct']:.2f}</pCBS><vCBS>{_dec(nota['valor_cbs'])}</vCBS>"
                  "<obs>Valores informativos do período de teste; conferir a NT vigente</obs></IBSCBS>")
    tec = ""
    if nota["tec_cnpj"]:
        tec = (f"<infTecnico><CNPJDesenvolvedor>{nota['tec_cnpj']}</CNPJDesenvolvedor><sistema>{escape(serv['tec_sistema'])}</sistema>"
               f"<versao>{escape(serv['tec_versao'])}</versao></infTecnico>")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<NFSe versao="1.01" simulacao="{"true" if nota["ambiente"] == "simulado" else "false"}">'
        f'<infNFSe Id="{nota["chave"]}"><nNFSe>{nota["numero"]}</nNFSe><ambGer>{ "2" if nota["ambiente"] == "homologacao" else "0"}</ambGer>'
        f'<DPS><infDPS><tpAmb>{2 if nota["ambiente"] != "producao" else 1}</tpAmb><dhEmi>{nota["emitida_em"]}</dhEmi>'
        f'<verAplic>{escape(serv["tec_sistema"])} {escape(serv["tec_versao"])}</verAplic><serie>{escape(nota["serie"])}</serie><nDPS>{nota["numero"]}</nDPS>'
        f'<dCompet>{nota["competencia"]}</dCompet><cLocEmi>{v.so_digitos(serv["nfse_cod_municipio"])}</cLocEmi>'
        f'<prest><{tipo}>{nota["emitente_doc"]}</{tipo}>{"<IM>" + escape(serv["nfse_im"]) + "</IM>" if serv["nfse_im"] else ""}<xNome>{escape(serv["nome"])}</xNome></prest>'
        f'<toma>{tom_tag}<xNome>{escape(nota["tomador_nome"] or "Consumidor não identificado")}</xNome></toma>'
        f'<serv><cServ><cTribNac>{escape(serv["nfse_ctribnac"])}</cTribNac>{"<NBS>" + escape(serv["nfse_nbs"]) + "</NBS>" if serv["nfse_nbs"] else ""}'
        f'<xDescServ>{escape(nota["descricao"])}</xDescServ></cServ></serv>'
        f'<valores><vServPrest><vServ>{_dec(nota["valor_servico"])}</vServ></vServPrest>'
        f'<trib><tribMun><tribISSQN>1</tribISSQN><tpRetISSQN>1</tpRetISSQN><pAliq>{nota["aliquota_iss"]:.2f}</pAliq><vISSQN>{_dec(nota["valor_iss"])}</vISSQN></tribMun>'
        f'<totTrib><vRepasses>{_dec(nota["valor_repasses"])}</vRepasses></totTrib></trib>{ibscbs}</valores>{tec}'
        f'<selo>{escape(nota["selo_codigo"])}</selo></infDPS></DPS></infNFSe></NFSe>'
    )


def chave_acesso(serv, ambiente: str, numero: int, agora_dt: datetime, doc: str) -> str:
    """Chave de 50 posições no estilo do padrão nacional (simulada): município, ambiente, tipo e inscrição federal (14, aceita alfanumérico),
    número (13), AAMM, código numérico (9) e dígito verificador."""
    mun = v.so_digitos(serv["nfse_cod_municipio"]).zfill(7)
    insc = doc.zfill(14) if len(doc) <= 14 else doc[:14]
    tp = "2" if len(doc) == 11 else "1"
    cod = f"{int(hashlib.sha256(f'{doc}{numero}{agora_dt.isoformat()}'.encode()).hexdigest()[:12], 16) % 10**9:09d}"
    base = f"{mun}{'2' if ambiente == 'homologacao' else '0'}{tp}{insc}{numero:013d}{agora_dt:%y%m}{cod}"
    soma = sum((ord(c) - 48) * ((i % 9) + 2) for i, c in enumerate(reversed(base)))
    dv = 0 if soma % 11 < 2 else 11 - soma % 11
    return f"NFS{base}{dv}"


def emitir(con, serv, usuario, ato, ip: str = "") -> int:
    from . import auditoria
    pend = emitente_pronto(serv)
    if pend:
        raise ErroNfse("Configure em Administração → Fiscal: " + "; ".join(pend) + ".")
    if ato["situacao"] != "selado" or ato["gratuito"] or ato["valor_total"] <= 0:
        raise ErroNfse("Só atos concluídos, onerosos e pagos geram nota.")
    if not any(a["id"] == ato["id"] for a in atos_emitiveis(con, ato["protocolo_id"])):
        raise ErroNfse("O ato não está integralmente pago ou já tem nota ativa.")
    memoria = json.loads(ato["memoria"])
    val = calcular_valores(serv, memoria)
    prot = um(con, "SELECT p.*, pe.nome AS tomador, pe.documento AS tomador_doc FROM protocolos p LEFT JOIN pessoas pe ON pe.id = p.apresentante_id WHERE p.id = ?",
              ato["protocolo_id"])
    selo = um(con, "SELECT codigo FROM selos WHERE ato_id = ? AND situacao != 'cancelado' ORDER BY ordem, id LIMIT 1", ato["id"])
    from . import catalogo
    desc = f"{catalogo.tipo(ato['tipo']).nome} – protocolo {prot['numero']} (emolumentos; repasses e taxas fora do valor do serviço)"
    doc = emitente_doc(serv)
    with transacao(con):
        agora_dt = datetime.now().replace(microsecond=0)
        numero = proximo_numero(con, f"nfse:{serv['nfse_ambiente']}:{serv['nfse_serie']}")
        nota = {"numero": numero, "serie": serv["nfse_serie"], "ambiente": serv["nfse_ambiente"], "emitente_tipo": serv["nfse_emitente_tipo"],
                "emitente_doc": doc, "tec_cnpj": v.cnpj_normalizar(serv["tec_cnpj"]), "tomador_nome": prot["tomador"] or "",
                "tomador_doc": prot["tomador_doc"] or "", "descricao": desc, "valor_servico": val["servico"], "valor_repasses": val["repasses"],
                "aliquota_iss": memoria["iss_percentual"], "valor_iss": val["iss"],
                "ibs_pct": serv["nfse_ibs_pct"] if serv["nfse_destacar_ibscbs"] else 0, "cbs_pct": serv["nfse_cbs_pct"] if serv["nfse_destacar_ibscbs"] else 0,
                "valor_ibs": val["ibs"], "valor_cbs": val["cbs"], "emitida_em": agora_dt.isoformat(), "competencia": agora_dt.strftime("%Y-%m-%d"),
                "selo_codigo": selo["codigo"] if selo else ""}
        nota["chave"] = chave_acesso(serv, nota["ambiente"], numero, agora_dt, doc)
        xml = montar_xml(serv, nota)
        h = hashlib.sha256(xml.encode()).hexdigest()
        cur = con.execute(
            "INSERT INTO nfse(numero, serie, protocolo_id, ato_id, ambiente, competencia, emitida_em, emitente_tipo, emitente_doc, tec_cnpj, tomador_nome,"
            " tomador_doc, descricao, valor_servico, valor_repasses, aliquota_iss, valor_iss, ibs_pct, cbs_pct, valor_ibs, valor_cbs, chave, xml, hash,"
            " selo_codigo, usuario_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (numero, nota["serie"], ato["protocolo_id"], ato["id"], nota["ambiente"], nota["competencia"], nota["emitida_em"], nota["emitente_tipo"], doc,
             nota["tec_cnpj"], nota["tomador_nome"], nota["tomador_doc"], desc, nota["valor_servico"], nota["valor_repasses"], nota["aliquota_iss"],
             nota["valor_iss"], nota["ibs_pct"], nota["cbs_pct"], nota["valor_ibs"], nota["valor_cbs"], nota["chave"], xml, h, nota["selo_codigo"], usuario["id"]))
        auditoria.registrar(con, "nfse.emitir", usuario, "nfse", cur.lastrowid, {"numero": numero, "ato": ato["id"], "ambiente": nota["ambiente"], "valor": val["servico"]}, ip)
    return cur.lastrowid


def cancelar(con, usuario, nota_id: int, motivo: str, ip: str = "") -> None:
    from . import auditoria
    n = um(con, "SELECT * FROM nfse WHERE id = ?", nota_id)
    if not n or n["situacao"] != "emitida":
        raise ErroNfse("Nota não encontrada ou já cancelada.")
    if len(motivo.strip()) < 15:
        raise ErroNfse("Informe o motivo do cancelamento (mínimo de 15 caracteres).")
    con.execute("UPDATE nfse SET situacao = 'cancelada', cancelada_em = ?, cancelamento_motivo = ? WHERE id = ?", (agora(), motivo.strip(), nota_id))
    auditoria.registrar(con, "nfse.cancelar", usuario, "nfse", nota_id, {"motivo": motivo.strip()}, ip)
