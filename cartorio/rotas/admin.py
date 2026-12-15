"""Administração: serventia, usuários, emolumentos e backup."""
from __future__ import annotations

import hashlib
import re
import sqlite3
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse

from .. import auditoria, catalogo, competencias, selos, seguranca, servicos
from ..integracoes import siex
from .. import validacao as v
from ..config import config
from ..db import agora, todos, um
from ..semente import senha_aleatoria
from ..web import con_de, exigir, form_de, ip_de, pagina, voltar

router = APIRouter()

CAMPOS_SERV = ["nome", "cns", "municipio", "encarregado_nome", "encarregado_email",
               "classe_prov213", "url_validacao_selo", "expediente_inicio", "expediente_fim", "edital_site"]


@router.get("/admin")
def inicio(request: Request):
    exigir(request, "admin.config")
    return voltar("/admin/serventia")


@router.get("/admin/serventia")
def serventia_form(request: Request):
    exigir(request, "admin.config")
    return pagina(request, "admin/serventia.html", AMBIENTES=siex.AMBIENTES)


@router.post("/admin/serventia")
async def serventia_salvar(request: Request):
    con = con_de(request)
    u = exigir(request, "admin.config")
    f = await form_de(request)
    vals = {c: (f.get(c) or "").strip()[:300] for c in CAMPOS_SERV}
    atr = [a for a in catalogo.ATRIBUICOES if f.get(f"atr_{a}") == "1"]
    if not atr:
        return voltar("/admin/serventia", erro="Selecione ao menos uma atribuição")
    texto_iss = (f.get("iss_percentual") or "").strip().replace("%", "").replace(",", ".")
    try:
        iss = float(texto_iss)
        assert texto_iss and (iss == 0 or 2 <= iss <= 5)
    except (ValueError, AssertionError):
        return voltar("/admin/serventia", erro="Informe a alíquota do ISS do município: 0% (isenção/imunidade municipal) ou entre 2% e 5% "
                                                "(LC 116/2003, arts. 8º e 8º-A)")
    if vals["cns"] and len(selos.cns_digitos(vals["cns"])) != 6:
        return voltar("/admin/serventia", erro="CNS inválido: use o formato 00.000-0 (6 dígitos)")
    atual = um(con, "SELECT expediente_inicio, expediente_fim FROM serventia WHERE id = 1")
    for c_ in ("expediente_inicio", "expediente_fim"):
        v_ = (f.get(c_) or "").strip() or atual[c_]
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v_):
            return voltar("/admin/serventia", erro="Informe o horário de expediente no formato HH:MM (ex.: 08:00 e 17:00).")
        vals[c_] = v_
    if vals["expediente_fim"] <= vals["expediente_inicio"]:
        return voltar("/admin/serventia", erro="O fim do expediente deve ser depois do início.")
    ambiente = f.get("siex_ambiente") if f.get("siex_ambiente") in siex.AMBIENTES else "simulado"
    login = (f.get("siex_login") or "").strip()[:80]
    senha_nova = f.get("siex_senha") or ""
    serv = um(con, "SELECT * FROM serventia WHERE id = 1")
    senha = siex.cifrar_senha(senha_nova) if senha_nova else ("" if f.get("siex_apagar_senha") == "1" else serv["siex_senha"])
    con.execute(f"UPDATE serventia SET {', '.join(c + ' = ?' for c in CAMPOS_SERV)}, atribuicoes = ?, iss_percentual = ?, iss_configurado = 1,"
                " exigir_dupla_conferencia = ?, mfa_obrigatorio = ?, siex_login = ?, siex_senha = ?, siex_ambiente = ?,"
                " siex_transmissao_automatica = ? WHERE id = 1",
                list(vals.values()) + [",".join(atr), iss, int(f.get("dupla") == "1"), int(f.get("mfa") == "1"), login, senha, ambiente,
                                       int(f.get("siex_auto") == "1")])
    auditoria.registrar(con, "admin.serventia", u, "serventia", 1, vals | {"atribuicoes": atr, "iss": iss, "siex_ambiente": ambiente,
                                                                           "siex_login": login, "siex_senha_alterada": bool(senha_nova)}, ip_de(request))
    return voltar("/admin/serventia", ok="Dados da serventia salvos.")


@router.post("/admin/serventia/testar-siex")
async def testar_siex(request: Request):
    """Testa login e senha com uma consulta inofensiva (consultarSelos de um selo do estoque ou fictício)."""
    con = con_de(request)
    u = exigir(request, "admin.config")
    await form_de(request)
    serv = um(con, "SELECT * FROM serventia WHERE id = 1")
    ok, msg = siex.pronto(serv)
    if not ok:
        return voltar("/admin/serventia", erro=msg)
    s = um(con, "SELECT codigo FROM selos ORDER BY id DESC LIMIT 1")
    try:
        siex.consultar(con, serv, [s["codigo"] if s else f"RN{datetime.now().year}0{selos.cns_digitos(serv['cns'])}0000001AAA"])
    except siex.ErroSiex as e:
        auditoria.registrar(con, "admin.siex_teste", u, "serventia", 1, {"ok": False, "erro": str(e)[:200]}, ip_de(request))
        return voltar("/admin/serventia", erro=f"Falha ao falar com o SIEX ({msg}): {e}")
    auditoria.registrar(con, "admin.siex_teste", u, "serventia", 1, {"ok": True}, ip_de(request))
    return voltar("/admin/serventia", ok=f"Comunicação com o SIEX ({msg}) funcionando.")


@router.get("/admin/usuarios")
def usuarios(request: Request):
    con = con_de(request)
    exigir(request, "admin.usuarios")
    lista = todos(con, "SELECT * FROM usuarios ORDER BY ativo DESC, nome")
    return pagina(request, "admin/usuarios.html", lista=lista, PERMISSOES=seguranca.PERMISSOES)


@router.post("/admin/usuarios")
async def criar_usuario(request: Request):
    con = con_de(request)
    u = exigir(request, "admin.usuarios")
    f = await form_de(request)
    login = (f.get("login") or "").strip().lower()
    if not login.replace(".", "").replace("_", "").isalnum() or len(login) < 3:
        return voltar("/admin/usuarios", erro="Login deve ter ao menos 3 letras/números (pode usar ponto)")
    if f.get("perfil") not in seguranca.PERFIS:
        return voltar("/admin/usuarios", erro="Perfil inválido")
    if um(con, "SELECT 1 FROM usuarios WHERE login = ?", login):
        return voltar("/admin/usuarios", erro="Login já existe (contas são individuais – Prov. CNJ 213/2026, art. 5º)")
    senha = senha_aleatoria()
    atr = ",".join(a for a in catalogo.ATRIBUICOES if f.get(f"atr_{a}") == "1")
    con.execute("INSERT INTO usuarios(login, nome, email, perfil, atribuicoes, senha_hash, trocar_senha, criado_em) VALUES (?,?,?,?,?,?,1,?)",
                (login, (f.get("nome") or login).strip()[:120], (f.get("email") or "")[:120], f["perfil"], atr, seguranca.hash_senha(senha), agora()))
    auditoria.registrar(con, "admin.usuario_criar", u, "usuario", login, {"perfil": f["perfil"], "atribuicoes": atr}, ip_de(request))
    return voltar("/admin/usuarios", ok=f"Usuário {login} criado. Senha provisória (entregue pessoalmente): {senha}")


@router.post("/admin/usuarios/{uid}")
async def alterar_usuario(request: Request, uid: int):
    con = con_de(request)
    u = exigir(request, "admin.usuarios")
    f = await form_de(request)
    alvo = um(con, "SELECT * FROM usuarios WHERE id = ?", uid)
    if not alvo:
        return voltar("/admin/usuarios", erro="Usuário não encontrado")
    acao = f.get("acao")
    if acao == "redefinir":
        senha = senha_aleatoria()
        con.execute("UPDATE usuarios SET senha_hash = ?, trocar_senha = 1, tentativas = 0, bloqueado_ate = NULL WHERE id = ?", (seguranca.hash_senha(senha), uid))
        con.execute("DELETE FROM sessoes WHERE usuario_id = ?", (uid,))
        msg = f"Senha de {alvo['login']} redefinida. Provisória: {senha}"
    elif acao == "mfa_reset":
        con.execute("UPDATE usuarios SET mfa_ativo = 0, mfa_segredo = NULL WHERE id = ?", (uid,))
        msg = f"MFA de {alvo['login']} reiniciado; será configurado no próximo acesso."
    elif acao == "ativar":
        if uid == u["id"]:
            return voltar("/admin/usuarios", erro="Você não pode desativar a própria conta")
        con.execute("UPDATE usuarios SET ativo = 1 - ativo WHERE id = ?", (uid,))
        con.execute("DELETE FROM sessoes WHERE usuario_id = ?", (uid,))
        msg = "Situação do usuário alterada."
    elif acao == "perfil":
        if f.get("perfil") not in seguranca.PERFIS:
            return voltar("/admin/usuarios", erro="Perfil inválido")
        atr = ",".join(a for a in catalogo.ATRIBUICOES if f.get(f"atr_{a}") == "1")
        base = seguranca.PERFIS[f["perfil"]][1]
        # caixas marcadas = permissões efetivas; a diferença para o perfil vira "adicional" ou "retirada" do usuário
        marcadas = {k for k in seguranca.PERMISSOES if f.get(f"perm_{k}") == "1"} if f.get("perm_enviado") == "1" else set(base)
        mais = ",".join(sorted(marcadas - base))
        menos = ",".join(sorted(base - marcadas))
        con.execute("UPDATE usuarios SET perfil = ?, atribuicoes = ?, permissoes_mais = ?, permissoes_menos = ? WHERE id = ?", (f["perfil"], atr, mais, menos, uid))
        msg = "Perfil e permissões atualizados."
    else:
        return voltar("/admin/usuarios", erro="Ação inválida")
    auditoria.registrar(con, f"admin.usuario_{acao}", u, "usuario", uid, {"perfil": f.get("perfil")}, ip_de(request))
    return voltar("/admin/usuarios", ok=msg)


@router.get("/admin/emolumentos")
def emolumentos(request: Request):
    con = con_de(request)
    exigir(request, "admin.tabela")
    q = (request.query_params.get("q") or "").strip()
    atr = request.query_params.get("atribuicao", "")
    versao = request.query_params.get("versao", "")
    versoes = todos(con, "SELECT versao, MIN(vigencia_inicio) inicio, MAX(vigencia_fim) fim, COUNT(*) n, MAX(fonte) fonte, MAX(homologada) homologada"
                         " FROM tabela_emolumentos GROUP BY versao ORDER BY inicio DESC")
    versao = versao or (versoes[0]["versao"] if versoes else "")
    sql, args = "SELECT * FROM tabela_emolumentos WHERE versao = ?", [versao]
    ativas = competencias.ativas(servicos.serventia(con))
    if atr and atr in ativas:
        sql += " AND atribuicao = ?"
        args.append(atr)
    else:
        atr = ""
        sql += f" AND atribuicao IN ({','.join('?' * len(ativas))})"
        args += ativas
    if q:
        sql += " AND (servico LIKE ? OR descricao LIKE ?)"
        args += [f"{q}%", f"%{q}%"]
    por_pagina = 40
    total = um(con, sql.replace("SELECT *", "SELECT COUNT(*) n"), *args)["n"]
    pagina_n = max(1, min(int(request.query_params.get("p", "1") or 1) if (request.query_params.get("p", "1") or "1").isdigit() else 1, max(1, -(-total // por_pagina))))
    linhas = todos(con, sql + " ORDER BY servico, base_min, variante LIMIT ? OFFSET ?", *args, por_pagina, (pagina_n - 1) * por_pagina)
    return pagina(request, "admin/emolumentos.html", linhas=linhas, versoes=versoes, versao=versao, q=q, atr=atr, total=total,
                  pag=pagina_n, paginas=max(1, -(-total // por_pagina)))


@router.post("/admin/emolumentos/{tid}")
async def emolumento_salvar(request: Request, tid: int):
    con = con_de(request)
    u = exigir(request, "admin.tabela")
    f = await form_de(request)
    antes = um(con, "SELECT * FROM tabela_emolumentos WHERE id = ?", tid)
    try:
        vals = {k: v.para_centavos(f.get(k, "0")) for k in ("emolumento", "fdj", "frmp", "fcrcpn", "funaf")}
    except ValueError as e:
        return voltar("/admin/emolumentos", erro=str(e))
    fonte = (f.get("fonte") or "").strip()
    homolog = int(f.get("homologada") == "1")
    if homolog and len(fonte) < 10:
        return voltar("/admin/emolumentos", erro="Para homologar, informe a fonte oficial (lei/tabela, data e página)")
    con.execute("UPDATE tabela_emolumentos SET emolumento = ?, fdj = ?, frmp = ?, fcrcpn = ?, funaf = ?, fonte = ?, homologada = ? WHERE id = ?",
                (vals["emolumento"], vals["fdj"], vals["frmp"], vals["fcrcpn"], vals["funaf"], fonte[:300], homolog, tid))
    auditoria.registrar(con, "admin.emolumento", u, "tabela_emolumentos", tid,
                        {"antes": {k: antes[k] for k in vals}, "depois": vals, "homologada": homolog}, ip_de(request))
    return voltar(f"/admin/emolumentos?versao={antes['versao']}&q={antes['servico']}",
                  ok=f"Item {antes['servico']} corrigido. Atos já conferidos mantêm a memória de cálculo da época.")


@router.get("/admin/backup")
def backup_painel(request: Request):
    con = con_de(request)
    exigir(request, "admin.backup")
    return pagina(request, "admin/backup.html", lista=todos(con, "SELECT * FROM backups ORDER BY id DESC LIMIT 50"),
                  pasta=str(config.pasta_backup))


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for bloco in iter(lambda: fh.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def gerar_backup(con, usuario_id=None) -> tuple[Path, str]:
    config.pasta_backup.mkdir(parents=True, exist_ok=True)
    destino = config.pasta_backup / f"cartorio-{datetime.now():%Y%m%d-%H%M%S}.db"
    alvo = sqlite3.connect(destino)
    con.backup(alvo)
    alvo.close()
    sha = _sha(destino)
    con.execute("INSERT INTO backups(quando, arquivo, sha256, tamanho, usuario_id) VALUES (?,?,?,?,?)",
                (agora(), str(destino), sha, destino.stat().st_size, usuario_id))
    return destino, sha


@router.post("/admin/backup")
async def backup(request: Request):
    con = con_de(request)
    u = exigir(request, "admin.backup")
    await form_de(request)
    destino, sha = gerar_backup(con, u["id"])
    auditoria.registrar(con, "admin.backup", u, "backup", destino.name, {"sha256": sha}, ip_de(request))
    return voltar("/admin/backup", ok=f"Backup gerado: {destino.name}")


@router.post("/admin/backup/{bid}/testar")
async def testar(request: Request, bid: int):
    """Teste de restauração (Prov. CNJ 213/2026, art. 12): integridade do arquivo, hash e cadeia de auditoria."""
    con = con_de(request)
    u = exigir(request, "admin.backup")
    await form_de(request)
    b = um(con, "SELECT * FROM backups WHERE id = ?", bid)
    p = Path(b["arquivo"]) if b else None
    if not p or not p.exists():
        return voltar("/admin/backup", erro="Arquivo de backup não encontrado")
    if _sha(p) != b["sha256"]:
        return voltar("/admin/backup", erro="O hash do arquivo não confere: backup alterado ou corrompido")
    teste = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    teste.row_factory = sqlite3.Row
    ok_int = teste.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    cadeia = auditoria.verificar_cadeia(teste)
    teste.close()
    if not ok_int or not cadeia[0]:
        return voltar("/admin/backup", erro="Falha no teste: integridade do banco ou cadeia de auditoria inválida")
    con.execute("UPDATE backups SET restauracao_testada = 1 WHERE id = ?", (bid,))
    auditoria.registrar(con, "admin.backup_teste", u, "backup", bid, {"eventos_auditoria": cadeia[1]}, ip_de(request))
    return voltar("/admin/backup", ok=f"Teste aprovado: banco íntegro e {cadeia[1]} eventos de auditoria verificados.")


@router.get("/admin/backup/{bid}/baixar")
def baixar(request: Request, bid: int):
    con = con_de(request)
    u = exigir(request, "admin.backup")
    b = um(con, "SELECT * FROM backups WHERE id = ?", bid)
    if not b or not Path(b["arquivo"]).exists():
        return voltar("/admin/backup", erro="Backup não encontrado")
    auditoria.registrar(con, "admin.backup_baixar", u, "backup", bid, None, ip_de(request))
    return FileResponse(b["arquivo"], filename=Path(b["arquivo"]).name, media_type="application/octet-stream")


@router.get("/admin/feriados")
def feriados(request: Request):
    con = con_de(request)
    exigir(request, "admin.config")
    return pagina(request, "admin/feriados.html", itens=todos(con, "SELECT * FROM feriados ORDER BY data"))


@router.post("/admin/feriados")
async def feriados_salvar(request: Request):
    con = con_de(request)
    u = exigir(request, "admin.config")
    f = await form_de(request)
    d = v.ler_data(f.get("data", ""))
    desc = (f.get("descricao") or "").strip()[:120]
    if not d or len(desc) < 3:
        return voltar("/admin/feriados", erro="Informe a data e a descrição.")
    if f.get("acao") == "remover":
        con.execute("DELETE FROM feriados WHERE data = ?", (d.isoformat(),))
        auditoria.registrar(con, "admin.feriado_remover", u, "feriados", d.isoformat(), {}, ip_de(request))
        return voltar("/admin/feriados", ok="Dia removido do calendário.")
    con.execute("INSERT INTO feriados(data, descricao, tipo, criado_em) VALUES (?,?,?,?) ON CONFLICT(data) DO UPDATE SET descricao = excluded.descricao",
                (d.isoformat(), desc, "facultativo" if f.get("tipo") == "facultativo" else "municipal", agora()))
    auditoria.registrar(con, "admin.feriado", u, "feriados", d.isoformat(), {"descricao": desc}, ip_de(request))
    return voltar("/admin/feriados", ok="Dia sem expediente salvo. Os prazos do RI passam a considerá-lo.")


@router.get("/admin/numeracao")
def numeracao_painel(request: Request):
    from .. import numeracao
    con = con_de(request)
    exigir(request, "admin.config")
    series = todos(con, "SELECT chave, valor FROM numeracao WHERE chave NOT LIKE '%:folhas' ORDER BY chave")
    return pagina(request, "admin/numeracao.html", series=[{"chave": s["chave"], "contador": s["valor"], "maior_usado": numeracao.piso(con, s["chave"])} for s in series],
                  achados=numeracao.auditar(con))


@router.get("/admin/parametros")
def parametros(request: Request):
    from .. import qualificacao as ql
    con = con_de(request)
    exigir(request, "admin.config")
    return pagina(request, "admin/parametros.html", PARAMS=ql.PARAMETROS, atual={k: ql.parametro(con, k) for k in ql.PARAMETROS})


@router.post("/admin/parametros")
async def parametros_salvar(request: Request):
    from .. import qualificacao as ql
    con = con_de(request)
    u = exigir(request, "admin.config")
    f = await form_de(request)
    novos = {}
    for k, (_, opcoes, _) in ql.PARAMETROS.items():
        val = f.get(k) or ql.parametro(con, k)
        if val not in opcoes:
            return voltar("/admin/parametros", erro="Opção inválida.")
        novos[k] = val
    con.execute("UPDATE serventia SET " + ", ".join(f"{k} = ?" for k in novos) + " WHERE id = 1", tuple(novos.values()))
    auditoria.registrar(con, "admin.parametros_normativos", u, "serventia", 1, novos, ip_de(request))
    con.commit()
    return voltar("/admin/parametros", ok="Parâmetros normativos salvos.")
