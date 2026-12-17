"""Ondas 0 e 1: livros e volumes, repositório de documentos com hash, representação, participações e minutas."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date

from . import auditoria, catalogo, preenchimento, procedimentos as pr
from . import validacao as v
from .balcao import TIPOS_DIGITALIZACAO
from .config import config
from .db import agora, todos, transacao, um

LIVROS = {
    "RI-LIVRO1": "Livro 1 – Protocolo (RI)", "RI-LIVRO2": "Livro 2 – Registro Geral (matrículas)", "RI-LIVRO3": "Livro 3 – Registro Auxiliar (RI)",
}
TIPOS_REPRESENTACAO = ["Procurador", "Pai/mãe (poder familiar)", "Tutor", "Curador", "Administrador/sócio-gerente", "Representante legal de PJ", "Outro"]
FACES = {"unica": "Folha única", "frente": "Frente", "verso": "Verso"}
CONFERENCIA = {"nao_conferido": "Não conferido", "conferido": "Conferido com o original", "divergente": "Divergente"}


class ErroAcervo(ValueError):
    pass


# ------------------------------------------------------------------ livros e volumes

def livros(con) -> list[dict]:
    out = []
    for n in todos(con, "SELECT chave, valor FROM numeracao WHERE chave NOT LIKE 'nfse:%' ORDER BY chave"):
        vols = todos(con, "SELECT * FROM livro_volumes WHERE chave = ? ORDER BY volume, tipo", n["chave"])
        out.append({"chave": n["chave"], "nome": LIVROS.get(n["chave"], n["chave"]), "ultimo": n["valor"], "termos": vols})
    return out


def lavrar_termo_volume(con, usuario, chave: str, volume: int, tipo: str, folhas: int, ip: str = "") -> None:
    if tipo not in ("abertura", "encerramento") or volume < 1:
        raise ErroAcervo("Dados do termo inválidos.")
    if tipo == "encerramento" and not um(con, "SELECT 1 FROM livro_volumes WHERE chave = ? AND volume = ? AND tipo = 'abertura'", chave, volume):
        raise ErroAcervo("O volume não tem termo de abertura.")
    if um(con, "SELECT 1 FROM livro_volumes WHERE chave = ? AND volume = ? AND tipo = ?", chave, volume, tipo):
        raise ErroAcervo("Este termo já foi lavrado (não se altera).")
    con.execute("INSERT INTO livro_volumes(chave, volume, tipo, folhas, lavrado_em, usuario_id) VALUES (?,?,?,?,?,?)", (chave, volume, tipo, folhas, agora(), usuario["id"]))
    auditoria.registrar(con, "livro.volume_termo", usuario, "livro_volumes", f"{chave}/{volume}", {"tipo": tipo, "folhas": folhas}, ip)


# ------------------------------------------------------------------ repositório de documentos

def guardar_documento(con, usuario, proc_id: int | None, pessoa_id: int | None, conteudo: bytes, nome: str, tipo: str, face: str = "unica", ip: str = "") -> int:
    if not conteudo:
        raise ErroAcervo("Arquivo vazio.")
    if len(conteudo) > 15 * 1024 * 1024:
        raise ErroAcervo("Arquivo maior que 15 MB.")
    if tipo not in TIPOS_DIGITALIZACAO:
        raise ErroAcervo("Envie PDF, JPG, PNG ou TIFF.")
    if not v.conteudo_confere(tipo, conteudo):
        raise ErroAcervo("O conteúdo do arquivo não corresponde ao formato informado (PDF, JPG, PNG ou TIFF).")
    if face not in FACES:
        face = "unica"
    sha = hashlib.sha256(conteudo).hexdigest()
    pasta = config.banco.parent / "documentos"
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / f"{sha}.{TIPOS_DIGITALIZACAO[tipo]}"
    destino.write_bytes(conteudo)
    nome = re.sub(r"[^\w.\- ]", "_", nome or "documento")[:120]
    cur = con.execute("INSERT INTO documentos(procedimento_id, pessoa_id, nome, sha256, tamanho, tipo, caminho, face, enviado_por, enviado_em) VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (proc_id, pessoa_id, nome, sha, len(conteudo), tipo, str(destino), face, usuario["id"], agora()))
    if proc_id:
        pr.evento(con, proc_id, usuario, "documento", f"{nome} ({FACES[face]}) sha256 {sha[:12]}")
    auditoria.registrar(con, "documento.guardar", usuario, "documento", cur.lastrowid, {"sha256": sha, "procedimento": proc_id}, ip)
    return cur.lastrowid


def conferir_documento(con, usuario, doc_id: int, grau: str) -> None:
    if grau not in ("conferido", "divergente"):
        raise ErroAcervo("Grau de conferência inválido.")
    d = um(con, "SELECT * FROM documentos WHERE id = ?", doc_id)
    if not d:
        raise ErroAcervo("Documento não encontrado.")
    con.execute("UPDATE documentos SET conferencia = ?, conferido_por = ? WHERE id = ?", (grau, usuario["id"], doc_id))
    if d["procedimento_id"]:
        pr.evento(con, d["procedimento_id"], usuario, "documento_conferido", f"{d['nome']}: {CONFERENCIA[grau]}")


def verificar_integridade(con, doc_id: int) -> bool:
    d = um(con, "SELECT * FROM documentos WHERE id = ?", doc_id)
    try:
        from pathlib import Path
        return hashlib.sha256(Path(d["caminho"]).read_bytes()).hexdigest() == d["sha256"]
    except OSError:
        return False


# ------------------------------------------------------------------ representação e participações

def criar_representacao(con, usuario, representado_id: int, representante_id: int, tipo: str, poderes: str, documento: str, validade: str, ip: str = "") -> int:
    if representado_id == representante_id:
        raise ErroAcervo("Representante e representado devem ser pessoas diferentes.")
    if tipo not in TIPOS_REPRESENTACAO:
        raise ErroAcervo("Tipo de representação inválido.")
    if not um(con, "SELECT 1 FROM pessoas WHERE id = ?", representante_id) or not um(con, "SELECT 1 FROM pessoas WHERE id = ?", representado_id):
        raise ErroAcervo("Pessoa não encontrada.")
    if len(poderes.strip()) < 5:
        raise ErroAcervo("Descreva os poderes ou a base da representação.")
    val = None
    if validade.strip():
        val = v.ler_data(validade)
        if not val or val < date.today():
            raise ErroAcervo("Validade inválida ou no passado.")
    cur = con.execute("INSERT INTO representacoes(representado_id, representante_id, tipo, poderes, documento, validade, criado_em) VALUES (?,?,?,?,?,?,?)",
                      (representado_id, representante_id, tipo, poderes.strip(), documento.strip()[:200], val.isoformat() if val else None, agora()))
    auditoria.registrar(con, "pessoa.representacao", usuario, "pessoa", representado_id, {"representante": representante_id, "tipo": tipo}, ip)
    return cur.lastrowid


def revogar_representacao(con, usuario, rep_id: int, ip: str = "") -> None:
    con.execute("UPDATE representacoes SET revogada_em = ? WHERE id = ? AND revogada_em IS NULL", (agora(), rep_id))
    auditoria.registrar(con, "pessoa.representacao_revogada", usuario, "representacao", rep_id, {}, ip)


def representacao_vigente(con, representado_id: int, representante_id: int):
    hoje = date.today().isoformat()
    return um(con, "SELECT * FROM representacoes WHERE representado_id = ? AND representante_id = ? AND revogada_em IS NULL AND (validade IS NULL OR validade >= ?)"
                   " ORDER BY id DESC", representado_id, representante_id, hoje)


def adicionar_participante(con, usuario, proc_id: int, pessoa_id: int, papel: str, representante_id: int | None = None, ip: str = "") -> int:
    p = um(con, "SELECT * FROM pessoas WHERE id = ?", pessoa_id)
    if not p or not um(con, "SELECT 1 FROM procedimentos WHERE id = ?", proc_id):
        raise ErroAcervo("Pessoa ou procedimento não encontrado.")
    if len(papel.strip()) < 3:
        raise ErroAcervo("Informe o papel da pessoa no procedimento.")
    rep = None
    if representante_id:
        rep = representacao_vigente(con, pessoa_id, representante_id)
        if not rep:
            raise ErroAcervo("Não há representação vigente (revogada, vencida ou inexistente) entre as pessoas informadas.")
    snap = {k: p[k] for k in ("nome", "tipo", "documento", "rg", "nascimento", "estado_civil", "profissao", "nacionalidade", "endereco")}
    if rep:
        r = um(con, "SELECT nome, documento FROM pessoas WHERE id = ?", representante_id)
        snap["representacao"] = {"tipo": rep["tipo"], "poderes": rep["poderes"], "documento": rep["documento"], "representante": r["nome"], "representante_doc": r["documento"]}
    cur = con.execute("INSERT INTO participacoes(procedimento_id, pessoa_id, papel, representante_id, snapshot, criado_em, criado_por) VALUES (?,?,?,?,?,?,?)",
                      (proc_id, pessoa_id, papel.strip()[:60], representante_id, json.dumps(snap, ensure_ascii=False), agora(), usuario["id"]))
    pr.evento(con, proc_id, usuario, "participante", f"{p['nome']} como {papel.strip()[:40]} (qualificação congelada)")
    auditoria.registrar(con, "procedimento.participante", usuario, "procedimento", proc_id, {"pessoa": pessoa_id, "papel": papel}, ip)
    return cur.lastrowid


# ------------------------------------------------------------------ minutas

MODELOS_PADRAO = [
    ("Escritura de compra e venda (modelo)", "notas", "NOT-ESC-CV",
     "ESCRITURA PÚBLICA DE COMPRA E VENDA. Aos {data_extenso}, perante mim, tabelião, compareceram {partes}. Os outorgantes vendem o imóvel {objeto} "
     "pelo preço de {valor}, que declaram recebido. As partes foram qualificadas e identificadas conforme documentos apresentados."),
    ("Procuração pública (modelo)", "notas", "NOT-PROC",
     "PROCURAÇÃO PÚBLICA. Aos {data_extenso}, compareceu {partes}, que nomeia e constitui seu procurador, conferindo-lhe os poderes descritos: {objeto}."),
    ("Registro na matrícula (modelo)", "ri", "RI-REG-CV",
     "R-{sequencia} – Matrícula {matricula}. Prenotação nº {prenotacao}. Por {titulo}, {partes}. Valor: {valor}. Data: {data_extenso}."),
    ("Averbação na matrícula (modelo)", "ri", "RI-AV",
     "AV-{sequencia} – Matrícula {matricula}. Prenotação nº {prenotacao}. Procede-se à presente averbação para constar: {objeto}. Data: {data_extenso}."),
]


def semear_modelos(con) -> None:
    for nome, atr, tipo, texto in MODELOS_PADRAO:
        con.execute("INSERT OR IGNORE INTO modelos_minuta(nome, atribuicao, tipo_ato, texto) VALUES (?,?,?,?)", (nome, atr, tipo, texto))


def matriculas_citadas(dados: dict) -> list[int]:
    out = []
    for k in ("matricula", "matriculas"):
        out += [int(x) for x in re.findall(r"\d+", str(dados.get(k) or ""))]
    return sorted(set(out))


def _marca_matriculas(con, dados: dict) -> int:
    ms = matriculas_citadas(dados)
    if not ms:
        return 0
    ph = ",".join("?" * len(ms))
    r = um(con, f"SELECT COALESCE(MAX(l.id),0) m FROM matricula_lancamentos l JOIN matriculas m ON m.id = l.matricula_id WHERE m.numero IN ({ph})", *ms)
    return r["m"]


class _Seguro(dict):
    def __missing__(self, k):
        return "{" + k + "}"


MESES_EXT = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]


def texto_do_modelo(con, proc, modelo_id: int | None) -> str:
    ato = um(con, "SELECT * FROM atos WHERE id = ?", proc["ato_id"])
    dados = json.loads(ato["dados"] or "{}")
    ctx: dict = {k: (v_ or "") for k, v_ in dados.items()}
    hoje = date.today()
    ctx["data_extenso"] = f"{hoje.day} de {MESES_EXT[hoje.month - 1]} de {hoje.year}"
    parts = todos(con, "SELECT snapshot FROM participacoes WHERE procedimento_id = ? ORDER BY id", proc["id"])
    ctx["partes"] = "; ".join(f"{json.loads(p['snapshot'])['nome']}, {json.loads(p['snapshot'])['estado_civil'] or 'estado civil não informado'}, CPF/CNPJ {json.loads(p['snapshot'])['documento']}" for p in parts)
    if not ctx["partes"]:  # sem participantes lançados, usa as partes já qualificadas no passo a passo do ato
        tipo = catalogo.tipo(ato["tipo"])
        vistas = []
        for pref, doc, nome in preenchimento.partes(tipo):
            if dados.get(nome or "") and dados.get(doc):
                ec = dados.get(f"{pref}_estado_civil") or "estado civil não informado"
                vistas.append(f"{dados[nome]}, {ec}, CPF/CNPJ {dados[doc]}")
        ctx["partes"] = "; ".join(vistas) or "{partes}"
    prot = um(con, "SELECT numero FROM protocolos WHERE id = ?", ato["protocolo_id"])
    ctx.setdefault("protocolo", prot["numero"] if prot else "")
    if not ctx.get("prenotacao"):
        pren = um(con, "SELECT numero_ato FROM atos WHERE protocolo_id = ? AND tipo = 'RI-PREN' AND numero_ato IS NOT NULL ORDER BY id DESC", ato["protocolo_id"])
        ctx["prenotacao"] = str(pren["numero_ato"]) if pren else (prot["numero"] if prot else "")
    if not ctx.get("objeto"):
        ctx["objeto"] = dados.get("descricao_imovel") or dados.get("texto_averbacao") or dados.get("descricao") or "{objeto}"
    serv = um(con, "SELECT nome, municipio FROM serventia WHERE id = 1")
    ctx.setdefault("serventia", serv["nome"] if serv else "")
    ctx.setdefault("municipio", serv["municipio"] if serv else "")
    for k in ("valor_negocio", "valor"):
        if dados.get(k):
            ctx["valor"] = f"R$ {dados[k]}"
    if modelo_id:
        m = um(con, "SELECT * FROM modelos_minuta WHERE id = ?", modelo_id)
        if m:
            return m["texto"].format_map(_Seguro(ctx))
    return ""


def salvar_minuta(con, usuario, proc_id: int, texto: str, ip: str = "") -> int:
    proc = um(con, "SELECT * FROM procedimentos WHERE id = ?", proc_id)
    if not proc:
        raise ErroAcervo("Procedimento não encontrado.")
    if len(texto.strip()) < 20:
        raise ErroAcervo("A minuta está vazia ou curta demais.")
    ato = um(con, "SELECT * FROM atos WHERE id = ?", proc["ato_id"])
    if ato["situacao"] in ("selado", "cancelado"):
        raise ErroAcervo("Ato já formalizado ou cancelado: a minuta não pode mais mudar.")
    n = um(con, "SELECT COALESCE(MAX(versao),0)+1 n FROM minutas WHERE procedimento_id = ?", proc_id)["n"]
    marca = _marca_matriculas(con, json.loads(ato["dados"] or "{}"))
    cur = con.execute("INSERT INTO minutas(procedimento_id, versao, texto, autor_id, criada_em, base_marca) VALUES (?,?,?,?,?,?)",
                      (proc_id, n, texto.strip(), usuario["id"], agora(), marca))
    pr.evento(con, proc_id, usuario, "minuta", f"Versão {n} salva")
    auditoria.registrar(con, "minuta.salvar", usuario, "procedimento", proc_id, {"versao": n}, ip)
    return cur.lastrowid


def aprovar_minuta(con, usuario, proc_id: int, versao: int, ip: str = "") -> None:
    m = um(con, "SELECT * FROM minutas WHERE procedimento_id = ? AND versao = ?", proc_id, versao)
    ultima = um(con, "SELECT MAX(versao) v FROM minutas WHERE procedimento_id = ?", proc_id)["v"]
    if not m or m["versao"] != ultima:
        raise ErroAcervo("Só a última versão da minuta pode ser aprovada.")
    serv = um(con, "SELECT exigir_dupla_conferencia FROM serventia WHERE id = 1")
    if serv["exigir_dupla_conferencia"] and m["autor_id"] == usuario["id"]:
        raise ErroAcervo("A aprovação deve ser feita por pessoa diferente de quem redigiu a minuta (dupla conferência).")
    ato = um(con, "SELECT dados FROM atos a JOIN procedimentos p ON p.ato_id = a.id WHERE p.id = ?", proc_id)
    con.execute("UPDATE minutas SET aprovada_por = ?, aprovada_em = ?, base_marca = ? WHERE id = ?",
                (usuario["id"], agora(), _marca_matriculas(con, json.loads(ato["dados"] or "{}")), m["id"]))
    pr.evento(con, proc_id, usuario, "minuta_aprovada", f"Versão {versao}")
    auditoria.registrar(con, "minuta.aprovar", usuario, "procedimento", proc_id, {"versao": versao}, ip)


def minuta_desatualizada(con, proc) -> bool:
    """Matrícula alterada depois da minuta aprovada força a revalidação (docs/04 §2)."""
    m = um(con, "SELECT * FROM minutas WHERE procedimento_id = ? ORDER BY versao DESC", proc["id"])
    if not m or not m["aprovada_em"]:
        return False
    ato = um(con, "SELECT dados FROM atos WHERE id = ?", proc["ato_id"])
    return _marca_matriculas(con, json.loads(ato["dados"] or "{}")) > m["base_marca"]
