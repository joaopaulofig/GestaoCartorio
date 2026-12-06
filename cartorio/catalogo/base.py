"""Motor do passo a passo dos atos.

Cada tipo de ato declara etapas com campos (dados mínimos necessários, LGPD art. 6º, III) e
requisitos (checklist com fundamento normativo). O ato só segue para conferência quando todas as
etapas estão válidas; só é selado depois de conferido e pago (ou com gratuidade fundamentada).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

from .. import validacao as v

VERSAO_CATALOGO = "2026.12-v2"

# Estados de um requisito do checklist (escopo.md §9.2)
ESTADOS_REQUISITO = {
    "": "Não avaliado",
    "atendido": "Atendido",
    "atendido_titulo": "Atendido pelo título apresentado",
    "nao_se_aplica": "Não se aplica",
    "dispensado": "Dispensado (com fundamento)",
    "pendente": "Pendente",
}
ESTADOS_OK = {"atendido", "atendido_titulo", "nao_se_aplica", "dispensado"}


@dataclass
class Campo:
    nome: str
    rotulo: str
    tipo: str = "texto"  # texto, area, data, hora, cpf, cnpj, doc, cep, telefone, dinheiro, numero, matricula, uf, opcoes, sim_nao, email
    obrigatorio: bool = True
    opcoes: list[str] | None = None
    ajuda: str = ""
    quando: tuple[str, str | tuple] | None = None  # (campo, valor ou tupla de valores) para exibir/exigir
    largura: str = "metade"  # metade, inteira, terco
    pessoal: bool = False  # dado pessoal: mascarado em listagens
    de: tuple[str, str] | None = None  # preenchimento automático: (campo de origem ou "@serventia.coluna", modelo com {}), p.ex. ("hora_nascimento", ", às {}")


@dataclass
class Requisito:
    id: str
    texto: str
    fundamento: str = ""
    obrigatorio: bool = True
    quando: tuple[str, str | tuple] | None = None
    dispensavel: bool = False  # admite "dispensado" com justificativa
    titulo: bool = False  # admite "atendido pelo título apresentado" (CGJ/RN art. 291)


@dataclass
class Etapa:
    titulo: str
    descricao: str = ""
    campos: list[Campo] = field(default_factory=list)
    requisitos: list[Requisito] = field(default_factory=list)
    regra: Callable[[dict], list[str]] | None = None  # validação de negócio adicional


@dataclass
class Central:
    sigla: str
    operacao: str
    prazo: str = ""
    quando: tuple[str, str | tuple] | None = None


@dataclass
class TipoAto:
    codigo: str
    atribuicao: str
    nome: str
    descricao: str
    fundamento: str
    etapas: list[Etapa]
    emolumento: str  # código (ou prefixo de faixa) na tabela de emolumentos
    base_calculo: str | None = None  # campo com o valor do negócio, quando a tabela é por faixa
    quantidade: str | None = None  # campo que multiplica o valor (ex.: nº de cópias)
    livro: str | None = None  # chave de numeração do livro; None = ato sem livro
    centrais: list[Central] = field(default_factory=list)
    gratuito_por_lei: str = ""  # fundamento quando o ato é sempre gratuito
    gratuidades: list[int] = field(default_factory=list)  # motivos de isenção do SIEX admitidos além dos gerais (1, 2, 4 e 8)
    documento: str = ""  # modelo do documento final, com {campo}
    titulo_documento: str = ""
    resumo: Callable[[dict], str] | None = None
    regra_final: Callable[[dict], list[str]] | None = None
    exige_selo: bool = True
    # ---- versão 2: tabela de custas do TJRN e SIEX 2.7
    servicos: Callable[[dict], list[dict]] | None = None  # serviços da tabela (código, base, quantidade, status) a partir dos dados
    objeto: str = ""  # resumo enviado na tag <objeto> (Tabelas 6 e 7 do manual SIEX), com {campo}
    partes: tuple[str, ...] = ()  # campos com CPF/CNPJ das partes (tag <partes>)
    credor: str = ""  # campo com o CPF/CNPJ do credor (protesto, tag <credor>)
    motivo_isencao_lei: int | None = None  # motivo SIEX quando o ato é sempre isento (ex.: 3 – Lei 9.534/1997)
    atualiza: tuple[str, str, int] | None = None  # (ato de origem, campo com o nº do ato de origem, novo status do selo de origem)
    referencia: tuple[str, str] | None = None  # (ato de origem, campo) cujo selo vai na tag <referenteSelo>
    origem_siex: str = ""  # campo que define a origem (1 balcão, 2 site, 3 central, 4 distribuidor)
    siex_extra: Callable[[dict], dict] | None = None  # tags adicionais do selo (ex.: tipo de intimação, motivo do cancelamento)
    # ---- minutas padronizadas (cartorio/catalogo/minutas.py): cláusulas fixas/opcionais que geram o texto em {clausulas_minuta}
    clausulas: list = field(default_factory=list)
    estilo_clausulas: str = "corrido"  # corrido (assentos), itens (exigências/instrumentos) ou clausula (CLÁUSULA PRIMEIRA…)

    def todas_etapas(self) -> list[Etapa]:
        return self.etapas


def ativo(cond, dados: dict) -> bool:
    if not cond:
        return True
    campo, valor = cond
    atual = (dados.get(campo) or "")
    if isinstance(valor, tuple):
        return atual in valor
    return atual == valor


def validar_campo(c: Campo, valor: str) -> str | None:
    valor = v.normalizar(c.tipo, valor)
    if not valor:
        return f"{c.rotulo}: preenchimento obrigatório" if c.obrigatorio else None
    if c.tipo == "cpf" and not v.cpf_valido(valor):
        return f"{c.rotulo}: CPF inválido"
    if c.tipo == "cnpj" and not v.cnpj_valido(valor):
        return f"{c.rotulo}: CNPJ inválido"
    if c.tipo == "doc" and not (v.cpf_valido(valor) or v.cnpj_valido(valor)):
        return f"{c.rotulo}: CPF/CNPJ inválido"
    if c.tipo == "data" and not v.ler_data(valor):
        return f"{c.rotulo}: data inválida"
    if c.tipo == "dinheiro":
        try:
            if v.para_centavos(valor) < 0:
                return f"{c.rotulo}: valor não pode ser negativo"
        except ValueError:
            return f"{c.rotulo}: valor inválido"
    if c.tipo in ("numero", "matricula") and not valor.isdigit():
        return f"{c.rotulo}: informe apenas números"
    if c.tipo == "hora" and not v.formatar_hora(valor):
        return f"{c.rotulo}: hora inválida (use HH:MM)"
    if c.tipo == "cep" and len(v.so_digitos(valor)) != 8:
        return f"{c.rotulo}: CEP inválido (8 dígitos)"
    if c.tipo == "telefone" and not v.telefone_valido(valor):
        return f"{c.rotulo}: telefone inválido (DDD + número)"
    if c.tipo == "uf" and not re.fullmatch(r"[A-Z]{2}", valor):
        return f"{c.rotulo}: UF inválida"
    if c.tipo == "email" and ("@" not in valor or "." not in valor.split("@")[-1]):
        return f"{c.rotulo}: e-mail inválido"
    if c.tipo in ("opcoes", "sim_nao"):
        ops = c.opcoes or ["Sim", "Não"]
        if valor not in ops:
            return f"{c.rotulo}: escolha uma das opções"
    return None


def validar_etapa(tipo: TipoAto, idx: int, dados: dict, checklist: dict) -> list[str]:
    etapa = tipo.etapas[idx]
    erros: list[str] = []
    for c in etapa.campos:
        if not ativo(c.quando, dados):
            continue
        e = validar_campo(c, dados.get(c.nome, ""))
        if e:
            erros.append(e)
    for r in etapa.requisitos:
        if not ativo(r.quando, dados):
            continue
        resp = checklist.get(r.id) or {}
        est = resp.get("estado", "")
        if est == "dispensado":
            if not r.dispensavel:
                erros.append(f"Requisito “{r.texto}” não admite dispensa")
            elif len((resp.get("obs") or "").strip()) < 10:
                erros.append(f"Requisito “{r.texto}”: informe o fundamento da dispensa")
        elif est == "atendido_titulo" and not r.titulo:
            erros.append(f"Requisito “{r.texto}”: não pode ser atendido pelo título")
        elif est == "nao_se_aplica" and r.obrigatorio:
            erros.append(f"Requisito “{r.texto}” é obrigatório neste ato e não pode ser marcado como “não se aplica”")
        elif est not in ESTADOS_OK:
            if r.obrigatorio:
                erros.append(f"Requisito pendente: {r.texto}")
            elif not est:
                erros.append(f"Avalie o requisito: {r.texto}")
    if etapa.regra and not erros:
        erros.extend(etapa.regra(dados))
    return erros


def validar_tudo(tipo: TipoAto, dados: dict, checklist: dict) -> dict[int, list[str]]:
    res = {}
    for i in range(len(tipo.etapas)):
        e = validar_etapa(tipo, i, dados, checklist)
        if e:
            res[i] = e
    if not res and tipo.clausulas:
        from .minutas import validar as validar_clausulas
        e = validar_clausulas(tipo, dados)
        if e:
            res[len(tipo.etapas) - 1] = e
    if not res and tipo.regra_final:
        e = tipo.regra_final(dados)
        if e:
            res[len(tipo.etapas) - 1] = e
    return res


def preencher_modelo(modelo: str, dados: dict) -> str:
    class D(dict):
        def __missing__(self, k):
            return "________"
    fmt = {}
    for k, val in dados.items():
        if isinstance(val, str) and v.ler_data(val) and len(val) == 10 and val[4] == "-":
            fmt[k] = v.data_br(val)
        else:
            fmt[k] = val
    return modelo.format_map(D(fmt))


# ---------------------------------------------------------------- blocos reutilizáveis

def campos_pf(prefixo: str, papel: str, completo: bool = True, obrigatorio: bool = True) -> list[Campo]:
    cs = [
        Campo(f"{prefixo}_nome", f"Nome completo do(a) {papel}", obrigatorio=obrigatorio, largura="inteira"),
        Campo(f"{prefixo}_cpf", f"CPF do(a) {papel}", "cpf", obrigatorio=obrigatorio, pessoal=True),
    ]
    if completo:
        cs += [
            Campo(f"{prefixo}_rg", "Documento de identidade (nº e órgão)", obrigatorio=obrigatorio, pessoal=True),
            Campo(f"{prefixo}_nacionalidade", "Nacionalidade", obrigatorio=obrigatorio, largura="terco"),
            Campo(f"{prefixo}_estado_civil", "Estado civil", "opcoes", obrigatorio=obrigatorio, largura="terco",
                  opcoes=["Solteiro(a)", "Casado(a)", "União estável", "Divorciado(a)", "Separado(a) judicialmente", "Viúvo(a)"]),
            Campo(f"{prefixo}_profissao", "Profissão", obrigatorio=obrigatorio, largura="terco"),
            Campo(f"{prefixo}_regime", "Regime de bens", "opcoes", obrigatorio=True,
                  opcoes=["Comunhão parcial", "Comunhão universal", "Separação convencional", "Separação obrigatória", "Participação final nos aquestos"],
                  quando=(f"{prefixo}_estado_civil", ("Casado(a)", "União estável")), ajuda="Quando casado(a) ou em união estável"),
            Campo(f"{prefixo}_conjuge", "Nome e CPF do cônjuge/companheiro(a)", obrigatorio=True, largura="inteira",
                  quando=(f"{prefixo}_estado_civil", ("Casado(a)", "União estável")), pessoal=True),
            Campo(f"{prefixo}_endereco", "Endereço completo", obrigatorio=obrigatorio, largura="inteira", pessoal=True),
        ]
    return cs


def requisitos_identificacao(prefixo: str, papel: str) -> list[Requisito]:
    return [
        Requisito(f"{prefixo}_doc", f"Documento oficial de identificação do(a) {papel} conferido no original",
                  "Prov. CNJ 149/2023 (CNN), regras de identificação das partes; CN Extrajudicial TJRN"),
        Requisito(f"{prefixo}_capacidade", f"Capacidade civil e legitimação do(a) {papel} verificadas",
                  "Código Civil, arts. 3º a 5º e 104"),
    ]


def regra_data_nao_futura(campo: str, rotulo: str):
    def r(d: dict) -> list[str]:
        x = v.ler_data(d.get(campo, ""))
        return [f"{rotulo} não pode ser futura"] if x and x > date.today() else []
    return r


SIM_NAO = ["Sim", "Não"]
MOTIVOS_GERAIS = [1, 2, 4, 8]  # órgão público, justiça gratuita, erro do cartório, outros autorizados pela CGJ (Tabela 10 do manual SIEX)
ORIGENS = {"Balcão": 1, "Site": 2, "Central eletrônica": 3, "Distribuidor": 4}


def S(servico: str, base: int | None = None, quantidade: int = 1, status: int | None = None, rotulo: str = "", variante: str = "",
      isento: int | None = None, extra: dict | None = None, ref_primeiro: bool = False) -> dict:
    """Um serviço da tabela de custas do TJRN para o ato (um selo por serviço, manual SIEX 2.7)."""
    return {"servico": servico, "base": base, "quantidade": max(1, int(quantidade or 1)), "status": status, "rotulo": rotulo,
            "variante": variante, "isento": isento, "extra": extra or {}, "ref_primeiro": ref_primeiro}


def centavos(d: dict, campo: str) -> int | None:
    """Valor monetário do campo em centavos (ou None)."""
    val = (d.get(campo) or "").strip()
    if not val:
        return None
    try:
        return v.para_centavos(val)
    except ValueError:
        return None


def inteiro(d: dict, campo: str, padrao: int = 1) -> int:
    try:
        return max(0, int(str(d.get(campo) or "").strip() or padrao))
    except ValueError:
        return padrao


def medida(d: dict, campo: str) -> int | None:
    """Medidas da tabela (m², ha, folhas, anos) ficam em centésimos, como na faixa da tabela."""
    val = (d.get(campo) or "").strip().replace(".", "").replace(",", ".")
    if not val:
        return None
    try:
        return int(round(float(val) * 100))
    except ValueError:
        return None


def maior(*valores: int | None) -> int | None:
    vs = [x for x in valores if x is not None]
    return max(vs) if vs else None
