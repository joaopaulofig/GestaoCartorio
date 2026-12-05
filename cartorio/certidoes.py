"""Módulo de certidões de todas as especialidades: obrigações (prazos legais), conferência antes da emissão e modelos de emissão.

Capítulo 17 da documentação (docs/certidoes.md). Cada tipo de ato *-CERT do catálogo tem:
- espécies, cada uma com prazo legal, fundamento, buscas obrigatórias e modelo do texto da certidão;
- um check-list de conferência (entra no guia de exame de cartorio/qualificacao.py e bloqueia a emissão até tudo marcado);
- um prazo no painel de prazos, contado do pedido/pagamento conforme a espécie.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from . import validacao as v

LRP = "Lei 6.015/1973"
CN = "CN CGJ/RN (Prov. 156/2016)"
CNN = "CNN (Prov. CNJ 149/2023)"
L_PROT = "Lei 9.492/1997"

TIPOS_CERTIDAO = ("RI-CERT", "NOT-CERT", "RCPN-CERT", "PROT-CERT", "RTD-CERT", "RCPJ-CERT")


@dataclass
class Especie:
    nome: str
    prazo: int  # quantidade
    unidade: str  # "horas" ou "dias_uteis"
    fundamento: str
    modelo: str
    buscas: list[str] = field(default_factory=list)
    eletronica: str = ""  # central pela qual a certidão eletrônica é pedida/entregue

    def regra(self) -> str:
        return f"{self.prazo} hora(s) do pagamento" if self.unidade == "horas" else f"{self.prazo} dia(s) útil(eis)"


RODAPE = ("\n\nO referido é verdade e dou fé. {cidade_data}"
          "\nCertidão eletrônica assinada com certificado ICP-Brasil e QR Code de verificação; impressa pelo usuário vale como original "
          "(LRP art. 19, §§ 5º e 7º).")

# ------------------------------------------------------------------ Registro de Imóveis (LRP art. 19, §§ 9º a 12)

RI_INTEIRO_TEOR = Especie(
    "Inteiro teor / ônus reais da matrícula", 5, "dias_uteis",
    f"{LRP}, art. 19, §§ 1º, 10, I e III, e 11 (4 horas se eletrônica, no expediente, com o nº da matrícula)",
    "CERTIFICO, a pedido de {requerente}, que a presente é reprodução fiel e integral da MATRÍCULA nº {matricula} do Livro 2 – Registro Geral "
    "desta serventia, compreendendo todos os registros e averbações até esta data.\n{conteudo}\n"
    "Nos termos do art. 19, § 11, da Lei 6.015/1973, esta certidão de inteiro teor comprova a propriedade e os direitos, ônus reais e restrições "
    "sobre o imóvel. Títulos prenotados e pendentes de registro: {prenotacoes}.",
    ["Matrícula informada e ativa (se encerrada, indicar a matrícula ou transcrição de destino)", "Protocolo (Livro 1): títulos prenotados pendentes",
     "Indisponibilidades (CNIB) averbadas ou recebidas e não averbadas"],
    "ONR/SAEC")
RI_SITUACAO = Especie(
    "Situação jurídica atualizada do imóvel", 1, "dias_uteis", f"{LRP}, art. 19, §§ 9º e 10, II",
    "CERTIFICO, a pedido de {requerente}, a SITUAÇÃO JURÍDICA ATUALIZADA do imóvel objeto da matrícula nº {matricula}:\n"
    "Descrição: {descricao_imovel}\nContribuinte/inscrição: {contribuinte}\nProprietário(s): {proprietarios}\n"
    "Direitos, ônus e restrições vigentes (judiciais e administrativas): {conteudo}\nTítulos prenotados pendentes: {prenotacoes}.",
    ["Descrição vigente do imóvel", "Proprietários atuais e frações", "Ônus, direitos e restrições vigentes (inclui CNIB e ações)",
     "Protocolo: títulos prenotados pendentes"], "ONR/SAEC")
RI_NEGATIVA = Especie(
    "Negativa", 5, "dias_uteis", f"{LRP}, arts. 19 e 21, e art. 19, §10, III",
    "CERTIFICO, a pedido de {requerente}, que, revendo os Indicadores Real (Livro 4) e Pessoal (Livro 5) e as transcrições desta serventia, "
    "NADA CONSTA em nome de/relativo a {objeto_busca}, no período pesquisado: {periodo}.",
    ["Indicador Real (Livro 4)", "Indicador Pessoal (Livro 5) por nome e CPF/CNPJ", "Transcrições do acervo anterior à matrícula"], "ONR/SAEC")
RI_VINTENARIA = Especie(
    "Vintenária e ônus reais", 5, "dias_uteis", f"{LRP}, art. 19, §10, III; Tabela TJRN 2601582/2601583",
    "CERTIFICO, a pedido de {requerente}, a cadeia dominial do imóvel da matrícula nº {matricula} nos últimos 20 (vinte) anos, "
    "com as transcrições e matrículas de origem e os ônus reais registrados:\n{conteudo}",
    ["Matrícula atual", "Matrículas e transcrições anteriores até completar 20 anos", "Ônus reais em cada elo da cadeia"], "ONR/SAEC")
RI_AUXILIAR = Especie(
    "Inteiro teor de escritura ou contrato arquivado", 5, "dias_uteis", f"{LRP}, art. 19, §10, I e III (Livro 3 – Auxiliar)",
    "CERTIFICO, a pedido de {requerente}, que a presente reproduz integralmente o documento arquivado/registrado no Livro 3 – Registro Auxiliar "
    "sob o nº {matricula}:\n{conteudo}",
    ["Registro no Livro 3 localizado", "Averbações posteriores"], "ONR/SAEC")
RI_AV = Especie(
    "Certidão de averbação ou cancelamento", 5, "dias_uteis", f"{LRP}, art. 19, §10, III",
    "CERTIFICO, a pedido de {requerente}, que à margem/no corpo da matrícula nº {matricula} consta a averbação: {conteudo}",
    ["Averbação localizada na matrícula"], "ONR/SAEC")

ESPECIES: dict[str, dict[str, Especie]] = {
    "RI-CERT": {
        "Inteiro teor / ônus reais da matrícula": RI_INTEIRO_TEOR,
        "Situação jurídica atualizada do imóvel": RI_SITUACAO,
        "Negativa": RI_NEGATIVA,
        "De averbação de construção (exceto a 1ª)": RI_AV,
        "De cancelamento de ônus reais (exceto a 1ª)": RI_AV,
        "Vintenária e ônus reais": RI_VINTENARIA,
        "Inteiro teor de escritura ou contrato arquivado": RI_AUXILIAR,
    },
}

# ------------------------------------------------------------------ Notas

_NOT_FUND = f"{LRP}, art. 19 (aplicação subsidiária – PEN-29); Lei 8.935/1994, arts. 6º, III, e 7º; {CN}, art. 543"
ESPECIES["NOT-CERT"] = {
    "Certidão em inteiro teor / segundo traslado de escritura": Especie(
        "Inteiro teor / 2º traslado", 5, "dias_uteis", _NOT_FUND,
        "CERTIFICO, a pedido de {requerente}, que a presente é reprodução integral (segundo traslado) da escritura de {natureza}, "
        "lavrada no Livro {livro_ref}, folha {folha_ref}, deste Tabelionato, com as anotações à margem: {anotacoes}.\n{conteudo}",
        ["Ato localizado no livro e índice", "Anotações marginais (retificação, rerratificação, revogação, sem efeito)"], "CENSEC"),
    "Certidão resumida de escritura ou contrato": Especie(
        "Resumida (breve relato)", 5, "dias_uteis", _NOT_FUND,
        "CERTIFICO, a pedido de {requerente}, em breve relato, que no Livro {livro_ref}, folha {folha_ref}, deste Tabelionato consta escritura de "
        "{natureza}, tendo como partes {partes_ato} e como objeto {conteudo}. Anotações: {anotacoes}.",
        ["Ato localizado", "Anotações marginais"], "CENSEC"),
    "Certidão de procuração (segundo traslado)": Especie(
        "Procuração (2º traslado)", 5, "dias_uteis", f"{_NOT_FUND}; CC arts. 682 a 691",
        "CERTIFICO, a pedido de {requerente}, que a presente reproduz a procuração lavrada no Livro {livro_ref}, folha {folha_ref}, "
        "e que, até esta data, NÃO CONSTA anotação de revogação, renúncia ou substabelecimento sem reserva, salvo: {anotacoes}.\n{conteudo}",
        ["Ato localizado", "Revogação, renúncia ou substabelecimento anotados (inclui consulta à CENSEC/CEP)"], "CENSEC"),
    "Certidão eletrônica": Especie(
        "Eletrônica (e-Notariado)", 5, "dias_uteis", f"{_NOT_FUND}; {CNN}, arts. 284 e seguintes (e-Notariado)",
        "CERTIFICO, em meio eletrônico, a pedido de {requerente}, o ato de {natureza} do Livro {livro_ref}, folha {folha_ref}.\n{conteudo}",
        ["Ato localizado", "Assinatura digital do tabelião/substituto (ICP-Brasil ou e-Notariado)"], "e-Notariado"),
}

# ------------------------------------------------------------------ Registro Civil

_RC_FUND = f"{LRP}, arts. 19, §§ 2º a 4º, 21 e 45; {CNN} (modelos padronizados com matrícula e QR Code; Prov. CNJ 182/2024 – a confirmar)"
ESPECIES["RCPN-CERT"] = {
    "Breve relato": Especie(
        "Breve relato (modelo padronizado)", 5, "dias_uteis", _RC_FUND,
        "CERTIDÃO DE {especie_maiusc} – Matrícula {matricula_rc}\n{conteudo}\n"
        "Averbações/anotações: {anotacoes}.\nData do assento: {data_assento}.",
        ["Assento localizado (livro, folha, termo e matrícula de 32 dígitos)", "Averbações e anotações à margem", "Dados sigilosos fora do breve relato"],
        "CRC"),
    "Inteiro teor": Especie(
        "Inteiro teor (verbo ad verbum)", 5, "dias_uteis", f"{_RC_FUND}; Tabela TJRN 2300109",
        "CERTIFICO, a pedido de {requerente}, que a presente é reprodução integral do termo de {especie} – Matrícula {matricula_rc}, "
        "com todas as averbações e anotações:\n{conteudo}",
        ["Assento localizado", "Legitimidade do requerente para dados sigilosos (registrado, procurador ou ordem judicial)"], "CRC"),
    "Negativa": Especie(
        "Negativa", 5, "dias_uteis", f"{LRP}, art. 19; Tabela TJRN 2300113",
        "CERTIFICO, a pedido de {requerente}, que, revendo os livros e índices de {especie} desta serventia, NADA CONSTA em nome de "
        "{objeto_busca}, no período pesquisado: {periodo}.",
        ["Índices do livro da espécie no período informado"], "CRC"),
}

# ------------------------------------------------------------------ Protesto (Lei 9.492/1997, arts. 27 a 31)

_PROT_FUND = f"{L_PROT}, arts. 27 a 31 (5 dias úteis; 5 anos; cancelados excluídos); {CN}, arts. 641 a 648"
ESPECIES["PROT-CERT"] = {
    "Negativa": Especie(
        "Negativa", 5, "dias_uteis", _PROT_FUND,
        "CERTIFICO que, revendo os livros e arquivos deste Tabelionato nos últimos 5 (cinco) anos, NÃO CONSTA protesto em nome de {pesquisado} "
        "({pesquisado_doc}), excluídos os protestos cancelados.", ["Índice por CPF/CNPJ dos últimos 5 anos", "Cancelamentos excluídos"], "CENPROT"),
    "Positiva": Especie(
        "Positiva", 5, "dias_uteis", _PROT_FUND,
        "CERTIFICO que, revendo os livros e arquivos deste Tabelionato nos últimos 5 (cinco) anos, CONSTA(M) em nome de {pesquisado} "
        "({pesquisado_doc}) o(s) seguinte(s) protesto(s) não cancelado(s):\n{detalhes}",
        ["Índice por CPF/CNPJ dos últimos 5 anos", "Cancelamentos excluídos", "Para cada título: espécie, valor, apresentante, data do protesto"],
        "CENPROT"),
}

# ------------------------------------------------------------------ RTD e RCPJ

ESPECIES["RTD-CERT"] = {
    "Inteiro teor": Especie("Inteiro teor", 5, "dias_uteis", f"{LRP}, arts. 19 e 161",
                            "CERTIFICO, a pedido de {requerente}, que a presente reproduz integralmente o documento registrado sob o nº {registro_ref} "
                            "deste Registro de Títulos e Documentos, com averbações: {anotacoes}.\n{conteudo}",
                            ["Registro localizado no Livro B/C", "Averbações e cancelamentos"], "ONRTDPJ"),
    "Positiva (breve relato)": Especie("Breve relato", 5, "dias_uteis", f"{LRP}, art. 19",
                                       "CERTIFICO, a pedido de {requerente}, em breve relato, que sob o nº {registro_ref} consta registrado: {conteudo}.",
                                       ["Registro localizado", "Averbações e cancelamentos"], "ONRTDPJ"),
    "Negativa": Especie("Negativa", 5, "dias_uteis", f"{LRP}, art. 19",
                        "CERTIFICO, a pedido de {requerente}, que, revendo os indicadores deste Registro de Títulos e Documentos, NADA CONSTA "
                        "em nome de {objeto_busca}, no período: {periodo}.", ["Indicador pessoal (Livro D) no período"], "ONRTDPJ"),
}
ESPECIES["RCPJ-CERT"] = {
    "Inteiro teor": Especie("Inteiro teor", 5, "dias_uteis", f"{LRP}, arts. 19 e 114 a 121",
                            "CERTIFICO, a pedido de {requerente}, a íntegra do registro nº {registro_ref} e das averbações da pessoa jurídica:\n{conteudo}",
                            ["Registro localizado no Livro A", "Todas as averbações (alterações estatutárias, atas de eleição)"], "ONRTDPJ"),
    "Positiva": Especie("Breve relato", 5, "dias_uteis", f"{LRP}, art. 19",
                        "CERTIFICO, a pedido de {requerente}, que sob o nº {registro_ref} está registrada a pessoa jurídica: {conteudo}. "
                        "Última averbação: {anotacoes}.", ["Registro localizado", "Última composição da diretoria averbada"], "ONRTDPJ"),
    "Negativa": Especie("Negativa", 5, "dias_uteis", f"{LRP}, art. 19",
                        "CERTIFICO, a pedido de {requerente}, que NADA CONSTA registrado em nome de {objeto_busca} neste Registro Civil de "
                        "Pessoas Jurídicas, no período de {periodo_anos} ano(s).", ["Índice de denominações no período cobrado"], "ONRTDPJ"),
}

CAMPO_ESPECIE = {"RI-CERT": "tipo_certidao", "NOT-CERT": "tipo_certidao", "RCPN-CERT": "tipo", "PROT-CERT": "resultado",
                 "RTD-CERT": "tipo", "RCPJ-CERT": "tipo"}


def especie(tipo: str, dados: dict) -> Especie | None:
    tab = ESPECIES.get(tipo)
    if not tab:
        return None
    return tab.get(dados.get(CAMPO_ESPECIE[tipo], "")) or next(iter(tab.values()))


def eletronica_rapida(tipo: str, dados: dict) -> bool:
    """LRP art. 19, §10, I: inteiro teor eletrônico, pedido no expediente, com o número da matrícula informado → 4 horas."""
    return (tipo == "RI-CERT" and dados.get("tipo_certidao", RI_INTEIRO_TEOR.nome) in (RI_INTEIRO_TEOR.nome, RI_AUXILIAR.nome)
            and "eletr" in (dados.get("canal") or "").lower() and bool(str(dados.get("matricula") or "").strip()))


def prazo(tipo: str, dados: dict, inicio: date, extras: set[date]) -> tuple[date, str, str] | None:
    """(fim, regra, base legal) do prazo de expedição. Prazo em horas vence no próprio dia (o painel trabalha por data)."""
    e = especie(tipo, dados)
    if not e:
        return None
    if eletronica_rapida(tipo, dados):
        return inicio, "4 horas do pagamento (eletrônica com nº da matrícula)", f"{LRP}, art. 19, §10, I"
    fim = v.somar_dias_uteis(inicio, e.prazo, extras)
    return fim, e.regra(), e.fundamento


def modelo(tipo: str, dados: dict, padrao: str) -> str:
    e = especie(tipo, dados)
    if e:
        return e.modelo + RODAPE
    from .catalogo import minutas, tipo as tipo_ato
    return minutas.aplicar(padrao, tipo_ato(tipo), dados)


def preparar_dados(dados: dict, serv=None) -> dict:
    """Completa campos do modelo que não vêm do formulário."""
    d = dict(dados)
    d.setdefault("especie_maiusc", (d.get("especie") or "").upper())
    for k in ("conteudo", "anotacoes", "prenotacoes"):
        if not str(d.get(k) or "").strip():
            d[k] = "nenhuma" if k != "conteudo" else "(transcrever/anexar o conteúdo conferido)"
    d.setdefault("data_hoje", date.today().strftime("%d/%m/%Y"))
    d.setdefault("objeto_busca", d.get("requerente", ""))
    if serv is not None:
        cidade = serv["municipio"] if "municipio" in serv.keys() else ""
        d.setdefault("cidade_data", f"{cidade}/RN, {date.today().strftime('%d/%m/%Y')}.")
    return d
