"""Matrícula de 32 dígitos das certidões do Registro Civil (Prov. CNJ 63/2017, art. 2º; CNN, Prov. CNJ 149/2023).

Composição: CNS (6) + acervo (2) + serviço 55 (2) + ano (4) + tipo de livro (1) + livro (5) + folha (3) + termo (7) + DV (2).
O cálculo do dígito verificador NÃO está implementado: o texto das normas lidas só diz que o DV é "formado automaticamente"
pelo programa da Corregedoria, sem publicar pesos nem módulo (PEND-RC-32). Até receber um exemplo conferido, o DV é digitado
e o sistema confere só a estrutura dos 30 primeiros dígitos.
"""
from __future__ import annotations

import re

LIVROS = {"1": "Livro A (nascimento)", "2": "Livro B (casamento)", "3": "Livro B Auxiliar (casamento religioso)", "4": "Livro C (óbito)",
          "5": "Livro C Auxiliar (natimorto)", "6": "Livro D (proclamas)", "7": "Livro E"}


def base30(cns: str, acervo: str, ano: int, tipo_livro: str, livro: int, folha: int, termo: int) -> str:
    cns = re.sub(r"\D", "", cns or "")
    if len(cns) != 6:
        raise ValueError("CNS deve ter 6 dígitos.")
    if tipo_livro not in LIVROS:
        raise ValueError("Tipo de livro inválido.")
    if not (0 < int(livro) <= 99999 and 0 < int(folha) <= 999 and 0 < int(termo) <= 9999999 and 1800 <= int(ano) <= 2999):
        raise ValueError("Livro, folha, termo ou ano fora do limite.")
    return f"{cns}{int(acervo):02d}55{int(ano):04d}{tipo_livro}{int(livro):05d}{int(folha):03d}{int(termo):07d}"


def estrutura_valida(matricula: str) -> list[str]:
    """Erros de estrutura de uma matrícula digitada (32 dígitos, serviço 55, tipo de livro conhecido). Não confere o DV."""
    d = re.sub(r"\D", "", matricula or "")
    erros = []
    if len(d) != 32:
        return [f"A matrícula deve ter 32 dígitos (tem {len(d)})."]
    if d[8:10] != "55":
        erros.append("Posições 9 e 10 devem ser 55 (registro civil das pessoas naturais).")
    if d[14] not in LIVROS:
        erros.append("Posição 15 (tipo de livro) deve ir de 1 a 7.")
    return erros
