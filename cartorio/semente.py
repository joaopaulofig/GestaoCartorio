"""Inicialização do banco: serventia, administrador, tabela de custas do TJRN e, opcionalmente, dados de demonstração."""
from __future__ import annotations

import json
import secrets
import string

from . import auditoria, emolumentos, selos
from .integracoes import siex
from .db import agora, criar_esquema, proximo_numero, transacao, um
from .seguranca import hash_senha


def senha_aleatoria() -> str:
    alfa = string.ascii_letters + string.digits
    base = "".join(secrets.choice(alfa) for _ in range(12))
    return base[:4] + "-" + base[4:8] + "@" + base[8:] + "7a"


def inicializar(con, demo: bool = False) -> str | None:
    """Cria o esquema e os dados mínimos. Retorna a senha inicial do admin, se criada agora."""
    criar_esquema(con)
    senha_admin = None
    with transacao(con):
        if not um(con, "SELECT 1 FROM serventia"):
            con.execute("INSERT INTO serventia(id, nome, municipio, uf, modo_demonstracao, mfa_obrigatorio) VALUES (1, ?, ?, 'RN', ?, ?)",
                        ("Serventia Extrajudicial (configure em Administração)", "Natal", int(demo), int(not demo)))
        emolumentos.semear_oficial(con)
        # Versão 2: selos do formato antigo (anterior ao número oficial do SIEX, 23 caracteres) saem do estoque.
        antigos = con.execute("UPDATE selos SET situacao = 'cancelado', siex_erro = 'Formato anterior ao selo digital do TJRN (manual SIEX 2.7)'"
                              " WHERE situacao = 'disponivel' AND (length(codigo) != 23 OR substr(codigo, 1, 2) != 'RN')").rowcount
        if antigos:
            auditoria.registrar(con, "selo.formato_antigo_retirado", None, "selo", None, {"quantidade": antigos})
        selos.encerrar_vencidos(con)  # virada de ano: selos de anos anteriores saem do estoque
        if not um(con, "SELECT 1 FROM usuarios"):
            senha_admin = "Demo@Cartorio2026" if demo else senha_aleatoria()
            con.execute("INSERT INTO usuarios(login, nome, perfil, senha_hash, trocar_senha, criado_em) VALUES ('admin', 'Administrador', 'admin', ?, ?, ?)",
                        (hash_senha(senha_admin), 0 if demo else 1, agora()))
            auditoria.registrar(con, "sistema.inicializar", None, "serventia", 1, {"demo": demo})
    if demo:
        semear_demo(con)
    from . import acervo, procedimentos
    with transacao(con):
        acervo.semear_modelos(con)
    procedimentos.sincronizar(con)  # migração onda 1: um procedimento por ato existente
    return senha_admin


USUARIOS_DEMO = [
    ("oficial", "Maria Oficial (Tabeliã/Registradora)", "oficial"),
    ("escrevente", "José Escrevente", "escrevente"),
    ("atendente", "Ana Atendente", "atendente"),
    ("caixa", "Carlos Caixa", "caixa"),
    ("auditor", "Paula Auditora", "auditor"),
    ("dpo", "Rita Encarregada de Dados", "encarregado"),
]


def semear_demo(con) -> None:
    with transacao(con):
        con.execute("UPDATE serventia SET nome = ?, cns = ?, municipio = ?, endereco = ?, oficial = ?, encarregado_nome = ?, encarregado_email = ?,"
                    " modo_demonstracao = 1, mfa_obrigatorio = 0, url_validacao_selo = ?, iss_percentual = 5.0, iss_configurado = 1,"
                    " siex_ambiente = 'simulado', nfse_emitente_doc = '11222333000181', nfse_cod_municipio = '2408102', par_segregacao_funcoes = 'desligada' WHERE id = 1",
                    ("Cartório Único Ofício de Demonstração", "99.999-9", "Natal", "Rua Exemplo, 100 – Centro – Natal/RN",
                     "Maria Oficial", "Rita Encarregada", "lgpd@cartorio-demo.invalid", "/validar"))
        for login, nome, perfil in USUARIOS_DEMO:
            if not um(con, "SELECT 1 FROM usuarios WHERE login = ?", login):
                con.execute("INSERT INTO usuarios(login, nome, perfil, senha_hash, trocar_senha, criado_em) VALUES (?,?,?,?,0,?)",
                            (login, nome, perfil, hash_senha("Demo@Cartorio2026"), agora()))
        if not um(con, "SELECT 1 FROM selos WHERE situacao = 'disponivel'"):
            serv = um(con, "SELECT * FROM serventia WHERE id = 1")
            for isento in (False, True):
                codigos, lote, _ = siex.gerar_lote(con, serv, 500, isento)
                selos.cadastrar_codigos(con, codigos, None, origem="SIMULADO (demonstração)", lote_siex=lote, cns=serv["cns"])
        if not um(con, "SELECT 1 FROM matriculas"):
            for desc, prop in [("Lote 12 da quadra 3 do Loteamento Jardim Exemplo, Natal/RN, com 360 m², limitando-se ao norte com a Rua A...",
                                "João da Silva (CPF 529.982.247-25)"),
                               ("Apartamento 101 do Edifício Exemplo, Rua B, 50, Natal/RN, área privativa de 72 m²...",
                                "Construtora Exemplo Ltda. (CNPJ 11.222.333/0001-81)")]:
                n = proximo_numero(con, "RI-MATRICULA")
                con.execute("INSERT INTO matriculas(numero, descricao_imovel, proprietarios, criado_em) VALUES (?,?,?,?)", (n, desc, prop, agora()))
        if not um(con, "SELECT 1 FROM pessoas"):
            for tipo, nome, doc in [("PF", "João da Silva", "529.982.247-25"), ("PF", "Maria Souza", "111.444.777-35"),
                                    ("PJ", "Construtora Exemplo Ltda.", "11.222.333/0001-81")]:
                con.execute("INSERT INTO pessoas(tipo, nome, documento, criado_em, email, telefone) VALUES (?,?,?,?,?,?)",
                            (tipo, nome, doc, agora(), "contato@exemplo.invalid", "(84) 99999-0000"))
    _semear_cartoes_demo(con)


def _png(largura: int, altura: int, pixel) -> bytes:
    """PNG simples gerado sem dependências (pixel(x, y) -> (r, g, b))."""
    import struct
    import zlib
    linhas = b"".join(b"\x00" + b"".join(bytes(pixel(x, y)) for x in range(largura)) for y in range(altura))

    def bloco(tipo: bytes, dados: bytes) -> bytes:
        return struct.pack(">I", len(dados)) + tipo + dados + struct.pack(">I", zlib.crc32(tipo + dados) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", struct.pack(">IIBBBBB", largura, altura, 8, 2, 0, 0, 0))
            + bloco(b"IDAT", zlib.compress(linhas)) + bloco(b"IEND", b""))


def _foto_demo(cor: tuple[int, int, int]) -> bytes:
    """Foto fictícia (silhueta) para a demonstração."""
    def px(x, y):
        if (x - 60) ** 2 + (y - 52) ** 2 <= 26 ** 2 or (y > 86 and ((x - 60) / 48) ** 2 + ((y - 150) / 64) ** 2 <= 1):
            return cor
        return (226, 232, 240)
    return _png(120, 150, px)


def _assinatura_demo() -> bytes:
    import math

    def px(x, y):
        traco = 70 + 22 * math.sin(x / 9.0) + (x - 10) * 0.04
        return (20, 40, 110) if abs(y - traco) < 2 and 10 < x < 230 else (255, 255, 255)
    return _png(240, 140, px)


def _semear_cartoes_demo(con) -> None:
    """Cartões de autógrafo de exemplo, já ativos e com foto, para treinar o reconhecimento de firma (a foto é obrigatória no cadastro)."""
    from . import balcao
    ofi = um(con, "SELECT id, login FROM usuarios WHERE login = 'oficial'")
    if not ofi or um(con, "SELECT 1 FROM cartoes_autografo"):
        return
    exemplos = [("529.982.247-25", "1975-03-14", "Antônio da Silva", "Francisca da Silva", (70, 110, 160)),
                ("111.444.777-35", "1988-09-02", "Pedro Souza", "Helena Souza", (150, 90, 110))]
    with transacao(con):
        for doc, nasc, pai, mae, cor in exemplos:
            p = um(con, "SELECT * FROM pessoas WHERE documento = ?", doc)
            if not p:
                continue
            con.execute("UPDATE pessoas SET nascimento = ?, filiacao_pai = ?, filiacao_mae = ?, estado_civil = 'Casado(a)', profissao = 'Comerciante',"
                        " nacionalidade = 'Brasileira', rg = '1234567', rg_orgao = 'SSP/RN', rg_emissao = '2015-05-20',"
                        " logradouro = 'Rua Exemplo', numero_end = '100', bairro = 'Centro', municipio = 'Natal', uf = 'RN', cep = '59000-000',"
                        " endereco = 'Rua Exemplo, 100, Centro – Natal/RN – CEP 59000-000' WHERE id = ?", (nasc, pai, mae, p["id"]))
            numero = proximo_numero(con, "CARTAO-AUTOGRAFO")
            req = json.dumps({k: {"ok": True, "por": ofi["login"], "em": agora()} for k, _, _ in balcao.REQUISITOS_CARTAO})
            cur = con.execute("INSERT INTO cartoes_autografo(numero, pessoa_id, situacao, doc_tipo, doc_numero, doc_orgao, doc_emissao, entregue_em,"
                              " requisitos, observacao, conferido_por, criado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                              (numero, p["id"], "ativo", "RG", "1234567", "SSP/RN", "2015-05-20", agora(), req, "Cartão de exemplo (demonstração)",
                               ofi["id"], agora()))
            for conteudo, nome, fin in ((_foto_demo(cor), "foto-demo.png", "foto_pessoa"), (_assinatura_demo(), "cartao-demo.png", "cartao_autografo")):
                balcao.guardar_arquivo(con, ofi, conteudo, nome, "image/png", fin, None, None, cur.lastrowid)
