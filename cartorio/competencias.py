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

# Áreas transversais (valem para qualquer serventia). Cada uma é UM item da barra lateral e abre uma tela com abas e cartões grandes:
# chave -> (nome, ícone, descrição, [(aba, [(rótulo, caminho, ícone, permissão, prefixo que marca "ativo", descrição)])]).
AREAS = {
    "acompanhar": ("Acompanhar", "lista", "Tarefas, prazos, certidões, consultas, livros e índices", [
        ("Hoje", [("Minhas tarefas", "/tarefas", "lista", "protocolo.ver", "/tarefas", "O que depende de você agora"),
                  ("Prazos", "/prazos", "livro", "protocolo.ver", "/prazos", "Vencimentos de exigências, dúvidas e atos"),
                  ("Certidões", "/certidoes", "lista", "protocolo.ver", "/certidoes", "Pedidos e prazos de entrega"),
                  ("Consultas", "/consultas", "lista", "protocolo.ver", "/consultas", "Buscar atos, partes e selos")]),
        ("Livros e relatórios", [("Termos de livros e volumes", "/livros", "livro", "protocolo.ver", "/livros", "Abertura, encerramento e volumes"),
                                 ("Índices (pessoal e real)", "/indices", "lista", "protocolo.ver", "/indices", "Índice por nome e por imóvel"),
                                 ("Relatório mensal", "/relatorios/mensal", "lista", "caixa.relatorios", "/relatorios", "Atos, selos e arrecadação do mês")])]),
    "financeiro": ("Financeiro e fiscal", "caixa", "Caixa, conciliação, notas fiscais, livro diário e selos", [
        ("Caixa", [("Caixa", "/caixa", "caixa", "caixa.operar", "/caixa$", "Receber, dar troco e fechar o dia"),
                   ("Conciliação", "/caixa/relatorios", "lista", "caixa.relatorios", "/caixa/relatorios", "Caixa × atos × selos")]),
        ("Fiscal", [("Notas fiscais (NFS-e)", "/fiscal/nfse", "protocolo", "nfse.ver", "/fiscal", "Notas emitidas e configuração"),
                    ("Livro diário auxiliar (caixa)", "/livro", "livro", "livro.ver", "/livro", "Receitas e despesas do mês")]),
        ("Selos", [("Selos (SIEX)", "/selos", "selo", "selo.ver", "/selos", "Estoque, lotes e rastreio")])]),
    "gestao": ("Gestão e conformidade", "cadeado", "Centrais, LGPD e auditoria", [
        ("Centrais", [("Centrais e integrações", "/integracoes", "rede", "integracao.ver", "/integracoes", "Fila de envios e credenciais")]),
        ("LGPD e auditoria", [("LGPD", "/lgpd", "cadeado", "lgpd.gerir", "/lgpd", "Pedidos de titulares e incidentes"),
                              ("Auditoria", "/auditoria", "livro", "auditoria.ver", "/auditoria", "Trilha de quem fez o quê")])]),
}


def itens_da_area(chave: str, usuario) -> list[tuple[str, list[dict]]]:
    """Abas da área com os itens que o usuário pode abrir (aba sem item some)."""
    out = []
    for aba, lista in AREAS[chave][3]:
        itens = [{"rotulo": r, "url": u, "icone": i, "descricao": d} for r, u, i, p, _m, d in lista if seguranca.pode(usuario, p)]
        if itens:
            out.append((aba, itens))
    return out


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
    """Barra lateral enxuta (uso por toque): atender, uma entrada por competência e uma por área. O resto vem em cartões e abas."""
    pode = lambda p: seguranca.pode(usuario, p)  # noqa: E731
    grupos: list[dict] = []
    atender = []
    if pode("protocolo.criar"):
        atender.append({"rotulo": "Novo atendimento", "url": "/protocolos/novo", "icone": "protocolo", "ativo": caminho == "/protocolos/novo"})
    if pode("protocolo.ver"):
        atender.append({"rotulo": "Protocolos", "url": "/protocolos", "icone": "lista", "ativo": caminho.startswith("/protocolos") and caminho != "/protocolos/novo"})
    if pode("pessoa.ver"):
        atender.append({"rotulo": "Pessoas", "url": "/pessoas", "icone": "pessoa", "ativo": caminho.startswith("/pessoas")})
    if atender:
        grupos.append({"nome": "Atender", "competencia": None, "itens": atender})
    comp = []
    if pode("protocolo.ver"):
        for atr in do_usuario(serv, usuario):
            info = catalogo.ATRIBUICOES[atr]
            comp.append({"rotulo": NOMES_CURTOS[atr], "url": f"/modulo/{atr}", "icone": info[2],
                         "ativo": competencia_da_rota(caminho) == atr or caminho.startswith(f"/modulo/{atr}")})
    if comp:
        grupos.append({"nome": "Competências", "competencia": "todas", "itens": comp})
    areas = []
    for chave, (nome, icone, _d, abas) in AREAS.items():
        if itens_da_area(chave, usuario):
            marcas = [m for _a, lista in abas for _r, _u, _i, _p, m, _d in lista]
            areas.append({"rotulo": nome, "url": f"/area/{chave}", "icone": icone,
                          "ativo": caminho == f"/area/{chave}" or any(_ativo(caminho, m) for m in marcas)})
    if areas:
        grupos.append({"nome": "Trabalho", "competencia": None, "itens": areas})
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
