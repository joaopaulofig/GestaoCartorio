"""Catálogo de atos por atribuição."""
from __future__ import annotations

from . import atos_extra, avulsos, balcao, notas, protesto, rcpn, ri, rtd_rcpj
from .base import VERSAO_CATALOGO, TipoAto  # noqa: F401

ATRIBUICOES = {
    "notas": ("Tabelionato de Notas", "Escrituras, procurações, firmas e autenticações", "pena"),
    "ri": ("Registro de Imóveis", "Prenotação, registro, averbação e matrícula", "casa"),
    "rcpn": ("Registro Civil das Pessoas Naturais", "Nascimento, casamento, óbito e averbações", "pessoas"),
    "protesto": ("Tabelionato de Protesto", "Apontamento, intimação, protesto e cancelamento", "carimbo"),
    "rtd": ("Registro de Títulos e Documentos", "Registros, conservação e notificações", "pasta"),
    "rcpj": ("Registro Civil de Pessoas Jurídicas", "Associações, fundações e sociedades simples", "predio"),
}

_TODOS = notas.TIPOS + ri.TIPOS + rcpn.TIPOS + protesto.TIPOS + rtd_rcpj.TIPOS_RTD + rtd_rcpj.TIPOS_RCPJ + avulsos.TIPOS + atos_extra.TIPOS
TIPOS: dict[str, TipoAto] = {t.codigo: t for t in _TODOS}
assert len(TIPOS) == len(_TODOS), "código de ato duplicado no catálogo"
# Atos do balcão de firmas e autenticações: criados pelo próprio balcão, sem passo a passo.
TIPOS_BALCAO: dict[str, TipoAto] = {t.codigo: t for t in balcao.TIPOS}
# Firmas, autenticações e fichas passaram a ser feitas no balcão; os tipos antigos continuam válidos para os atos já existentes.
# A prenotação é a etapa 1 do procedimento de cada serviço do RI e a nota devolutiva sai do exame (etapa 3): não são serviços à parte.
FORA_DO_MENU = {"NOT-RF-SEM", "NOT-RF-AUT", "NOT-AUT", "NOT-FICHA", "RI-PREN", "RI-NOTA"}


def por_atribuicao(atribuicao: str, menu: bool = True) -> list[TipoAto]:
    lista = [t for t in _TODOS if t.atribuicao == atribuicao and not (menu and t.codigo in FORA_DO_MENU)]
    return lista if menu else lista + [t for t in balcao.TIPOS if t.atribuicao == atribuicao]


def tipo(codigo: str) -> TipoAto | None:
    return TIPOS.get(codigo) or TIPOS_BALCAO.get(codigo)
