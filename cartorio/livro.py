"""Livro Diário Auxiliar da Receita e da Despesa (Provimento CNJ 45/2015, arts. 1º, "b", 5º a 12).

Receita: lançada por especialidade, individualizada, no dia da prática do ato, ainda que não recebida (art. 6º). Aqui entram só os
emolumentos; taxas, fundos e depósitos prévios são repasses/terceiros (art. 6º, §3º) e ficam fora.
Despesa: lançada no dia em que efetivada, com comprovante guardado por 5 anos (art. 8º). O ISS sobre emolumentos é despesa (art. 8º) e
entra automaticamente, calculado a partir dos atos.
O visto anual da autoridade judiciária (art. 11) e o termo de abertura/encerramento (art. 2º) são conferidos fora do sistema; o sistema
imprime os termos e guarda a data em que foram lavrados.
"""
from __future__ import annotations

import calendar
import csv
import io
import json
from datetime import date

from . import auditoria
from . import validacao as v
from .db import agora, todos, um

# Art. 8º do Provimento 45/2015 (resumo das alíneas); a lista é exemplificativa na norma, o texto fica no campo de descrição.
CATEGORIAS = {
    "locacao": "Locação de bens móveis e imóveis",
    "conservacao": "Obras de conservação e manutenção",
    "limpeza": "Limpeza e segurança",
    "informatica": "Equipamentos, software e serviços de informática",
    "arquivo": "Arquivo de segurança (microfilmagem/backup)",
    "material": "Material de expediente e consumo",
    "saude": "Plano de saúde de prepostos e do titular",
    "trabalhista": "Despesas trabalhistas (salários, FGTS, INSS, vales)",
    "cursos": "Cursos de aperfeiçoamento",
    "assessoria": "Assessorias jurídica, contábil e de engenharia",
    "agua_luz_tel": "Água, energia, telefone e internet",
    "iss": "ISS sobre emolumentos",
    "outras": "Outras despesas decorrentes do serviço delegado",
}


def _recebivel(con, a) -> dict:
    m = json.loads(a["memoria"] or "{}")
    comp = m.get("componentes") or {}
    return {"emolumento": comp.get("emolumento", 0) if not a["gratuito"] else 0, "iss": comp.get("iss", 0) if not a["gratuito"] else 0}


def mes(con, ano: int, mm: int) -> dict:
    ini, fim = date(ano, mm, 1), date(ano, mm, calendar.monthrange(ano, mm)[1])
    atos = todos(con, "SELECT a.*, p.numero AS protocolo FROM atos a JOIN protocolos p ON p.id = a.protocolo_id"
                      " WHERE a.situacao = 'selado' AND substr(a.concluido_em,1,10) BETWEEN ? AND ? ORDER BY a.concluido_em, a.id",
                 ini.isoformat(), fim.isoformat())
    dias: dict[str, dict] = {}

    def dia(d):
        return dias.setdefault(d, {"data": d, "receitas": [], "despesas": []})
    for a in atos:
        r = _recebivel(con, a)
        d = a["concluido_em"][:10]
        if r["emolumento"] > 0:
            ref = a["numero_ato"] or (f"L{a['livro']} f{a['folha']}" if a["livro"] else f"prot. {a['protocolo']}")
            dia(d)["receitas"].append({"atribuicao": a["atribuicao"], "descricao": f"{a['tipo']} · {ref}", "valor": r["emolumento"], "ato_id": a["id"]})
        if r["iss"] > 0:
            dia(d)["despesas"].append({"categoria": "iss", "descricao": f"ISS sobre emolumentos · {a['tipo']} · prot. {a['protocolo']}", "valor": r["iss"],
                                       "automatica": True, "comprovante": "", "fornecedor": "Município"})
    for x in todos(con, "SELECT * FROM livro_despesas WHERE data BETWEEN ? AND ? ORDER BY data, id", ini.isoformat(), fim.isoformat()):
        dia(x["data"])["despesas"].append({"categoria": x["categoria"], "descricao": x["descricao"], "valor": x["valor"], "automatica": False,
                                           "comprovante": x["comprovante"], "fornecedor": x["fornecedor"], "id": x["id"], "estorno": bool(x["estorno_de"]),
                                           "dedutivel_ir": bool(x["dedutivel_ir"])})
    lista = [dias[k] for k in sorted(dias)]
    for d in lista:
        d["total_receita"] = sum(r["valor"] for r in d["receitas"])
        d["total_despesa"] = sum(r["valor"] for r in d["despesas"])
    por_atr: dict[str, int] = {}
    for d in lista:
        for r in d["receitas"]:
            por_atr[r["atribuicao"]] = por_atr.get(r["atribuicao"], 0) + r["valor"]
    por_cat: dict[str, int] = {}
    for d in lista:
        for r in d["despesas"]:
            por_cat[r["categoria"]] = por_cat.get(r["categoria"], 0) + r["valor"]
    rec = sum(d["total_receita"] for d in lista)
    desp = sum(d["total_despesa"] for d in lista)
    nao_ded = sum(r["valor"] for d in lista for r in d["despesas"] if not r.get("dedutivel_ir", True))
    return {"ano": ano, "mes": mm, "dias": lista, "receita": rec, "despesa": desp, "saldo": rec - desp, "por_atribuicao": por_atr, "por_categoria": por_cat,
            "despesa_nao_dedutivel_ir": nao_ded, "saldo_ir": rec - (desp - nao_ded)}


def balanco_anual(con, ano: int) -> list[dict]:
    out = []
    for m in range(1, 13):
        r = mes(con, ano, m)
        out.append({"mes": m, "receita": r["receita"], "despesa": r["despesa"], "saldo": r["saldo"]})
    return out


def lancar_despesa(con, usuario, f: dict, ip: str = "") -> int:
    data = v.ler_data(f.get("data", ""))
    if not data or data > date.today():
        raise ValueError("Informe a data em que a despesa foi efetivada (não pode ser futura).")
    cat = f.get("categoria", "")
    if cat not in CATEGORIAS or cat == "iss":
        raise ValueError("Escolha a categoria da despesa (o ISS é lançado automaticamente).")
    valor = v.para_centavos(f.get("valor", ""))
    if valor <= 0:
        raise ValueError("Informe o valor da despesa.")
    desc = (f.get("descricao") or "").strip()
    if len(desc) < 5:
        raise ValueError("Descreva a despesa (o art. 8º exige que decorra da prestação do serviço delegado).")
    cur = con.execute("INSERT INTO livro_despesas(data, categoria, descricao, fornecedor, comprovante, valor, dedutivel_ir, usuario_id, criado_em) VALUES (?,?,?,?,?,?,?,?,?)",
                      (data.isoformat(), cat, desc[:300], (f.get("fornecedor") or "").strip()[:120], (f.get("comprovante") or "").strip()[:120], valor,
                       int(f.get("dedutivel_ir") == "1"), usuario["id"], agora()))
    auditoria.registrar(con, "livro.despesa", usuario, "livro_despesa", cur.lastrowid, {"data": data.isoformat(), "categoria": cat, "valor": valor}, ip)
    return cur.lastrowid


def estornar_despesa(con, usuario, despesa_id: int, motivo: str, ip: str = "") -> int:
    x = um(con, "SELECT * FROM livro_despesas WHERE id = ?", despesa_id)
    if not x or x["estorno_de"] or um(con, "SELECT 1 FROM livro_despesas WHERE estorno_de = ?", despesa_id):
        raise ValueError("Despesa não encontrada ou já estornada.")
    if len(motivo.strip()) < 10:
        raise ValueError("Informe o motivo do estorno (mínimo de 10 caracteres).")
    cur = con.execute("INSERT INTO livro_despesas(data, categoria, descricao, fornecedor, comprovante, valor, dedutivel_ir, estorno_de, motivo, usuario_id, criado_em)"
                      " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (date.today().isoformat(), x["categoria"], f"Estorno da despesa #{x['id']}: {x['descricao']}"[:300], x["fornecedor"], x["comprovante"], -x["valor"],
                       x["dedutivel_ir"], despesa_id, motivo.strip(), usuario["id"], agora()))
    auditoria.registrar(con, "livro.estorno", usuario, "livro_despesa", cur.lastrowid, {"de": despesa_id, "motivo": motivo.strip()}, ip)
    return cur.lastrowid


def csv_mes(m: dict, atribuicoes: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["data", "tipo", "especialidade_ou_categoria", "discriminacao", "comprovante", "valor"])
    for d in m["dias"]:
        for r in d["receitas"]:
            w.writerow([d["data"], "receita", atribuicoes.get(r["atribuicao"], r["atribuicao"]), r["descricao"], "", f"{r['valor'] / 100:.2f}".replace(".", ",")])
        for r in d["despesas"]:
            w.writerow([d["data"], "despesa", CATEGORIAS.get(r["categoria"], r["categoria"]), r["descricao"], r["comprovante"], f"{r['valor'] / 100:.2f}".replace(".", ",")])
    return buf.getvalue()
