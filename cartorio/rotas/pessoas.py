"""Cadastro de pessoas com minimização, mascaramento e registro de acesso (LGPD)."""
from __future__ import annotations

import json

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from .. import auditoria
from .. import validacao as v
from ..db import agora, todos, um
from ..seguranca import mascarar_documento, pode
from ..web import con_de, exigir, form_de, ip_de, pagina, voltar

router = APIRouter()

CAMPOS = ["tipo", "nome", "documento", "rg", "nascimento", "estado_civil", "profissao", "nacionalidade", "endereco", "email", "telefone",
          "filiacao_pai", "filiacao_mae"]


def _validar(f: dict) -> list[str]:
    erros = []
    if f.get("tipo") not in ("PF", "PJ"):
        erros.append("Escolha pessoa física ou jurídica")
    if len((f.get("nome") or "").strip()) < 3:
        erros.append("Informe o nome completo")
    doc = f.get("documento", "")
    if doc:
        if f.get("tipo") == "PF" and not v.cpf_valido(doc):
            erros.append("CPF inválido")
        if f.get("tipo") == "PJ" and not v.cnpj_valido(doc):
            erros.append("CNPJ inválido")
    if f.get("email") and "@" not in f["email"]:
        erros.append("E-mail inválido")
    if f.get("telefone") and not v.telefone_valido(f["telefone"]):
        erros.append("Telefone inválido (DDD + número)")
    if f.get("filiacao_pai") or f.get("filiacao_mae"):  # quando informada, sempre pai e mãe, cada um no seu campo
        erros += v.validar_filiacao(f.get("filiacao_pai", ""), f.get("filiacao_mae", ""))
    return erros


@router.get("/pessoas")
def lista(request: Request):
    con = con_de(request)
    exigir(request, "pessoa.ver")
    q = (request.query_params.get("q") or "").strip()
    pessoas = []
    if q:
        dig = v.so_digitos(q)
        if len(dig) in (11, 14):
            pessoas = todos(con, "SELECT * FROM pessoas WHERE documento = ? LIMIT 50", v.formatar_documento(dig))
        else:
            pessoas = todos(con, "SELECT * FROM pessoas WHERE nome LIKE ? AND anonimizada = 0 ORDER BY nome LIMIT 50", f"%{q}%")
    else:
        pessoas = todos(con, "SELECT * FROM pessoas WHERE anonimizada = 0 ORDER BY id DESC LIMIT 30")
    return pagina(request, "pessoas/lista.html", pessoas=pessoas, q=q)


@router.get("/api/pessoas")
def api_buscar(request: Request):
    con = con_de(request)
    exigir(request, "pessoa.ver")
    q = (request.query_params.get("q") or "").strip()
    if len(q) < 3:
        return JSONResponse([])
    dig = v.so_digitos(q)
    if len(dig) in (11, 14):
        rows = todos(con, "SELECT id, tipo, nome, documento FROM pessoas WHERE documento = ? LIMIT 10", v.formatar_documento(dig))
    else:
        rows = todos(con, "SELECT id, tipo, nome, documento FROM pessoas WHERE nome LIKE ? AND anonimizada = 0 ORDER BY nome LIMIT 10", f"%{q}%")
    return JSONResponse([{"id": r["id"], "tipo": r["tipo"], "nome": r["nome"], "documento": mascarar_documento(r["documento"])} for r in rows])


@router.get("/pessoas/nova")
def nova_form(request: Request):
    exigir(request, "pessoa.editar")
    return pagina(request, "pessoas/form.html", p={"tipo": "PF"}, nova=True, volta=request.query_params.get("volta", ""))


@router.post("/pessoas/nova")
async def nova(request: Request):
    con = con_de(request)
    u = exigir(request, "pessoa.editar")
    f = await form_de(request)
    erros = _validar(f)
    doc = v.formatar_documento(f.get("documento", "")) if f.get("documento") else ""
    if doc and um(con, "SELECT 1 FROM pessoas WHERE documento = ?", doc):
        erros.append("Já existe pessoa com este CPF/CNPJ. Use a busca.")
    if erros:
        return pagina(request, "pessoas/form.html", p=f, nova=True, erro="; ".join(erros), volta=f.get("volta", ""))
    dados = {c: (f.get(c) or "").strip()[:500] for c in CAMPOS}
    dados["documento"] = doc
    cur = con.execute(f"INSERT INTO pessoas({', '.join(CAMPOS)}, criado_em, criado_por) VALUES ({', '.join('?' * len(CAMPOS))}, ?, ?)",
                      [dados[c] for c in CAMPOS] + [agora(), u["id"]])
    pid = cur.lastrowid
    if f.get("consentimento_contato") == "1" and (dados["email"] or dados["telefone"]):
        con.execute("INSERT INTO consentimentos(pessoa_id, finalidade, canal, concedido_em, usuario_id, evidencia) VALUES (?,?,?,?,?,?)",
                    (pid, "Avisos sobre o andamento dos serviços", "e-mail/telefone/WhatsApp", agora(), u["id"], "Declarado no balcão"))
    auditoria.registrar(con, "pessoa.criar", u, "pessoa", pid, {"tipo": dados["tipo"]}, ip_de(request))
    volta = f.get("volta", "")
    if volta.startswith("/protocolos/novo"):
        return voltar(f"{volta}{'&' if '?' in volta else '?'}apresentante_id={pid}", ok="Pessoa cadastrada.")
    return voltar(f"/pessoas/{pid}", ok="Pessoa cadastrada.")


@router.get("/pessoas/{pid}")
def detalhe(request: Request, pid: int):
    con = con_de(request)
    u = exigir(request, "pessoa.ver")
    p = um(con, "SELECT * FROM pessoas WHERE id = ?", pid)
    if not p:
        return voltar("/pessoas", erro="Pessoa não encontrada")
    revelado = request.query_params.get("revelar") == "1" and pode(u, "pessoa.revelar")
    if revelado:
        auditoria.registrar(con, "pessoa.revelar", u, "pessoa", pid, {"finalidade": request.query_params.get("finalidade", "")[:200]}, ip_de(request))
    protocolos = todos(con, "SELECT * FROM protocolos WHERE apresentante_id = ? ORDER BY id DESC LIMIT 30", pid)
    consent = todos(con, "SELECT * FROM consentimentos WHERE pessoa_id = ? ORDER BY id DESC", pid)
    return pagina(request, "pessoas/detalhe.html", p=p, revelado=revelado, protocolos=protocolos, consentimentos=consent)


@router.get("/pessoas/{pid}/editar")
def editar_form(request: Request, pid: int):
    con = con_de(request)
    u = exigir(request, "pessoa.editar")
    p = um(con, "SELECT * FROM pessoas WHERE id = ?", pid)
    auditoria.registrar(con, "pessoa.revelar", u, "pessoa", pid, {"finalidade": "edição de cadastro"}, ip_de(request))
    return pagina(request, "pessoas/form.html", p=p, nova=False)


@router.post("/pessoas/{pid}/editar")
async def editar(request: Request, pid: int):
    con = con_de(request)
    u = exigir(request, "pessoa.editar")
    f = await form_de(request)
    antes = um(con, "SELECT * FROM pessoas WHERE id = ?", pid)
    erros = _validar(f)
    if erros:
        return pagina(request, "pessoas/form.html", p=f | {"id": pid}, nova=False, erro="; ".join(erros))
    dados = {c: (f.get(c) or "").strip()[:500] for c in CAMPOS}
    dados["documento"] = v.formatar_documento(dados["documento"]) if dados["documento"] else ""
    alterados = [c for c in CAMPOS if (antes[c] or "") != dados[c]]
    con.execute(f"UPDATE pessoas SET {', '.join(c + ' = ?' for c in CAMPOS)} WHERE id = ?", [dados[c] for c in CAMPOS] + [pid])
    # Atos já praticados guardam o snapshot da qualificação; o cadastro não reescreve o histórico (escopo §3.2)
    auditoria.registrar(con, "pessoa.editar", u, "pessoa", pid, {"campos_alterados": alterados}, ip_de(request))
    return voltar(f"/pessoas/{pid}", ok="Cadastro atualizado. Atos já praticados mantêm a qualificação da época.")


@router.post("/pessoas/{pid}/consentimento")
async def consentimento(request: Request, pid: int):
    con = con_de(request)
    u = exigir(request, "pessoa.editar")
    f = await form_de(request)
    if f.get("acao") == "revogar":
        con.execute("UPDATE consentimentos SET revogado_em = ? WHERE id = ? AND pessoa_id = ?", (agora(), int(f.get("cid", 0)), pid))
        auditoria.registrar(con, "lgpd.consentimento_revogar", u, "pessoa", pid, {"consentimento": f.get("cid")}, ip_de(request))
        return voltar(f"/pessoas/{pid}", ok="Consentimento revogado.")
    fin = (f.get("finalidade") or "").strip()
    if len(fin) < 5:
        return voltar(f"/pessoas/{pid}", erro="Informe a finalidade do consentimento")
    con.execute("INSERT INTO consentimentos(pessoa_id, finalidade, canal, concedido_em, usuario_id, evidencia) VALUES (?,?,?,?,?,?)",
                (pid, fin[:200], (f.get("canal") or "")[:100], agora(), u["id"], (f.get("evidencia") or "")[:300]))
    auditoria.registrar(con, "lgpd.consentimento", u, "pessoa", pid, {"finalidade": fin}, ip_de(request))
    return voltar(f"/pessoas/{pid}", ok="Consentimento registrado.")


@router.post("/pessoas/{pid}/eliminar-contatos")
async def eliminar_contatos(request: Request, pid: int):
    """Eliminação de dados opcionais (contato). Dados de atos são conservados por obrigação legal (LGPD art. 16, I)."""
    con = con_de(request)
    u = exigir(request, "lgpd.gerir")
    await form_de(request)
    con.execute("UPDATE pessoas SET email = '', telefone = '' WHERE id = ?", (pid,))
    con.execute("UPDATE consentimentos SET revogado_em = COALESCE(revogado_em, ?) WHERE pessoa_id = ?", (agora(), pid))
    auditoria.registrar(con, "lgpd.eliminar_contatos", u, "pessoa", pid, None, ip_de(request))
    return voltar(f"/pessoas/{pid}", ok="Contatos opcionais eliminados e consentimentos revogados.")


@router.get("/pessoas/{pid}/exportar")
def exportar(request: Request, pid: int):
    """Relatório ao titular (LGPD art. 18, II): dados cadastrais, consentimentos e protocolos."""
    con = con_de(request)
    u = exigir(request, "lgpd.gerir")
    p = um(con, "SELECT * FROM pessoas WHERE id = ?", pid)
    if not p:
        return voltar("/pessoas", erro="Pessoa não encontrada")
    dados = {
        "gerado_em": agora(),
        "controlador": "Serventia extrajudicial (delegatário)",
        "pessoa": dict(p),
        "consentimentos": [dict(c) for c in todos(con, "SELECT * FROM consentimentos WHERE pessoa_id = ?", pid)],
        "protocolos": [dict(r) for r in todos(con, "SELECT numero, atribuicao, situacao, criado_em FROM protocolos WHERE apresentante_id = ?", pid)],
        "observacao": "Dados constantes de atos e livros são conservados por obrigação legal (Lei 8.935/1994, art. 46; LGPD art. 16, I) e são "
                      "fornecidos por certidão, na forma da lei.",
    }
    auditoria.registrar(con, "lgpd.exportar", u, "pessoa", pid, None, ip_de(request))
    return Response(json.dumps(dados, ensure_ascii=False, indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="titular-{pid}.json"'})
