"""Minutas padronizadas com cláusulas selecionáveis (todas as especialidades).

Cada tipo de ato pode declarar uma lista de `Clausula`. Uma cláusula pode ser:
- fixa (sempre entra no texto, quando a condição `quando` estiver satisfeita); ou
- opcional (o escrevente marca "Incluir cláusula: …" = Sim).
Ao marcar, aparecem só os campos daquela cláusula, e o texto dela é gerado a partir dos dados.
Uma cláusula pode ter variantes de texto conforme o valor de um campo (ex.: espécie da averbação).

O texto montado entra no modelo do documento no lugar de {clausulas_minuta}. Qualquer dado usado
por uma cláusula escolhida que esteja em branco bloqueia o envio para conferência (validar).

Os textos são modelos de praxe com base na lei e no CN do TJRN e DEVEM ser revisados pelo oficial
antes do uso em produção.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

from .base import Campo, Etapa, Requisito, ativo

ORDINAIS = ["PRIMEIRA", "SEGUNDA", "TERCEIRA", "QUARTA", "QUINTA", "SEXTA", "SÉTIMA", "OITAVA", "NONA", "DÉCIMA",
            "DÉCIMA PRIMEIRA", "DÉCIMA SEGUNDA", "DÉCIMA TERCEIRA", "DÉCIMA QUARTA", "DÉCIMA QUINTA", "DÉCIMA SEXTA",
            "DÉCIMA SÉTIMA", "DÉCIMA OITAVA", "DÉCIMA NONA", "VIGÉSIMA"]
MARCA = "{clausulas_minuta}"


@dataclass
class Clausula:
    id: str
    titulo: str
    texto: str | dict
    campos: list[Campo] = field(default_factory=list)
    fundamento: str = ""
    fixa: bool = False
    quando: tuple | None = None
    variante: str = ""  # campo cujo valor escolhe o texto quando `texto` é dict ("*" = padrão)


def chave(c: Clausula) -> str:
    return f"cl_{c.id}"


def escolhida(c: Clausula, d: dict) -> bool:
    if not ativo(c.quando, d):
        return False
    return c.fixa or (d.get(chave(c)) or "") == "Sim"


def texto_de(c: Clausula, d: dict) -> str | None:
    if isinstance(c.texto, str):
        return c.texto
    return c.texto.get(d.get(c.variante) or "", c.texto.get("*"))


def etapa_minuta(titulo: str, descricao: str, clausulas: list[Clausula], antes: list[Campo] | None = None,
                 requisitos: list[Requisito] | None = None, regra=None) -> Etapa:
    """Etapa do assistente: campos das cláusulas fixas e, para cada opcional, o seletor e seus campos condicionais."""
    campos: list[Campo] = list(antes or [])
    for c in clausulas:
        if c.fixa:
            campos += [replace(x, quando=x.quando or c.quando) for x in c.campos]
            continue
        campos.append(Campo(chave(c), f"Incluir cláusula: {c.titulo}", "sim_nao", obrigatorio=False, quando=c.quando,
                            largura="inteira", ajuda=c.fundamento))
        campos += [replace(x, quando=x.quando or (chave(c), "Sim")) for x in c.campos]
    return Etapa(titulo, descricao + " Os textos são de praxe e precisam de revisão do oficial.", campos, requisitos or [], regra)


def montar(clausulas: list[Clausula], d: dict, estilo: str = "corrido") -> str:
    partes = []
    for c in clausulas:
        if not escolhida(c, d):
            continue
        t = texto_de(c, d)
        if t:
            partes.append((c, t.strip()))
    if estilo == "clausula":
        return "\n".join(f"CLÁUSULA {ORDINAIS[min(i, len(ORDINAIS) - 1)]} – {c.titulo.upper()}: {t}" for i, (c, t) in enumerate(partes))
    if estilo == "itens":
        return "\n".join(f"{i}. {t}" for i, (c, t) in enumerate(partes, 1))
    return " ".join(t for c, t in partes)


def aplicar(modelo: str, tipo, d: dict) -> str:
    """Troca {clausulas_minuta} pelas cláusulas escolhidas (os {campos} delas são preenchidos depois)."""
    if MARCA not in modelo or not getattr(tipo, "clausulas", None):
        return modelo
    return modelo.replace(MARCA, montar(tipo.clausulas, d, getattr(tipo, "estilo_clausulas", "corrido")))


def validar(tipo, d: dict) -> list[str]:
    """Dados exigidos pelas cláusulas escolhidas. Só confere {campos} declarados no ato (os demais são do sistema)."""
    if not getattr(tipo, "clausulas", None):
        return []
    rotulos = {c.nome: c.rotulo for e in tipo.etapas for c in e.campos}
    erros = []
    for c in tipo.clausulas:
        if not escolhida(c, d):
            continue
        t = texto_de(c, d)
        if t is None:
            erros.append(f"Cláusula “{c.titulo}”: escolha a opção que define o texto ({rotulos.get(c.variante, c.variante)})")
            continue
        for nome in dict.fromkeys(re.findall(r"\{(\w+)\}", t)):
            if nome in rotulos and not str(d.get(nome) or "").strip():
                erros.append(f"Cláusula “{c.titulo}”: falta {rotulos[nome]}")
    return erros
