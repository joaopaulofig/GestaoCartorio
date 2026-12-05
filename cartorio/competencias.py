"""Competências (atribuições) da serventia: quais existem, o que cada uma mostra no menu e quais rotas ficam bloqueadas.

Regra única do sistema: se a serventia não tem uma competência (Administração → Serventia → Competências, ou
Cadastro CNJ), nada dela aparece (menu, painel, listas, formulários, consultas, certidões, obrigações) e as rotas
próprias dela respondem "competência não habilitada". Os dados já gravados continuam no banco; reabilitar a
competência os traz de volta.
"""
from __future__ import annotations

from . import catalogo, seguranca

NOMES_CURTOS = {"notas": "Notas", "ri": "Registro de Imóveis", "rcpn": "Registro Civil", "protesto": "Protesto",
                "rtd": "Títulos e Documentos", "rcpj": "Pessoas Jurídicas"}

# Rotas que pertencem a uma só competência (prefixo do caminho -> competência).
PREFIXOS = (("/notas", "notas"), ("/balcao", "notas"), ("/ri/", "ri"), ("/protesto", "protesto"),
            ("/rcpn", "rcpn"), ("/rcpj", "rcpj"))

# Itens do menu de cada competência: (rótulo, caminho, ícone, permissão, prefixo que marca "ativo").
ITENS = {
    "notas": [("Novo ato", "/modulo/notas", "pena", "protocolo.ver", "/modulo/notas"),
              ("Balcão: firmas e autenticações", "/balcao", "pena", "protocolo.criar", "/balcao"),
              ("Livros de Notas", "/notas/livro", "livro", "protocolo.ver", "/notas/livro"),
              ("Agenda de lavratura", "/notas/agenda", "lista", "protocolo.ver", "/notas/agenda")],
    "ri": [("Novo ato", "/modulo/ri", "casa", "protocolo.ver", "/modulo/ri"),
           ("Encerramento diário", "/ri/encerramento", "livro", "protocolo.ver", "/ri/encerramento"),
           ("Indicadores real e pessoal", "/ri/indicadores", "lista", "protocolo.ver", "/ri/indicadores")],
    "rcpn": [("Novo ato", "/modulo/rcpn", "pessoas", "protocolo.ver", "/modulo/rcpn"),
             ("Anotações e comunicações", "/rcpn/anotacoes", "lista", "protocolo.ver", "/rcpn/anotacoes")],
    "protesto": [("Novo ato", "/modulo/protesto", "carimbo", "protocolo.ver", "/modulo/protesto"),
                 ("Painel e lotes (CENPROT)", "/protesto/painel", "lista", "protocolo.ver", "/protesto/painel")],
    "rtd": [("Novo ato", "/modulo/rtd", "pasta", "protocolo.ver", "/modulo/rtd")],
    "rcpj": [("Novo ato", "/modulo/rcpj", "predio", "protocolo.ver", "/modulo/rcpj"),
             ("Entidades e diretorias", "/rcpj/entidades", "lista", "protocolo.ver", "/rcpj/entidades")],
}

# Menu transversal (vale para qualquer serventia): (grupo, [(rótulo, caminho, ícone, permissão, prefixo)]).
TRANSVERSAIS = [
    ("Atendimento", [("Novo atendimento", "/protocolos/novo", "protocolo", "protocolo.criar", "/protocolos/novo"),
                     ("Protocolos", "/protocolos", "protocolo", "protocolo.ver", "/protocolos"),
                     ("Pessoas", "/pessoas", "pessoa", "pessoa.ver", "/pessoas"),
                     ("Minhas tarefas", "/tarefas", "lista", "protocolo.ver", "/tarefas"),
                     ("Prazos", "/prazos", "livro", "protocolo.ver", "/prazos"),
                     ("Certidões", "/certidoes", "lista", "protocolo.ver", "/certidoes"),
                     ("Consultas", "/consultas", "lista", "protocolo.ver", "/consultas")]),
    ("Acervo e relatórios", [("Termos de livros e volumes", "/livros", "livro", "protocolo.ver", "/livros"),
                             ("Índices (pessoal e real)", "/indices", "lista", "protocolo.ver", "/indices"),
                             ("Relatório mensal", "/relatorios/mensal", "lista", "caixa.relatorios", "/relatorios")]),
    ("Financeiro e fiscal", [("Caixa", "/caixa", "caixa", "caixa.operar", "/caixa$"),
                             ("Conciliação", "/caixa/relatorios", "lista", "caixa.relatorios", "/caixa/relatorios"),
                             ("Notas fiscais (NFS-e)", "/fiscal/nfse", "protocolo", "nfse.ver", "/fiscal"),
                             ("Livro diário auxiliar (caixa)", "/livro", "livro", "livro.ver", "/livro"),
                             ("Selos (SIEX)", "/selos", "selo", "selo.ver", "/selos")]),
    ("Centrais", [("Centrais e integrações", "/integracoes", "rede", "integracao.ver", "/integracoes")]),
    ("Governança", [("LGPD", "/lgpd", "cadeado", "lgpd.gerir", "/lgpd"),
                    ("Auditoria", "/auditoria", "livro", "auditoria.ver", "/auditoria")]),
]


def ativas(serv) -> list[str]:
    """Competências da serventia, na ordem do catálogo."""
    marcadas = set((serv["atribuicoes"] or "").split(","))
    return [a for a in catalogo.ATRIBUICOES if a in marcadas]


def ativa(serv, atribuicao: str) -> bool:
    return atribuicao in ativas(serv)


def do_usuario(serv, usuario) -> list[str]:
    """Competências ativas em que o usuário também está habilitado."""
    return [a for a in ativas(serv) if seguranca.atua_em(usuario, a)]


def competencia_da_rota(caminho: str) -> str | None:
    """Competência exigida por um caminho (None = rota transversal)."""
    for prefixo, atr in PREFIXOS:
        if caminho == prefixo.rstrip("/") or caminho.startswith(prefixo if prefixo.endswith("/") else prefixo + "/"):
            return atr
    for raiz in ("/modulo/", "/consultas/"):
        if caminho.startswith(raiz):
            atr = caminho[len(raiz):].split("/")[0]
            return atr if atr in catalogo.ATRIBUICOES else None
    return None


def _ativo(caminho: str, marca: str) -> bool:
    if marca.endswith("$"):
        return caminho == marca[:-1]
    return caminho == marca or caminho.startswith(marca + "/") or (marca == "/protocolos" and caminho.startswith("/protocolos"))


def montar_menu(serv, usuario, caminho: str) -> list[dict]:
    """Menu lateral agrupado: transversais de atendimento, uma seção por competência ativa e o restante."""
    pode = lambda p: seguranca.pode(usuario, p)  # noqa: E731

    def itens(lista):
        return [{"rotulo": r, "url": u, "icone": i, "ativo": _ativo(caminho, m)} for r, u, i, p, m in lista if pode(p)]

    grupos: list[dict] = []
    for i, (nome, lista) in enumerate(TRANSVERSAIS):
        if nome == "Acervo e relatórios":
            for atr in do_usuario(serv, usuario):  # seções das competências entre o atendimento e o acervo
                it = itens(ITENS[atr])
                if it and pode("protocolo.ver"):
                    grupos.append({"nome": NOMES_CURTOS[atr], "competencia": atr, "itens": it})
        it = itens(lista)
        if it:
            grupos.append({"nome": nome, "competencia": None, "itens": it})
    return grupos


def migalhas(caminho: str) -> list[tuple[str, str]]:
    """Trilha 'Competência › Seção' para as páginas que não trazem a sua própria. [(rótulo, url|'')]."""
    atr = competencia_da_rota(caminho)
    if not atr:
        return []
    trilha = [(NOMES_CURTOS[atr], f"/modulo/{atr}")]
    for r, u, _i, _p, m in ITENS[atr]:
        if _ativo(caminho, m) and u != f"/modulo/{atr}":
            trilha.append((r, ""))
            break
    return trilha


def do_livro(chave: str) -> str | None:
    """Competência dona de uma chave de numeração/livro (None = transversal)."""
    for t in catalogo.TIPOS.values():
        if getattr(t, "livro", None) == chave:
            return t.atribuicao
    if chave.startswith("RI-"):
        return "ri"
    if chave in ("CARTAO-AUTOGRAFO", "TERMO-COMPARECIMENTO"):
        return "notas"
    return None


# Centrais que só fazem sentido para certas competências (as ausentes daqui servem a todas: SIEX, CONECTA+RN, COAF).
CENTRAIS = {"ONR": {"ri"}, "CNIB": {"ri", "notas"}, "CENSEC": {"notas"}, "e-Notariado": {"notas"}, "DOI": {"ri", "notas"},
            "CRC": {"rcpn"}, "SIRC": {"rcpn"}, "Receita Federal": {"rcpn"}, "CENPROT": {"protesto"}, "ONRTDPJ": {"rtd", "rcpj"}}


def central_ativa(serv, sigla: str) -> bool:
    exige = CENTRAIS.get(sigla)
    return not exige or bool(exige & set(ativas(serv)))
