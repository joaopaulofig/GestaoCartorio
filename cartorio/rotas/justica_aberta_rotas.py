"""Cadastro da serventia no padrão do Justiça Aberta (CNJ) e apoio aos lançamentos periódicos no portal."""
from __future__ import annotations

import json
from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import Response

from .. import auditoria, catalogo, selos, servicos
from .. import validacao as v
from ..config import config
from ..db import agora, todos, um
from ..integracoes import justica_aberta as ja
from ..web import con_de, exigir, form_de, ip_de, pagina, voltar

router = APIRouter()
URL = "/admin/justica-aberta"
EDITAVEIS = [c for c, _, _ in ja.CAMPOS if c != "ja_unidade_interligada"]


def _ctx(con, **extra):
    serv = servicos.serventia(con)
    subs = todos(con, "SELECT * FROM serventia_substitutos ORDER BY fim <> '', nome")
    hoje = date.today()
    ano, sem = ja.semestre_de(hoje)
    # o envio que vence a seguir é o do semestre anterior
    ano_ref, sem_ref = (ano, 1) if sem == 2 else (ano - 1, 2)
    extras = servicos.feriados_extras(con)
    mes_ref = f"{(hoje.year if hoje.month > 1 else hoje.year - 1)}-{(hoje.month - 1 or 12):02d}"
    envios = todos(con, "SELECT e.*, u.nome AS usuario FROM justica_aberta_envios e LEFT JOIN usuarios u ON u.id = e.usuario_id ORDER BY lancado_em DESC LIMIT 24")
    feitos = {(e["tipo"], e["referencia"]) for e in envios}
    return dict(
        CAMPOS=ja.CAMPOS, ATRIBUICOES_JA=ja.ATRIBUICOES_JA, SIT_RESP=ja.SITUACOES_RESPONSAVEL, SIT_SERV=ja.SITUACOES_SERVENTIA,
        PORTAL=ja.PORTAL, substitutos=subs, pendencias=ja.pendencias(serv), envios=envios,
        prod=ja.produtividade(con, ano_ref, sem_ref), prazo_sem=ja.prazo_semestral(ano_ref, sem_ref, extras),
        ref_sem=f"{ano_ref}-S{sem_ref}", sem_feito=("semestral", f"{ano_ref}-S{sem_ref}") in feitos,
        mes_ref=mes_ref, prazo_mes=ja.prazo_mensal(hoje), mes_feito=("mensal", mes_ref) in feitos,
        pode_consultar=config.modo_integracoes != "simulado", **extra)


@router.get(URL)
def tela(request: Request):
    exigir(request, "admin.config")
    return pagina(request, "admin/justica_aberta.html", **_ctx(con_de(request)))


def _validar(vals: dict) -> str:
    if vals.get("cns") and len(selos.cns_digitos(vals["cns"])) != 6:
        return "CNS inválido: use o formato 00.000-0 (6 dígitos)"
    if vals.get("cnpj") and not v.cnpj_valido(vals["cnpj"]):
        return "CNPJ da serventia inválido"
    if vals.get("oficial_cpf") and not v.cpf_valido(vals["oficial_cpf"]):
        return "CPF do responsável inválido"
    if vals.get("cep") and len(ja.so_digitos(vals["cep"])) != 8:
        return "CEP deve ter 8 dígitos"
    if vals.get("ja_situacao_responsavel") and vals["ja_situacao_responsavel"] not in ja.SITUACOES_RESPONSAVEL:
        return "Situação do responsável inválida"
    if vals.get("ja_situacao_serventia") and vals["ja_situacao_serventia"] not in ja.SITUACOES_SERVENTIA:
        return "Situação da serventia inválida"
    return ""


@router.post(URL)
async def salvar(request: Request):
    con = con_de(request)
    u = exigir(request, "admin.config")
    f = await form_de(request)
    vals = {c: (f.get(c) or "").strip()[:300] for c in EDITAVEIS}
    vals["uf"] = (vals["uf"] or "RN").upper()[:2]
    vals["ja_unidade_interligada"] = "sim" if f.get("ja_unidade_interligada") == "1" else ""
    if vals["cns"]:
        vals["cns"] = ja.formatar_cns(vals["cns"])
    erro = _validar(vals)
    if erro:
        return voltar(URL, erro=erro)
    atr = [a for a in catalogo.ATRIBUICOES if f.get(f"atr_{a}") == "1"]
    if not atr:
        return voltar(URL, erro="Selecione ao menos um tipo de atribuição")
    antes = servicos.serventia(con)
    mudou = any(str(antes[c]) != vals[c] for c in vals) or antes["atribuicoes"] != ",".join(atr)
    # alterar o cadastro desfaz a conferência com o portal: o responsável precisa conferir de novo
    con.execute(f"UPDATE serventia SET {', '.join(c + ' = ?' for c in vals)}, atribuicoes = ?"
                + (", ja_conferido_em = '', ja_conferido_por = ''" if mudou else "") + " WHERE id = 1",
                list(vals.values()) + [",".join(atr)])
    auditoria.registrar(con, "admin.justica_aberta", u, "serventia", 1, vals | {"atribuicoes": atr}, ip_de(request))
    return voltar(URL, ok="Cadastro salvo." + (" Confira com o Justiça Aberta e marque como conferido." if mudou else ""))


def _proposta(request, con, campos: dict, origem: str):
    serv = servicos.serventia(con)
    dif = [(c, rot, str(serv[c] or ""), campos[c]) for c, rot, _ in ja.CAMPOS if c in campos and campos[c] != str(serv[c] or "")]
    return pagina(request, "admin/justica_aberta.html", **_ctx(con, proposta=dif, origem=origem))


@router.post(URL + "/consultar")
async def consultar(request: Request):
    con = con_de(request)
    exigir(request, "admin.config")
    f = await form_de(request)
    cns = f.get("cns") or servicos.serventia(con)["cns"]
    if config.modo_integracoes == "simulado":
        return voltar(URL, erro="Integrações em modo simulado: a consulta ao Justiça Aberta está desligada. Use a importação do JSON ou preencha à mão.")
    ok, r = ja.consultar_cns(cns)
    con.execute("UPDATE serventia SET ja_ultima_consulta = ? WHERE id = 1", (agora(),))
    if not ok:
        return voltar(URL, erro=r)
    return _proposta(request, con, r, f"consulta pública pelo CNS {ja.formatar_cns(cns)}")


@router.post(URL + "/importar")
async def importar(request: Request):
    con = con_de(request)
    exigir(request, "admin.config")
    f = await form_de(request)
    try:
        campos = ja.importar_json(f.get("json") or "")
    except ValueError:
        return voltar(URL, erro="O texto colado não é um JSON válido.")
    if not campos:
        return voltar(URL, erro="Nenhum campo reconhecido no JSON.")
    return _proposta(request, con, campos, "JSON importado")


@router.post(URL + "/aplicar")
async def aplicar(request: Request):
    con = con_de(request)
    u = exigir(request, "admin.config")
    f = await form_de(request)
    vals = {c: (f.get(f"novo_{c}") or "").strip()[:300] for c in EDITAVEIS if f.get(f"usar_{c}") == "1"}
    if not vals:
        return voltar(URL, erro="Nenhum campo marcado para aplicar.")
    erro = _validar(vals)
    if erro:
        return voltar(URL, erro=erro)
    con.execute(f"UPDATE serventia SET {', '.join(c + ' = ?' for c in vals)}, ja_conferido_em = '', ja_conferido_por = '' WHERE id = 1", list(vals.values()))
    auditoria.registrar(con, "admin.justica_aberta.importar", u, "serventia", 1, vals, ip_de(request))
    return voltar(URL, ok=f"{len(vals)} campo(s) atualizado(s) com os dados do Justiça Aberta. Revise e marque como conferido.")


@router.post(URL + "/conferir")
async def conferir(request: Request):
    con = con_de(request)
    u = exigir(request, "admin.config")
    await form_de(request)
    falta = ja.pendencias(servicos.serventia(con))
    if falta:
        return voltar(URL, erro="Complete antes de conferir: " + ", ".join(falta))
    con.execute("UPDATE serventia SET ja_conferido_em = ?, ja_conferido_por = ? WHERE id = 1", (agora(), u["nome"]))
    auditoria.registrar(con, "admin.justica_aberta.conferido", u, "serventia", 1, {}, ip_de(request))
    return voltar(URL, ok="Cadastro marcado como conferido com o Justiça Aberta.")


@router.post(URL + "/substitutos")
async def substituto_novo(request: Request):
    con = con_de(request)
    u = exigir(request, "admin.config")
    f = await form_de(request)
    nome, cpf = (f.get("nome") or "").strip()[:200], (f.get("cpf") or "").strip()[:20]
    if not nome:
        return voltar(URL + "#substitutos", erro="Informe o nome do substituto")
    if cpf and not v.cpf_valido(cpf):
        return voltar(URL + "#substitutos", erro="CPF do substituto inválido")
    cargo = f.get("cargo") if f.get("cargo") in ("substituto", "escrevente", "oficial_cumprimento") else "substituto"
    con.execute("INSERT INTO serventia_substitutos(nome, cpf, cargo, ato_designacao, inicio) VALUES (?,?,?,?,?)",
                (nome, cpf, cargo, (f.get("ato") or "").strip()[:200], (f.get("inicio") or "").strip()[:10]))
    con.execute("UPDATE serventia SET ja_conferido_em = '' WHERE id = 1")
    auditoria.registrar(con, "admin.substituto.incluir", u, "serventia_substitutos", nome, {"cargo": cargo}, ip_de(request))
    return voltar(URL + "#substitutos", ok="Substituto incluído.")


@router.post(URL + "/substitutos/{sid}/desligar")
async def substituto_desligar(request: Request, sid: int):
    con = con_de(request)
    u = exigir(request, "admin.config")
    await form_de(request)
    con.execute("UPDATE serventia_substitutos SET fim = ? WHERE id = ? AND fim = ''", (date.today().isoformat(), sid))
    con.execute("UPDATE serventia SET ja_conferido_em = '' WHERE id = 1")
    auditoria.registrar(con, "admin.substituto.desligar", u, "serventia_substitutos", sid, {}, ip_de(request))
    return voltar(URL + "#substitutos", ok="Desligamento registrado (o histórico é mantido, como no Justiça Aberta).")


@router.post(URL + "/lancamento")
async def registrar_lancamento(request: Request):
    """O responsável informa que lançou no portal o envio mensal ou semestral."""
    con = con_de(request)
    u = exigir(request, "admin.config")
    f = await form_de(request)
    tipo, ref = f.get("tipo"), (f.get("referencia") or "")[:10]
    if tipo not in ("mensal", "semestral") or not ref:
        return voltar(URL + "#envios", erro="Envio inválido")
    resumo = {}
    if tipo == "semestral":
        ano, sem = int(ref[:4]), int(ref[-1])
        resumo = ja.produtividade(con, ano, sem)
    con.execute("INSERT OR REPLACE INTO justica_aberta_envios(tipo, referencia, lancado_em, usuario_id, resumo, observacao) VALUES (?,?,?,?,?,?)",
                (tipo, ref, agora(), u["id"], json.dumps(resumo, ensure_ascii=False), (f.get("observacao") or "").strip()[:300]))
    auditoria.registrar(con, "admin.justica_aberta.lancamento", u, "justica_aberta_envios", ref, {"tipo": tipo}, ip_de(request))
    return voltar(URL + "#envios", ok="Lançamento no Justiça Aberta registrado.")


@router.get(URL + "/produtividade.csv")
def produtividade_csv(request: Request, ref: str):
    con = con_de(request)
    exigir(request, "admin.config")
    ano, sem = int(ref[:4]), int(ref[-1])
    p = ja.produtividade(con, ano, sem)
    serv = servicos.serventia(con)
    linhas = [f"CNS;{serv['cns']}", f"Serventia;{serv['nome']}", f"Período;{p['inicio']} a {p['fim']}", "",
              "Atribuição;Atos praticados;Atos gratuitos;Emolumentos brutos (R$)"]
    linhas += [f"{i['nome']};{i['atos']};{i['gratuitos']};{v.reais(i['valor'])}" for i in p["itens"]]
    linhas.append(f"Total;{p['total_atos']};;{v.reais(p['total_valor'])}")
    return Response("﻿" + "\r\n".join(linhas), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="justica-aberta-{ref}.csv"'})
