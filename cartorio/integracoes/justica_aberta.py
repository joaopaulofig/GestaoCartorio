"""Justiça Aberta (CNJ): cadastro da serventia, consulta pública pelo CNS e apoio aos envios periódicos.

O que se sabe da plataforma (pesquisa de 04/12/2026, nova versão operada pelo ONSERP desde março/2026):

* Portal público: https://justicaaberta.cnj.jus.br/ ("Produtividades e localização de Serventias
  Extrajudiciais"), busca pelo **CNS do cartório** ou por UF + município. A lista mostra CNS,
  "Denominação e localização" e "Situação jurídica da delegação".
* O portal é uma aplicação Vue que conversa com a API https://justicaabertaapi.cnj.jus.br/api. As rotas de
  leitura pública usadas pelo portal são ``GET /serventias/extrajudiciais/procura/{cns}`` e
  ``POST /serventias/extrajudiciais/search``. **Não há API documentada nem credencial para sistemas de
  terceiros**; todas as rotas de gravação (dados cadastrais, responsável, substitutos, horários, dados
  complementares, arrecadações praticadas/declaradas, arrecadações do interino) exigem login do
  delegatário/interino no portal (gov.br/SSO). Por isso o sistema **não envia nada** ao Justiça Aberta:
  ele prepara os dados no mesmo formato e o responsável os lança no portal.
* Prov. CNJ 218/2026 (13/03/2026, altera o CNN/CN-CNJ-Extra): informações gerais atualizadas
  **mensalmente, até o dia 15** do mês seguinte; produtividade e arrecadação **semestrais, até o 10º dia
  útil de janeiro e de julho**; unidades interligadas sempre atualizadas.

A consulta pelo CNS é tentada só quando a rede permite (modo de integrações diferente de "simulado"); se
falhar, o cadastro é feito à mão e marcado como conferido com o portal pelo responsável.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from datetime import date

API = "https://justicaabertaapi.cnj.jus.br/api"
PORTAL = "https://justicaaberta.cnj.jus.br/"

# Tipos de atribuição como o Justiça Aberta os nomeia, ligados às atribuições do sistema.
ATRIBUICOES_JA = {
    "notas": "Tabelionato de Notas",
    "ri": "Registro de Imóveis",
    "rcpn": "Registro Civil das Pessoas Naturais",
    "protesto": "Tabelionato de Protesto de Títulos",
    "rtd": "Registro de Títulos e Documentos",
    "rcpj": "Registro Civil das Pessoas Jurídicas",
}

# Situação jurídica do responsável pela delegação (valores do portal).
SITUACOES_RESPONSAVEL = {
    "titular": "Titular (delegatário concursado)",
    "interino": "Interino (serventia vaga)",
    "interventor": "Interventor",
}
SITUACOES_SERVENTIA = {"provida": "Provida", "vaga": "Vaga", "extinta": "Extinta", "inativa": "Inativa"}

# Campos do cadastro, na ordem das abas do Justiça Aberta. (coluna, rótulo, obrigatório para o JA)
CAMPOS = [
    ("cns", "CNS", True),
    ("nome", "Denominação", True),
    ("ja_denominacao_padrao", "Denominação padrão (CNJ)", False),
    ("cnpj", "CNPJ", True),
    ("ja_situacao_serventia", "Situação jurídica da serventia", True),
    ("ja_data_instalacao", "Data de instalação/criação", False),
    ("cep", "CEP", True),
    ("endereco", "Endereço (logradouro e número)", True),
    ("bairro", "Bairro", True),
    ("municipio", "Município", True),
    ("uf", "UF", True),
    ("comarca", "Comarca", True),
    ("distrito", "Distrito/subdistrito", False),
    ("telefone", "Telefone", True),
    ("email", "E-mail", True),
    ("site", "Site", False),
    ("horario_funcionamento", "Horário de funcionamento", True),
    ("oficial", "Responsável pela serventia", True),
    ("oficial_cpf", "CPF do responsável", True),
    ("ja_situacao_responsavel", "Situação do responsável", True),
    ("oficial_ato", "Ato de delegação/designação", False),
    ("oficial_inicio", "Início do exercício", False),
    ("ja_unidade_interligada", "Participa de Unidade Interligada", False),
]
COLUNAS = {c for c, _, _ in CAMPOS} | {"ja_conferido_em", "ja_conferido_por", "ja_ultima_consulta"}


def so_digitos(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def formatar_cns(s: str) -> str:
    d = so_digitos(s)
    return f"{d[:2]}.{d[2:5]}-{d[5]}" if len(d) == 6 else (s or "")


def pendencias(serv, substitutos: list | None = None) -> list[str]:
    """Campos obrigatórios do Justiça Aberta que faltam no cadastro."""
    falta = [rot for col, rot, obrig in CAMPOS if obrig and not str(serv[col] if col in serv.keys() else "").strip()]
    if serv["cns"] and len(so_digitos(serv["cns"])) != 6:
        falta.append("CNS com 6 dígitos")
    if not serv["atribuicoes"]:
        falta.append("Tipos de atribuição")
    return falta


# ----------------------------------------------------------------------------- consulta pública pelo CNS

def _http(url: str, timeout: int = 15):
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "sistema-cartorario"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (URL fixa do CNJ)
            return r.status, r.read()
    except urllib.error.HTTPError as e:  # 401/403/5xx: devolve o código para a mensagem certa
        return e.code, b""


def _achar(d: dict, *chaves):
    """Procura a primeira chave presente, inclusive em sub-objetos (o JSON do portal não é documentado)."""
    for k in chaves:
        if isinstance(d, dict) and d.get(k) not in (None, ""):
            return d[k]
    for v in (d.values() if isinstance(d, dict) else []):
        if isinstance(v, dict):
            r = _achar(v, *chaves)
            if r not in (None, ""):
                return r
    return ""


def mapear_resposta(dados) -> dict:
    """Converte o JSON público do Justiça Aberta nos campos do sistema. Tolerante a variações de nome."""
    if isinstance(dados, dict) and isinstance(dados.get("data"), (list, dict)):
        dados = dados["data"]
    if isinstance(dados, list):
        dados = dados[0] if dados else {}
    if not isinstance(dados, dict):
        return {}
    cidade = dados.get("cidade") if isinstance(dados.get("cidade"), dict) else {}
    r = {
        "cns": formatar_cns(str(_achar(dados, "cns", "CNS"))),
        "nome": _achar(dados, "denominacao", "denominacao_padrao", "nome"),
        "ja_denominacao_padrao": _achar(dados, "denominacao_padrao"),
        "cnpj": _achar(dados, "cnpj"),
        "cep": _achar(dados, "cep"),
        "endereco": _achar(dados, "endereco", "logradouro"),
        "bairro": _achar(dados, "bairro"),
        "municipio": cidade.get("nome") or _achar(dados, "cidade_nome", "municipio"),
        "uf": cidade.get("uf") or _achar(dados, "uf"),
        "comarca": _achar(dados, "comarca", "comarca_nome"),
        "telefone": _achar(dados, "telefone"),
        "email": _achar(dados, "email"),
        "site": _achar(dados, "site"),
        "ja_situacao_serventia": str(_achar(dados, "situacao_juridica_da_delegacao", "situacao_juridica_tipo", "situacao")).lower(),
        "oficial": _achar(dados, "nome_responsavel", "responsavel_nome"),
    }
    return {k: str(v).strip() for k, v in r.items() if v not in (None, "")}


def consultar_cns(cns: str, transporte=None) -> tuple[bool, dict | str]:
    """Consulta a ficha pública da serventia. Devolve (True, campos) ou (False, motivo)."""
    d = so_digitos(cns)
    if len(d) != 6:
        return False, "CNS inválido: use 6 dígitos (00.000-0)."
    transporte = transporte or _http
    try:
        status, corpo = transporte(f"{API}/serventias/extrajudiciais/procura/{d}?currentId=0")
    except Exception as e:  # rede bloqueada, DNS, TLS, tempo esgotado
        return False, f"Não foi possível consultar o Justiça Aberta ({type(e).__name__}). Preencha à mão e confira no portal."
    if status != 200:
        if status in (401, 403):
            return False, f"O Justiça Aberta exige login para consultar (HTTP {status}). Abra o portal, copie a ficha e use \"Importar JSON\", ou preencha à mão."
        return False, f"O Justiça Aberta respondeu HTTP {status}. Preencha à mão e confira no portal."
    try:
        campos = mapear_resposta(json.loads(corpo.decode("utf-8")))
    except (ValueError, UnicodeDecodeError):
        return False, "Resposta do Justiça Aberta em formato inesperado. Preencha à mão e confira no portal."
    if not campos.get("nome"):
        return False, "Nenhuma serventia encontrada com esse CNS no Justiça Aberta."
    return True, campos


def importar_json(texto: str) -> dict:
    """Importa o JSON copiado da ficha do portal (alternativa quando a rede do cartório bloqueia a consulta)."""
    return mapear_resposta(json.loads(texto))


# ----------------------------------------------------------------------------- envios periódicos

def _decimo_dia_util(ano: int, mes: int, extras=None) -> date:
    from .. import validacao as v
    d, n = date(ano, mes, 1), 0
    while True:
        if v.dia_util(d, extras):
            n += 1
            if n == 10:
                return d
        d = date.fromordinal(d.toordinal() + 1)


def semestre_de(d: date) -> tuple[int, int]:
    return d.year, 1 if d.month <= 6 else 2


def periodo(ano: int, sem: int) -> tuple[str, str]:
    return (f"{ano}-01-01", f"{ano}-06-30") if sem == 1 else (f"{ano}-07-01", f"{ano}-12-31")


def prazo_semestral(ano: int, sem: int, extras=None) -> date:
    """Produtividade/arrecadação do semestre: até o 10º dia útil de julho (1º sem.) ou de janeiro seguinte (2º sem.)."""
    return _decimo_dia_util(ano, 7, extras) if sem == 1 else _decimo_dia_util(ano + 1, 1, extras)


def prazo_mensal(hoje: date) -> date:
    """Informações gerais do mês anterior: até o dia 15 do mês corrente."""
    return date(hoje.year, hoje.month, 15)


def produtividade(con, ano: int, sem: int) -> dict:
    """Quantidade de atos e arrecadação (emolumentos brutos, em centavos) por atribuição no semestre."""
    ini, fim = periodo(ano, sem)
    linhas = con.execute(
        "SELECT atribuicao, COUNT(*) AS qtd, SUM(CASE WHEN gratuito = 1 THEN 1 ELSE 0 END) AS gratuitos, COALESCE(SUM(valor_total), 0) AS valor"
        " FROM atos WHERE concluido_em IS NOT NULL AND situacao <> 'cancelado' AND substr(concluido_em, 1, 10) BETWEEN ? AND ?"
        " GROUP BY atribuicao", (ini, fim)).fetchall()
    por = {r["atribuicao"]: {"atos": r["qtd"], "gratuitos": r["gratuitos"], "valor": r["valor"]} for r in linhas}
    itens = [{"atribuicao": k, "nome": ATRIBUICOES_JA[k], **por.get(k, {"atos": 0, "gratuitos": 0, "valor": 0})} for k in ATRIBUICOES_JA]
    return {"ano": ano, "semestre": sem, "inicio": ini, "fim": fim, "itens": itens,
            "total_atos": sum(i["atos"] for i in itens), "total_valor": sum(i["valor"] for i in itens)}
