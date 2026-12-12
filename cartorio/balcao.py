"""Balcão de firmas e autenticações.

Fluxo do atendimento:
1. Abertura pelo nome ou CPF do cliente. Cliente novo precisa dos dados mínimos da nota fiscal (tomador).
2. Escolha dos serviços e quantidades, com prévia de valores que o cliente confirma.
3. Realização: consulta (ou abertura) do cartão de autógrafo e reconhecimento da firma, até 2 por selo.
   Autenticidade e ATPV-e exigem termo de comparecimento de cada parte e a digitalização do documento.
4. Autenticações: escolhe-se a quantidade e o sistema emite todas, sem o nome do requerente.
5. Cada serviço recebe o selo na hora em que é concluído, com a etiqueta pronta para imprimir.
6. O atendimento fica aberto até o usuário encerrar. No encerramento a cobrança dos serviços vai ao caixa
   (ou é recebida no próprio balcão); o que ficar sem pagar aparece no caixa como pendente.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date

from . import auditoria, caixa, catalogo, emolumentos, servicos
from . import validacao as v
from .catalogo import balcao as cb
from .catalogo.base import S
from .config import config
from .db import agora, proximo_numero, todos, transacao, um
from .servicos import ErroFluxo

SITUACOES = {"aberto": "Em atendimento", "encerrado": "Aguardando pagamento", "pago": "Pago – emitir selos pendentes",
             "concluido": "Concluído", "cancelado": "Cancelado"}

UFS = ["AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO",
       "RR", "SC", "SP", "SE", "TO"]

# Dados mínimos do tomador para emitir a NFS-e (nome, CPF/CNPJ e endereço completo).
CAMPOS_NF = {"nome": "Nome completo / razão social", "documento": "CPF ou CNPJ", "cep": "CEP", "logradouro": "Logradouro",
             "numero_end": "Número", "bairro": "Bairro", "municipio": "Município", "uf": "UF"}
CAMPOS_PESSOA = ["tipo", "nome", "documento", "email", "telefone", "cep", "logradouro", "numero_end", "complemento", "bairro", "municipio", "uf",
                 "rg", "rg_orgao", "rg_emissao", "nascimento", "estado_civil", "profissao", "nacionalidade", "filiacao_pai", "filiacao_mae"]

# Elementos do cartão de assinaturas (CN TJRN, art. 566).
CAMPOS_CARTAO = {"nome": "Nome do signatário", "documento": "CPF", "logradouro": "Endereço", "profissao": "Profissão",
                 "nacionalidade": "Nacionalidade", "estado_civil": "Estado civil", "filiacao_mae": "Nome da mãe", "filiacao_pai": "Nome do pai", "nascimento": "Data de nascimento",
                 "rg": "Nº do documento de identidade", "rg_emissao": "Data de emissão do documento", "rg_orgao": "Órgão expedidor"}
REQUISITOS_CARTAO = [
    ("doc_original", "Documento de identidade original conferido, com foto, dentro da validade", f"{cb.CN_RN}, arts. 566, II, e 568"),
    ("duas_assinaturas", "Assinatura aposta pelo menos 2 vezes no cartão, na presença do preposto", f"{cb.CN_RN}, art. 566, IV"),
    ("dados_conferidos", "Dados do cartão conferidos pelo tabelião, substituto ou escrevente, que assina o cartão", f"{cb.CN_RN}, art. 566, V"),
]

SERVICOS_PEDIDO = {
    "ficha": ("Abertura de firma (cartão de autógrafo)", "por pessoa sem cartão", lambda n: [S("2200568", quantidade=n)]),
    "semelhanca": ("Reconhecimento de firma por semelhança", "por firma", lambda n: [S("2200569", quantidade=n)]),
    "autenticidade": ("Reconhecimento de firma por autenticidade", "por firma (inclui o termo de comparecimento)",
                      lambda n: [S("2200569", quantidade=n), S("2200576", quantidade=n)]),
    "veiculo": ("Transferência de veículo – ATPV-e (por autenticidade)", "por firma (inclui o termo de comparecimento)",
                lambda n: [S("2200577", quantidade=n), S("2200576", quantidade=n)]),
    "autenticacao": ("Autenticação de cópia", "por cópia", lambda n: [S("2200570", quantidade=n)]),
}
RECONHECIMENTOS = ("semelhanca", "autenticidade", "veiculo")

TIPOS_DIGITALIZACAO = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png", "image/tiff": "tiff"}
MAX_DIGITALIZACAO = 15 * 1024 * 1024
TERMOS_POR_LIVRO = 300


# ------------------------------------------------------------------ pessoas (tomador da nota fiscal)

def buscar_pessoas(con, q: str):
    q = (q or "").strip()
    if len(q) < 3:
        return []
    cond, args = v.filtro_pessoas(q)
    return todos(con, f"SELECT * FROM pessoas WHERE {cond} AND anonimizada = 0 ORDER BY nome LIMIT 20", *args)


def faltando_nf(p) -> list[str]:
    """Dados obrigatórios do tomador da NFS-e que ainda não constam do cadastro."""
    if not p:
        return list(CAMPOS_NF.values())
    return [rot for campo, rot in CAMPOS_NF.items() if not str(p[campo] or "").strip()]


def _validar_pessoa(f: dict, exigir: dict[str, str]) -> list[str]:
    erros = []
    tipo = f.get("tipo") or "PF"
    if tipo not in ("PF", "PJ"):
        erros.append("Escolha pessoa física ou jurídica")
    for campo, rot in exigir.items():
        if not str(f.get(campo) or "").strip():
            erros.append(f"Informe: {rot}")
    if len((f.get("nome") or "").strip()) < 3 and "nome" in exigir:
        erros.append("Informe o nome completo")
    doc = f.get("documento") or ""
    if doc:
        if tipo == "PF" and not v.cpf_valido(doc):
            erros.append("CPF inválido")
        if tipo == "PJ" and not v.cnpj_valido(doc):
            erros.append("CNPJ inválido")
    nasc = (f.get("nascimento") or "").strip()
    if nasc:
        dn = v.ler_data(nasc)
        if dn is None:
            erros.append("Data de nascimento inválida")
        elif dn > date.today():
            erros.append("Data de nascimento não pode ser futura")
        elif dn.year < 1880:
            erros.append("Data de nascimento anterior a 1880: confira o ano")
    if f.get("cep") and len(v.so_digitos(f["cep"])) != 8:
        erros.append("CEP deve ter 8 dígitos")
    if f.get("uf") and f["uf"].upper() not in UFS:
        erros.append("UF inválida")
    if f.get("email") and "@" not in f["email"]:
        erros.append("E-mail inválido")
    return erros


def _endereco(f: dict) -> str:
    partes = [f.get("logradouro", ""), f.get("numero_end", ""), f.get("complemento", ""), f.get("bairro", "")]
    cidade = "/".join(x for x in (f.get("municipio", ""), (f.get("uf") or "").upper()) if x)
    cep = v.so_digitos(f.get("cep", ""))
    txt = ", ".join(x.strip() for x in partes if x and x.strip())
    if cidade:
        txt += f" – {cidade}"
    if cep:
        txt += f" – CEP {cep[:5]}-{cep[5:]}"
    return txt.strip(" –")


def salvar_pessoa(con, usuario, f: dict, pessoa_id: int | None = None, exigir: dict[str, str] | None = None, ip: str = "") -> int:
    """Cria ou completa o cadastro. Só grava os campos informados (não apaga o que já existe)."""
    atual = dict(um(con, "SELECT * FROM pessoas WHERE id = ?", pessoa_id)) if pessoa_id else {}
    dados = {k: (str(f.get(k) or "").strip() or str(atual.get(k) or "")) for k in CAMPOS_PESSOA}
    dados["tipo"] = dados["tipo"] or "PF"
    if dados["documento"]:
        dados["documento"] = v.formatar_documento(dados["documento"])
    if dados["cep"]:
        c = v.so_digitos(dados["cep"])
        dados["cep"] = f"{c[:5]}-{c[5:]}" if len(c) == 8 else dados["cep"]
    dados["uf"] = dados["uf"].upper()
    erros = _validar_pessoa(dados, exigir if exigir is not None else CAMPOS_NF)
    if exigir and "filiacao_pai" in exigir:
        erros = [e for e in erros if e not in ("Informe: Nome da mãe", "Informe: Nome do pai")] + v.validar_filiacao(dados["filiacao_pai"], dados["filiacao_mae"])
    elif dados["filiacao_pai"] and dados["filiacao_mae"]:
        erros += [e for e in v.validar_filiacao(dados["filiacao_pai"], dados["filiacao_mae"]) if e.startswith("Pai e mãe")]
    if not erros and dados["documento"]:
        outro = um(con, "SELECT id FROM pessoas WHERE documento = ? AND id != ?", dados["documento"], pessoa_id or 0)
        if outro:
            erros.append("Já existe cadastro com este CPF/CNPJ: selecione-o na busca")
    if erros:
        raise ErroFluxo("; ".join(erros))
    dados["endereco"] = _endereco(dados) or atual.get("endereco", "")
    cols = CAMPOS_PESSOA + ["endereco"]
    with transacao(con):
        if pessoa_id:
            con.execute(f"UPDATE pessoas SET {', '.join(c + ' = ?' for c in cols)} WHERE id = ?", [dados[c] for c in cols] + [pessoa_id])
            auditoria.registrar(con, "pessoa.atualizar", usuario, "pessoa", pessoa_id, {"origem": "balcão"}, ip)
            return pessoa_id
        cur = con.execute(f"INSERT INTO pessoas({', '.join(cols)}, criado_em, criado_por) VALUES ({', '.join('?' * len(cols))}, ?, ?)",
                          [dados[c] for c in cols] + [agora(), usuario["id"]])
        auditoria.registrar(con, "pessoa.criar", usuario, "pessoa", cur.lastrowid, {"origem": "balcão"}, ip)
        return cur.lastrowid


# ------------------------------------------------------------------ atendimento

def ler(con, aid: int):
    a = um(con, "SELECT at.*, p.numero AS protocolo_numero, pe.nome AS cliente, pe.documento AS cliente_doc FROM atendimentos at"
                " JOIN protocolos p ON p.id = at.protocolo_id JOIN pessoas pe ON pe.id = at.pessoa_id WHERE at.id = ?", aid)
    if not a:
        raise ErroFluxo("Atendimento não encontrado")
    return a


def _aberto(con, aid: int):
    a = ler(con, aid)
    if a["situacao"] != "aberto":
        raise ErroFluxo("Este atendimento já foi encerrado")
    return a


def abrir(con, usuario, pessoa_id: int, ip: str = "") -> int:
    p = um(con, "SELECT * FROM pessoas WHERE id = ?", pessoa_id)
    falta = faltando_nf(p)
    if falta:
        raise ErroFluxo("Complete os dados para a nota fiscal: " + ", ".join(falta))
    pid = servicos.abrir_protocolo(con, usuario, "notas", pessoa_id, "Balcão de firmas e autenticações", ip)
    with transacao(con):
        cur = con.execute("INSERT INTO atendimentos(protocolo_id, pessoa_id, aberto_em, aberto_por) VALUES (?,?,?,?)",
                          (pid, pessoa_id, agora(), usuario["id"]))
        auditoria.registrar(con, "balcao.abrir", usuario, "atendimento", cur.lastrowid, {"protocolo": pid}, ip)
        return cur.lastrowid


def _iss(con) -> float:
    serv = servicos.serventia(con)
    if not serv["iss_configurado"]:
        raise ErroFluxo("Informe a alíquota do ISS do município em Administração → Serventia antes de cobrar (o ISS incide sobre os emolumentos)")
    return serv["iss_percentual"]


def ler_pedido(f: dict) -> dict[str, int]:
    """Quantidades escolhidas pelo balcão. A abertura de firma (ficha) não se digita: vem das pessoas sem cartão (pedido_com_ficha)."""
    pedido = {}
    for k in SERVICOS_PEDIDO:
        if k == "ficha":
            continue
        try:
            n = int(str(f.get(f"qtd_{k}") or "0").strip() or 0)
        except ValueError as e:
            raise ErroFluxo("Quantidade inválida") from e
        if not 0 <= n <= 500:
            raise ErroFluxo("Quantidade entre 0 e 500")
        if n:
            pedido[k] = n
    return pedido


# ------------------------------------------------------------------ pessoas do atendimento (consulta de cadastro na prévia)

def ids_signatarios(a) -> list[int]:
    try:
        return [int(x) for x in json.loads(a["signatarios"] or "[]")]
    except (ValueError, TypeError):
        return []


def cartao_da_pessoa(con, pessoa_id: int):
    """Cartão ativo da pessoa; na falta, o que aguarda assinatura; senão None (a pessoa precisa abrir firma)."""
    for sit in ("ativo", "aguardando_assinatura"):
        c = um(con, "SELECT * FROM cartoes_autografo WHERE pessoa_id = ? AND situacao = ? ORDER BY id DESC", pessoa_id, sit)
        if c:
            return c
    return None


def _arquivo_do_cartao(con, cartao_id: int, finalidade: str):
    return um(con, "SELECT id, tipo FROM digitalizacoes WHERE cartao_id = ? AND finalidade = ? AND tipo LIKE 'image/%' AND tipo != 'image/tiff'"
                   " ORDER BY id DESC", cartao_id, finalidade)


def signatarios(con, a) -> list[dict]:
    """Pessoas informadas na prévia, com a situação do cartão de autógrafo, a foto e a assinatura digitalizada."""
    lista = []
    for pid in ids_signatarios(a):
        p = um(con, "SELECT * FROM pessoas WHERE id = ?", pid)
        if not p:
            continue
        c = cartao_da_pessoa(con, pid)
        estado = "sem_cartao" if not c else "ativo" if c["situacao"] == "ativo" else "aguardando"
        foto = _arquivo_do_cartao(con, c["id"], "foto_pessoa") if c else None
        assin = _arquivo_do_cartao(con, c["id"], "cartao_autografo") if c else None
        lista.append({"pessoa": p, "cartao": c, "estado": estado, "foto_id": foto["id"] if foto else None,
                      "assinatura_id": assin["id"] if assin else None})
    return lista


def incluir_signatario(con, usuario, aid: int, pessoa_id: int | None = None, nome: str = "", documento: str = "", ip: str = "") -> int:
    a = _aberto(con, aid)
    if a["previa_confirmada_em"]:
        raise ErroFluxo("A prévia já foi confirmada: as pessoas não podem mais ser alteradas")
    if not pessoa_id:
        if not v.cpf_valido(documento or ""):
            raise ErroFluxo("Informe um CPF válido da pessoa")
        existente = um(con, "SELECT id FROM pessoas WHERE documento = ?", v.formatar_documento(documento))
        pessoa_id = existente["id"] if existente else salvar_pessoa(con, usuario, {"tipo": "PF", "nome": nome, "documento": documento}, None,
                                                                    {"nome": "Nome completo", "documento": "CPF"}, ip)
    elif not um(con, "SELECT 1 FROM pessoas WHERE id = ? AND anonimizada = 0", pessoa_id):
        raise ErroFluxo("Pessoa não encontrada")
    ids = ids_signatarios(a)
    if pessoa_id in ids:
        raise ErroFluxo("Esta pessoa já está na lista")
    if len(ids) >= 50:
        raise ErroFluxo("No máximo 50 pessoas por atendimento")
    ids.append(pessoa_id)
    with transacao(con):
        con.execute("UPDATE atendimentos SET signatarios = ? WHERE id = ?", (json.dumps(ids), aid))
        auditoria.registrar(con, "balcao.signatario_incluido", usuario, "atendimento", aid, {"pessoa": pessoa_id}, ip)
    return pessoa_id


def retirar_signatario(con, usuario, aid: int, pessoa_id: int, ip: str = "") -> None:
    a = _aberto(con, aid)
    if a["previa_confirmada_em"]:
        raise ErroFluxo("A prévia já foi confirmada: as pessoas não podem mais ser alteradas")
    ids = [i for i in ids_signatarios(a) if i != pessoa_id]
    with transacao(con):
        con.execute("UPDATE atendimentos SET signatarios = ? WHERE id = ?", (json.dumps(ids), aid))
        auditoria.registrar(con, "balcao.signatario_retirado", usuario, "atendimento", aid, {"pessoa": pessoa_id}, ip)


def pedido_com_ficha(con, a, pedido: dict[str, int]) -> dict[str, int]:
    """Junta ao pedido a abertura de firma das pessoas que ainda não têm cartão de autógrafo (cobrada automaticamente)."""
    novo = {"ficha": sum(1 for s in signatarios(con, a) if s["estado"] == "sem_cartao")}
    novo.update({k: n for k, n in pedido.items() if k != "ficha"})
    return {k: n for k, n in novo.items() if n}


def restante(con, a) -> dict[str, int]:
    """O que a prévia ainda permite realizar: pedido menos o já realizado (e menos as firmas do selo em montagem)."""
    pedido = json.loads(a["pedido"] or "{}")
    feito = realizados(con, a["id"])
    r = rascunho(a)
    em_montagem = len(r.get("partes") or [])
    return {k: max(0, pedido.get(k, 0) - feito[k] - (em_montagem if r.get("especie") == k else 0)) for k in SERVICOS_PEDIDO}


def previa(con, pedido: dict[str, int]) -> dict:
    """Prévia dos valores pela tabela do TJRN, com o ISS do município (o valor final é o dos serviços realizados)."""
    if not pedido:
        raise ErroFluxo("Escolha ao menos um serviço e a quantidade")
    iss = _iss(con)
    linhas, total = [], 0
    for k, n in pedido.items():
        nome, unidade, fn = SERVICOS_PEDIDO[k]
        m = emolumentos.calcular(con, iss, fn(n))
        un = emolumentos.calcular(con, iss, fn(1))["total"]
        linhas.append({"chave": k, "nome": nome, "unidade": unidade, "quantidade": n, "unitario": un, "total": m["total"],
                       "servicos": ", ".join(sorted({l["servico"] for l in m["lancamentos"]})), "componentes": m["componentes"]})
        total += m["total"]
    return {"linhas": linhas, "total": total, "iss_percentual": iss}


def exigir_pessoas(a, pedido: dict[str, int]) -> None:
    if any(k in pedido for k in RECONHECIMENTOS) and not ids_signatarios(a):
        raise ErroFluxo("Informe as pessoas que vão assinar (consulta de cadastro, passo 1) antes de escolher o reconhecimento de firma")


def confirmar_previa(con, usuario, aid: int, pedido: dict[str, int], ip: str = "") -> None:
    a = _aberto(con, aid)
    pedido = pedido_com_ficha(con, a, pedido)
    exigir_pessoas(a, pedido)
    pv = previa(con, pedido)
    with transacao(con):
        con.execute("UPDATE atendimentos SET pedido = ?, previa_total = ?, previa_confirmada_em = ? WHERE id = ?",
                    (json.dumps(pedido), pv["total"], agora(), aid))
        auditoria.registrar(con, "balcao.previa_confirmada", usuario, "atendimento", aid, {"pedido": pedido, "total": pv["total"]}, ip)


def itens(con, aid: int):
    a = ler(con, aid)
    return todos(con, "SELECT * FROM atos WHERE protocolo_id = ? ORDER BY id", a["protocolo_id"])


def realizados(con, aid: int) -> dict[str, int]:
    """Quantidade realizada por serviço do pedido (para comparar com a prévia)."""
    cont = {k: 0 for k in SERVICOS_PEDIDO}
    mapa = {"BAL-RF-SEM": "semelhanca", "BAL-RF-AUT": "autenticidade", "BAL-RF-VEI": "veiculo", "BAL-FICHA": "ficha", "BAL-AUT": "autenticacao"}
    for a in itens(con, aid):
        if a["situacao"] == "cancelado" or a["tipo"] not in mapa:
            continue
        d = servicos.dados_de(a)
        cont[mapa[a["tipo"]]] += int(d.get("quantidade") or 1)
    return cont


def total(con, aid: int) -> int:
    return sum(a["valor_total"] for a in itens(con, aid) if a["situacao"] != "cancelado")


def _criar_item(con, usuario, a, codigo: str, dados: dict, ip: str = "") -> int:
    """Ato do balcão já conferido por quem atendeu, com a memória de cálculo. A cobrança vai ao caixa no encerramento."""
    t = catalogo.tipo(codigo)
    iss = _iss(con)
    m = emolumentos.calcular(con, iss, t.servicos(dados))
    cur = con.execute("INSERT INTO atos(protocolo_id, atribuicao, tipo, versao_catalogo, etapa, situacao, dados, criado_em, criado_por,"
                      " conferido_por, conferido_em, valor_total, memoria) VALUES (?,?,?,?,0,'aguardando_pagamento',?,?,?,?,?,?,?)",
                      (a["protocolo_id"], "notas", codigo, catalogo.VERSAO_CATALOGO, json.dumps(dados, ensure_ascii=False), agora(), usuario["id"],
                       usuario["id"], agora(), m["total"], emolumentos.memoria_json(m)))
    ato_id = cur.lastrowid
    servicos.evento(con, ato_id, usuario, "criado", f"{t.nome} (balcão) – {v.reais(m['total'])}")
    auditoria.registrar(con, "balcao.item", usuario, "ato", ato_id, {"tipo": codigo, "atendimento": a["id"], "total": m["total"]}, ip)
    return ato_id


def selar_item(con, usuario, ato_id: int, ip: str = "") -> list[str]:
    """Emite os selos do serviço na hora (fora da transação que o criou, para a transmissão ao SIEX não travar o banco)."""
    return servicos.selar(con, usuario, ato_id, ip, antes_do_pagamento=True)


def guardar_arquivo(con, usuario, conteudo: bytes, nome: str, tipo: str, finalidade: str, atendimento_id=None, ato_id=None,
                    cartao_id=None) -> int:
    if not conteudo:
        raise ErroFluxo("Arquivo vazio")
    if len(conteudo) > MAX_DIGITALIZACAO:
        raise ErroFluxo("Arquivo maior que 15 MB")
    if tipo not in TIPOS_DIGITALIZACAO:
        raise ErroFluxo("Digitalize em PDF, JPG, PNG ou TIFF")
    if not v.conteudo_confere(tipo, conteudo):
        raise ErroFluxo("O conteúdo do arquivo não corresponde ao formato informado")
    sha = hashlib.sha256(conteudo).hexdigest()
    pasta = config.banco.parent / "digitalizacoes" / (str(atendimento_id) if atendimento_id else "cartoes")
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / f"{sha}.{TIPOS_DIGITALIZACAO[tipo]}"
    destino.write_bytes(conteudo)
    nome = re.sub(r"[^\w.\- ]", "_", nome or "digitalizacao")[:120]
    cur = con.execute("INSERT INTO digitalizacoes(atendimento_id, ato_id, cartao_id, finalidade, nome, sha256, tamanho, tipo, caminho, enviado_por,"
                      " enviado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (atendimento_id, ato_id, cartao_id, finalidade, nome, sha, len(conteudo), tipo, str(destino), usuario["id"], agora()))
    return cur.lastrowid


# ------------------------------------------------------------------ cartão de autógrafo

def buscar_cartoes(con, q: str):
    q = (q or "").strip()
    dig = v.so_digitos(q)
    base = ("SELECT c.*, p.nome, p.documento FROM cartoes_autografo c JOIN pessoas p ON p.id = c.pessoa_id WHERE p.anonimizada = 0 AND ")
    if len(dig) == 11:
        return todos(con, base + "p.documento = ? ORDER BY c.situacao, c.id DESC", v.formatar_documento(dig))
    if dig and dig == q:
        return todos(con, base + "c.numero = ?", int(dig))
    if len(q) < 3:
        return []
    return todos(con, base + "p.nome LIKE ? ORDER BY p.nome, c.id DESC LIMIT 20", f"%{q}%")


def cartao(con, cartao_id: int):
    c = um(con, "SELECT c.*, p.nome, p.documento, p.nascimento, p.filiacao_pai, p.filiacao_mae, p.endereco, p.profissao, p.nacionalidade, p.estado_civil"
                " FROM cartoes_autografo c JOIN pessoas p ON p.id = c.pessoa_id WHERE c.id = ?", cartao_id)
    if not c:
        raise ErroFluxo("Cartão de autógrafo não encontrado")
    return c


def abrir_cartao(con, usuario, aid: int, f: dict, foto: tuple[bytes, str, str] | None = None, ip: str = "") -> int:
    """Cadastra o cartão (CN TJRN, art. 566) e lança o registro de firma (2200568) no atendimento. O cartão só vale (e o selo só sai)
    depois que o cartão assinado é digitalizado: ver digitalizar_cartao."""
    a = _aberto(con, aid)
    if not foto:
        raise ErroFluxo("A foto da pessoa é obrigatória no cadastro do cartão de autógrafo")
    if foto[2] not in ("image/jpeg", "image/png"):
        raise ErroFluxo("A foto deve ser JPG ou PNG")
    faltam = [rot for k, rot, _ in REQUISITOS_CARTAO if f.get(f"req_{k}") != "1"]
    if faltam:
        raise ErroFluxo("Requisitos do cartão pendentes: " + "; ".join(faltam))
    pessoa_id = int(f["pessoa_id"]) if str(f.get("pessoa_id") or "").isdigit() else None
    if not pessoa_id and v.cpf_valido(f.get("documento") or ""):
        existente = um(con, "SELECT id FROM pessoas WHERE documento = ?", v.formatar_documento(f["documento"]))
        pessoa_id = existente["id"] if existente else None  # o CPF já tem cadastro: completa-o em vez de duplicar
    if pessoa_id not in ids_signatarios(a):
        raise ErroFluxo("Esta pessoa não está na prévia do atendimento: a abertura de firma segue a quantidade da prévia")
    if restante(con, a)["ficha"] < 1:
        raise ErroFluxo("A prévia não prevê mais aberturas de firma")
    pessoa_id = salvar_pessoa(con, usuario, {**f, "tipo": "PF"}, pessoa_id, CAMPOS_CARTAO, ip)
    if um(con, "SELECT 1 FROM cartoes_autografo WHERE pessoa_id = ? AND situacao = 'ativo'", pessoa_id):
        raise ErroFluxo("Esta pessoa já tem cartão de autógrafo ativo: selecione-o na consulta")
    p = um(con, "SELECT * FROM pessoas WHERE id = ?", pessoa_id)
    if v.ler_data(p["nascimento"]) is None:
        raise ErroFluxo("Data de nascimento inválida")
    with transacao(con):
        numero = proximo_numero(con, "CARTAO-AUTOGRAFO")
        req = {k: {"ok": True, "por": usuario["login"], "em": agora()} for k, _, _ in REQUISITOS_CARTAO}
        cur = con.execute("INSERT INTO cartoes_autografo(numero, pessoa_id, situacao, doc_tipo, doc_numero, doc_orgao, doc_emissao, entregue_em, deficiencia_visual,"
                          " digital_coletada, requisitos, observacao, atendimento_id, conferido_por, criado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (numero, pessoa_id, "aguardando_assinatura", (f.get("doc_tipo") or "RG").strip()[:40], p["rg"], p["rg_orgao"], p["rg_emissao"], agora(),
                           int(f.get("deficiencia_visual") == "1"), int(f.get("digital_coletada") == "1"), json.dumps(req),
                           (f.get("observacao") or "").strip()[:500], aid, usuario["id"], agora()))
        cid = cur.lastrowid
        ato_id = _criar_item(con, usuario, a, "BAL-FICHA", {"cartao_id": cid, "cartao_numero": numero, "nomes": p["nome"],
                                                             "partes_docs": p["documento"], "quantidade": 1}, ip)
        con.execute("UPDATE cartoes_autografo SET ato_id = ? WHERE id = ?", (ato_id, cid))
        guardar_arquivo(con, usuario, foto[0], foto[1] or "foto", foto[2], "foto_pessoa", aid, None, cid)
        auditoria.registrar(con, "balcao.cartao_aberto", usuario, "cartao", cid, {"numero": numero, "pessoa": pessoa_id}, ip)
    return cid


def guardar_foto(con, usuario, cid: int, conteudo: bytes, nome: str, tipo: str, ip: str = "") -> int:
    """Foto da pessoa, mostrada na prévia do cadastro durante o reconhecimento de firma."""
    if tipo not in ("image/jpeg", "image/png"):
        raise ErroFluxo("A foto deve ser JPG ou PNG")
    c = cartao(con, cid)
    with transacao(con):
        did = guardar_arquivo(con, usuario, conteudo, nome or "foto", tipo, "foto_pessoa", c["atendimento_id"], None, cid)
        auditoria.registrar(con, "balcao.foto", usuario, "cartao", cid, {"numero": c["numero"]}, ip)
    return did


def digitalizar_cartao(con, usuario, cid: int, arquivos: list[tuple[bytes, str, str]], ip: str = "") -> int:
    """Anexa o cartão assinado digitalizado (obrigatório), ativa o cartão e emite o selo do registro de firma."""
    c = cartao(con, cid)
    if c["situacao"] != "aguardando_assinatura":
        raise ErroFluxo("Este cartão não está aguardando digitalização")
    a = _aberto(con, c["atendimento_id"])
    if not arquivos:
        raise ErroFluxo("A digitalização do cartão assinado é obrigatória: anexe o PDF ou a imagem")
    with transacao(con):
        for conteudo, nome, tipo in arquivos:
            guardar_arquivo(con, usuario, conteudo, nome, tipo, "cartao_autografo", a["id"], c["ato_id"], cid)
        con.execute("UPDATE cartoes_autografo SET situacao = 'ativo' WHERE id = ?", (cid,))
        auditoria.registrar(con, "balcao.cartao_digitalizado", usuario, "cartao", cid, {"numero": c["numero"], "arquivos": len(arquivos)}, ip)
    selar_item(con, usuario, c["ato_id"], ip)
    return cid


# ------------------------------------------------------------------ reconhecimento de firma (montagem do selo)

def rascunho(a) -> dict:
    try:
        return json.loads(a["rascunho"]) if a["rascunho"] else {}
    except ValueError:
        return {}


def _gravar_rascunho(con, aid: int, r: dict) -> None:
    con.execute("UPDATE atendimentos SET rascunho = ? WHERE id = ?", (json.dumps(r, ensure_ascii=False) if r else "", aid))


def iniciar_reconhecimento(con, usuario, aid: int, especie: str) -> None:
    a = _aberto(con, aid)
    if especie not in cb.ESPECIES:
        raise ErroFluxo("Escolha a espécie de reconhecimento")
    r = rascunho(a)
    if r.get("partes"):
        raise ErroFluxo("Há um reconhecimento em andamento: conclua ou descarte antes de começar outro")
    with transacao(con):
        _gravar_rascunho(con, aid, {"especie": especie, "partes": []})


def adicionar_parte(con, usuario, aid: int, cartao_id: int, f: dict, ip: str = "") -> None:
    """Vincula ao selo em montagem a firma do titular do cartão. Autenticidade/ATPV-e: lavra o termo de comparecimento."""
    a = _aberto(con, aid)
    r = rascunho(a)
    if not r.get("especie"):
        raise ErroFluxo("Escolha primeiro a espécie de reconhecimento")
    if len(r["partes"]) >= cb.MAX_PARTES_POR_SELO:
        raise ErroFluxo(f"O selo admite até {cb.MAX_PARTES_POR_SELO} reconhecimentos: conclua este e comece outro")
    c = cartao(con, cartao_id)
    if c["situacao"] == "aguardando_assinatura":
        raise ErroFluxo(f"O cartão nº {c['numero']} ainda não foi assinado e digitalizado: imprima, colha a assinatura e anexe o digitalizado")
    if c["situacao"] != "ativo":
        raise ErroFluxo("Cartão de autógrafo inativo: abra um novo cartão")
    if any(p["cartao_id"] == cartao_id for p in r["partes"]):
        raise ErroFluxo("Esta firma já está neste selo")
    if restante(con, a)[r["especie"]] < 1:
        raise ErroFluxo(f"A prévia não prevê mais reconhecimentos de firma ({cb.ESPECIES[r['especie']]}): a quantidade realizada deve ser a da prévia")
    if f.get("confronto") != "1":
        raise ErroFluxo("Confirme a conferência da assinatura com o cartão de autógrafo" if r["especie"] == "semelhanca"
                        else "Confirme que o signatário foi identificado e assinou na sua presença (CN TJRN, art. 568)")
    parte = {"cartao_id": cartao_id, "cartao_numero": c["numero"], "pessoa_id": c["pessoa_id"], "nome": c["nome"], "cpf": c["documento"]}
    with transacao(con):
        if r["especie"] in cb.ESPECIES_COM_TERMO:
            n = proximo_numero(con, "TERMO-COMPARECIMENTO")
            livro, folha = (n - 1) // TERMOS_POR_LIVRO + 1, (n - 1) % TERMOS_POR_LIVRO + 1
            cur = con.execute("INSERT INTO termos_comparecimento(numero, livro, folha, atendimento_id, cartao_id, pessoa_id, natureza, lavrado_em,"
                              " usuario_id) VALUES (?,?,?,?,?,?,?,?,?)",
                              (n, str(livro), str(folha), aid, cartao_id, c["pessoa_id"], r["especie"], agora(), usuario["id"]))
            parte.update({"termo_id": cur.lastrowid, "termo_numero": n})
        r["partes"].append(parte)
        _gravar_rascunho(con, aid, r)
        auditoria.registrar(con, "balcao.parte", usuario, "atendimento", aid, {"cartao": c["numero"], "especie": r["especie"]}, ip)


def reconhecer(con, usuario, aid: int, pessoa_id: int, especie: str, f: dict, ip: str = "") -> None:
    """Pelo cartão da pessoa da prévia: escolhe a espécie do serviço e vincula a firma ao selo em montagem."""
    a = _aberto(con, aid)
    if especie not in cb.ESPECIES:
        raise ErroFluxo("Escolha o serviço a realizar")
    if pessoa_id not in ids_signatarios(a):
        raise ErroFluxo("Esta pessoa não está na prévia do atendimento")
    c = cartao_da_pessoa(con, pessoa_id)
    if not c:
        raise ErroFluxo("Esta pessoa ainda não tem cartão de autógrafo: cadastre-o primeiro")
    r = rascunho(a)
    if r.get("partes") and r.get("especie") != especie:
        raise ErroFluxo("Há um reconhecimento de outra espécie em andamento: conclua ou descarte antes de começar outro")
    if not r.get("partes"):
        with transacao(con):
            _gravar_rascunho(con, aid, {"especie": especie, "partes": []})
    adicionar_parte(con, usuario, aid, c["id"], f, ip)


def assinar_termo(con, usuario, aid: int, termo_id: int, ip: str = "") -> None:
    _aberto(con, aid)
    t = um(con, "SELECT * FROM termos_comparecimento WHERE id = ? AND atendimento_id = ?", termo_id, aid)
    if not t:
        raise ErroFluxo("Termo não encontrado neste atendimento")
    with transacao(con):
        con.execute("UPDATE termos_comparecimento SET situacao = 'assinado', assinado_em = ? WHERE id = ?", (agora(), termo_id))
        auditoria.registrar(con, "balcao.termo_assinado", usuario, "termo", termo_id, {"numero": t["numero"]}, ip)


def remover_parte(con, usuario, aid: int, indice: int, ip: str = "") -> None:
    a = _aberto(con, aid)
    r = rascunho(a)
    if not 0 <= indice < len(r.get("partes", [])):
        raise ErroFluxo("Parte não encontrada")
    p = r["partes"].pop(indice)
    with transacao(con):
        if p.get("termo_id"):
            con.execute("UPDATE termos_comparecimento SET situacao = 'sem_efeito' WHERE id = ?", (p["termo_id"],))
        _gravar_rascunho(con, aid, r)
        auditoria.registrar(con, "balcao.parte_removida", usuario, "atendimento", aid, {"cartao": p["cartao_numero"]}, ip)


def descartar_reconhecimento(con, usuario, aid: int, ip: str = "") -> None:
    a = _aberto(con, aid)
    r = rascunho(a)
    with transacao(con):
        for p in r.get("partes", []):
            if p.get("termo_id"):
                con.execute("UPDATE termos_comparecimento SET situacao = 'sem_efeito' WHERE id = ?", (p["termo_id"],))
        _gravar_rascunho(con, aid, {})
        auditoria.registrar(con, "balcao.reconhecimento_descartado", usuario, "atendimento", aid, None, ip)


def concluir_reconhecimento(con, usuario, aid: int, f: dict, arquivos: list[tuple[bytes, str, str]], ip: str = "") -> int:
    """Fecha o selo em montagem: cria o ato, vincula termos e digitalizações e soma o valor ao atendimento."""
    a = _aberto(con, aid)
    r = rascunho(a)
    especie = r.get("especie")
    partes = r.get("partes") or []
    if not especie or not partes:
        raise ErroFluxo("Vincule ao menos uma firma (cartão de autógrafo) ao reconhecimento")
    documento = (f.get("documento") or "").strip()
    if len(documento) < 3:
        raise ErroFluxo("Descreva o documento em que a firma é reconhecida")
    dados = {"especie": especie, "documento": documento[:300], "quantidade": len(partes), "partes": partes,
             "nomes": "; ".join(p["nome"] for p in partes), "partes_docs": ", ".join(p["cpf"] for p in partes if p["cpf"])}
    if especie == "semelhanca":
        sol_nome, sol_cpf = (f.get("solicitante_nome") or "").strip(), (f.get("solicitante_cpf") or "").strip()
        if len(sol_nome) < 3 or not v.cpf_valido(sol_cpf):
            raise ErroFluxo("No reconhecimento por semelhança, informe o nome e um CPF válido do solicitante")
        dados.update({"solicitante_nome": sol_nome[:150], "solicitante_cpf": v.formatar_documento(sol_cpf)})
    else:
        termos = [um(con, "SELECT * FROM termos_comparecimento WHERE id = ?", p["termo_id"]) for p in partes]
        pend = [p["nome"] for p, t in zip(partes, termos) if not t or t["situacao"] != "assinado"]
        if pend:
            raise ErroFluxo("Termo de comparecimento ainda não assinado por: " + ", ".join(pend))
    if especie == "veiculo":
        for campo, rot in (("placa", "a placa"), ("renavam", "o RENAVAM"), ("crlv", "o nº do CRLV/ATPV-e")):
            if not (f.get(campo) or "").strip():
                raise ErroFluxo(f"Informe {rot} do veículo")
        dados.update({k: (f.get(k) or "").strip().upper()[:40] for k in ("placa", "renavam", "crlv")})
        dados["valor_venda"] = (f.get("valor_venda") or "").strip()[:20]
    codigo = cb.TIPO_POR_ESPECIE[especie].codigo
    with transacao(con):
        ato_id = _criar_item(con, usuario, a, codigo, dados, ip)
        for p in partes:
            if p.get("termo_id"):
                con.execute("UPDATE termos_comparecimento SET ato_id = ?, documento = ?, dados = ? WHERE id = ?",
                            (ato_id, documento[:300], json.dumps({k: dados.get(k, "") for k in ("placa", "renavam", "crlv", "valor_venda")},
                                                                  ensure_ascii=False), p["termo_id"]))
        for conteudo, nome, tipo in arquivos:
            guardar_arquivo(con, usuario, conteudo, nome, tipo, "documento_reconhecido", aid, ato_id)
        _gravar_rascunho(con, aid, {})
    selar_item(con, usuario, ato_id, ip)
    return ato_id


# ------------------------------------------------------------------ digitalização final (antes do encerramento)

def pendentes_digitalizacao(con, aid: int) -> list:
    """Reconhecimentos por autenticidade e ATPV-e cujo documento ainda não foi digitalizado (etapa final, antes de encerrar)."""
    return [i for i in itens(con, aid)
            if i["situacao"] != "cancelado" and i["tipo"] in ("BAL-RF-AUT", "BAL-RF-VEI")
            and not um(con, "SELECT 1 FROM digitalizacoes WHERE ato_id = ? AND finalidade = 'documento_reconhecido'", i["id"])]


def digitalizar_documento(con, usuario, aid: int, ato_id: int, arquivos: list[tuple[bytes, str, str]], ip: str = "") -> None:
    a = _aberto(con, aid)
    ato = um(con, "SELECT * FROM atos WHERE id = ? AND protocolo_id = ? AND situacao != 'cancelado'", ato_id, a["protocolo_id"])
    if not ato or ato["tipo"] not in ("BAL-RF-AUT", "BAL-RF-VEI", "BAL-RF-SEM"):
        raise ErroFluxo("Serviço não encontrado neste atendimento")
    if not arquivos:
        raise ErroFluxo("Anexe o PDF ou a imagem do documento reconhecido")
    with transacao(con):
        for conteudo, nome, tipo in arquivos:
            guardar_arquivo(con, usuario, conteudo, nome, tipo, "documento_reconhecido", aid, ato_id)
        auditoria.registrar(con, "balcao.documento_digitalizado", usuario, "ato", ato_id, {"arquivos": len(arquivos)}, ip)


# ------------------------------------------------------------------ autenticações

def autenticar(con, usuario, aid: int, quantidade: int, faces: int, especie: str, ip: str = "") -> int:
    """Emite as autenticações pedidas, sem o nome do requerente: um selo por documento (faces = quantidade do selo)."""
    a = _aberto(con, aid)
    pode = restante(con, a)["autenticacao"]
    if not json.loads(a["pedido"] or "{}").get("autenticacao"):
        raise ErroFluxo("A autenticação de cópias não foi selecionada na prévia")
    if quantidade > pode:
        raise ErroFluxo(f"A prévia prevê mais {pode} autenticação(ões): a quantidade realizada deve ser a da prévia")
    if not 1 <= quantidade <= 500:
        raise ErroFluxo("Quantidade de autenticações entre 1 e 500")
    if not 1 <= faces <= 200:
        raise ErroFluxo("Faces por documento entre 1 e 200")
    if especie not in cb.ESPECIES_AUTENTICACAO:
        especie = next(iter(cb.ESPECIES_AUTENTICACAO))
    with transacao(con):
        ato_id = _criar_item(con, usuario, a, "BAL-AUT", {"quantidade": quantidade, "faces": faces, "especie_aut": especie}, ip)
    selar_item(con, usuario, ato_id, ip)
    return ato_id


def remover_item(con, usuario, aid: int, ato_id: int, ip: str = "", motivo: str = "") -> None:
    a = _aberto(con, aid)
    ato = um(con, "SELECT * FROM atos WHERE id = ? AND protocolo_id = ?", ato_id, a["protocolo_id"])
    if not ato or ato["situacao"] not in ("aguardando_pagamento", "selado"):
        raise ErroFluxo("Serviço não encontrado neste atendimento")
    motivo = (motivo or "").strip()
    if ato["situacao"] == "selado" and len(motivo) < 10:
        raise ErroFluxo("O serviço já tem selo: informe o motivo da retirada (mínimo de 10 caracteres); o selo será cancelado no SIEX")
    motivo = motivo or "Retirado do atendimento antes do encerramento"
    with transacao(con):
        con.execute("UPDATE termos_comparecimento SET situacao = 'sem_efeito' WHERE ato_id = ?", (ato_id,))
        con.execute("UPDATE cartoes_autografo SET situacao = 'inativo' WHERE ato_id = ?", (ato_id,))
        auditoria.registrar(con, "balcao.item_removido", usuario, "ato", ato_id, {"atendimento": aid, "motivo": motivo}, ip)
    # selo já utilizado: cancelado no SIEX como selo inutilizado (motivo 1, CN TJRN art. 121-E)
    servicos.cancelar(con, usuario, ato_id, motivo if len(motivo) >= 10 else motivo + " (balcão)", ip, motivo_siex=1, retirada_balcao=True)


# ------------------------------------------------------------------ encerramento, pagamento e selos

def encerrar(con, usuario, aid: int, ip: str = "") -> None:
    """Encerra o atendimento e envia ao caixa uma cobrança por serviço realizado, todas no mesmo protocolo."""
    a = _aberto(con, aid)
    pend = um(con, "SELECT numero FROM cartoes_autografo WHERE atendimento_id = ? AND situacao = 'aguardando_assinatura'", aid)
    if pend:
        raise ErroFluxo(f"O cartão de autógrafo nº {pend['numero']} aguarda a assinatura e a digitalização: conclua ou retire o serviço antes de encerrar")
    if rascunho(a).get("partes"):
        raise ErroFluxo("Há um reconhecimento em andamento: conclua ou descarte antes de encerrar")
    pend = pendentes_digitalizacao(con, aid)
    if pend:
        raise ErroFluxo("Digitalize os documentos reconhecidos antes de encerrar (etapa final): " + ", ".join(
            f"{catalogo.tipo(i['tipo']).nome} – {servicos.dados_de(i).get('nomes', '')}" for i in pend))
    lista = [i for i in itens(con, aid) if i["situacao"] != "cancelado"]
    with transacao(con):
        if not lista:
            con.execute("UPDATE atendimentos SET situacao = 'cancelado', encerrado_em = ?, encerrado_por = ? WHERE id = ?", (agora(), usuario["id"], aid))
            con.execute("UPDATE protocolos SET situacao = 'cancelado' WHERE id = ?", (a["protocolo_id"],))
            auditoria.registrar(con, "balcao.encerrar_vazio", usuario, "atendimento", aid, None, ip)
            return
        for i in lista:
            t = catalogo.tipo(i["tipo"])
            if i["valor_total"] > 0:
                m = json.loads(i["memoria"])
                con.execute("INSERT INTO cobrancas(protocolo_id, ato_id, descricao, valor, memoria, criado_em, criado_por) VALUES (?,?,?,?,?,?,?)",
                            (a["protocolo_id"], i["id"], f"{t.nome} – serviços {m['descricao']}", i["valor_total"], i["memoria"], agora(), usuario["id"]))
            elif i["situacao"] == "aguardando_pagamento":
                con.execute("UPDATE atos SET situacao = 'pronto_para_selar' WHERE id = ?", (i["id"],))
        con.execute("UPDATE atendimentos SET situacao = 'encerrado', encerrado_em = ?, encerrado_por = ? WHERE id = ?", (agora(), usuario["id"], aid))
        auditoria.registrar(con, "balcao.encerrar", usuario, "atendimento", aid, {"itens": len(lista), "total": sum(i["valor_total"] for i in lista)}, ip)
        servicos.atualizar_protocolo(con, a["protocolo_id"])
    atualizar_situacao(con, aid)


def atualizar_situacao(con, aid: int) -> None:
    a = ler(con, aid)
    if a["situacao"] in ("aberto", "cancelado"):
        return
    lista = [i for i in itens(con, aid) if i["situacao"] != "cancelado"]
    quitado = caixa.saldo_protocolo(con, a["protocolo_id"])["aberto"] == 0
    if lista and all(i["situacao"] == "selado" for i in lista):
        nova = "concluido" if quitado else "encerrado"
    elif lista and all(i["situacao"] in ("pronto_para_selar", "selado") for i in lista):
        nova = "pago"
    else:
        nova = "encerrado"
    if nova != a["situacao"]:
        with transacao(con):
            con.execute("UPDATE atendimentos SET situacao = ? WHERE id = ?", (nova, aid))


def receber(con, usuario, aid: int, valor: int, meio: str, comprovante: str, ip: str = "", recebido: int = 0) -> None:
    """Recebimento no próprio balcão, pela sessão de caixa aberta do usuário."""
    a = ler(con, aid)
    sessao = caixa.sessao_aberta(con, usuario["id"])
    if not sessao:
        raise ErroFluxo("Abra o seu caixa antes de receber, ou encaminhe o cliente ao caixa")
    with transacao(con):
        try:
            pid = caixa.receber(con, sessao, a["protocolo_id"], valor, meio, comprovante, usuario["id"], recebido)
        except ValueError as e:
            raise ErroFluxo(str(e)) from e
        servicos.sincronizar_pagamentos(con, a["protocolo_id"])
        auditoria.registrar(con, "caixa.receber", usuario, "pagamento", pid, {"protocolo": a["protocolo_numero"], "valor": valor, "meio": meio,
                                                                              "origem": "balcão", "recebido": recebido}, ip)
    atualizar_situacao(con, aid)


def emitir_selos(con, usuario, aid: int, ip: str = "") -> list[str]:
    """Sela os serviços pagos. Cada ato recebe os seus selos (até 2 firmas por selo; termo com selo próprio)."""
    a = ler(con, aid)
    with transacao(con):
        servicos.sincronizar_pagamentos(con, a["protocolo_id"])
    usados = []
    for i in itens(con, aid):
        if i["situacao"] == "pronto_para_selar":
            usados += servicos.selar(con, usuario, i["id"], ip)
        elif i["situacao"] == "aguardando_pagamento" and a["situacao"] == "aberto":
            usados += selar_item(con, usuario, i["id"], ip)
    atualizar_situacao(con, aid)
    if not usados:
        raise ErroFluxo("Nenhum serviço pronto para selar: confira o pagamento no caixa")
    return usados


def lista(con, situacao: str = ""):
    sql = ("SELECT at.*, p.numero AS protocolo_numero, pe.nome AS cliente, u.nome AS atendente,"
           " (SELECT COALESCE(SUM(valor_total),0) FROM atos WHERE protocolo_id = at.protocolo_id AND situacao != 'cancelado') AS total"
           " FROM atendimentos at JOIN protocolos p ON p.id = at.protocolo_id JOIN pessoas pe ON pe.id = at.pessoa_id"
           " LEFT JOIN usuarios u ON u.id = at.aberto_por")
    if situacao:
        return todos(con, sql + " WHERE at.situacao = ? ORDER BY at.id DESC LIMIT 100", situacao)
    return todos(con, sql + " WHERE at.situacao IN ('aberto','encerrado','pago') OR at.aberto_em >= date('now','-1 day') ORDER BY at.id DESC LIMIT 100")
