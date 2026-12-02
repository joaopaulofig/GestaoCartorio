"""Balcão de firmas e autenticações (Tabelionato de Notas).

Atos praticados no atendimento de balcão, sem passo a passo: o próprio balcão colhe os dados
(cartão de autógrafo, partes, termo de comparecimento e digitalização) e cria o ato já conferido.

- Semelhança: 2200569, um selo para até 2 firmas (manual SIEX 2.7, tag <quantidade>).
- Autenticidade: 2200569 + 2200576 (termo de comparecimento), cada um com o seu selo (CN TJRN, art. 565).
- Transferência de veículo (ATPV-e): 2200577 + 2200576 (CN TJRN, art. 571, §3º, incluído pelo Prov. 08/2025-CGJ).
- Autenticação: 2200570 a 2200574, um selo por documento (a quantidade é o nº de faces do documento).
- Abertura do cartão de autógrafo: 2200568 (registro de firma; CN TJRN, art. 566).
"""
from __future__ import annotations

from .base import S, TipoAto, inteiro

CN_RN = "CN Extrajudicial TJRN (Prov. CGJ 156/2016)"

ESPECIES = {
    "semelhanca": "Reconhecimento de firma por semelhança",
    "autenticidade": "Reconhecimento de firma por autenticidade",
    "veiculo": "Reconhecimento por autenticidade – transferência de veículo (ATPV-e)",
}
ESPECIES_COM_TERMO = ("autenticidade", "veiculo")
MAX_PARTES_POR_SELO = 2

ESPECIES_AUTENTICACAO = {
    "Cópia de documento físico": "2200570",
    "Cópia de documento com assinatura eletrônica": "2200572",
    "Cópia expedida em meio digital": "2200573",
    "Cópias eletrônicas impressas": "2200574",
}


def _n(d: dict) -> int:
    return max(1, min(MAX_PARTES_POR_SELO, inteiro(d, "quantidade")))


def _servicos_autenticacao(d: dict) -> list[dict]:
    codigo = ESPECIES_AUTENTICACAO.get(d.get("especie_aut", ""), "2200570")
    faces = max(1, inteiro(d, "faces"))
    return [S(codigo, quantidade=faces, rotulo=f"Autenticação {i + 1} de {inteiro(d, 'quantidade')}" + (f" ({faces} faces)" if faces > 1 else ""))
            for i in range(max(1, inteiro(d, "quantidade")))]


ficha = TipoAto(
    codigo="BAL-FICHA", atribuicao="notas", nome="Abertura de cartão de autógrafo (registro de firma)",
    descricao="Cartão de assinaturas aberto no balcão, com os elementos do art. 566 do CN TJRN.",
    fundamento=f"{CN_RN}, arts. 565 a 567; Tabela TJRN 2200568", etapas=[],
    emolumento="2200568", partes=("partes_docs",),
    servicos=lambda d: [S("2200568", rotulo=f"Registro de firma – cartão nº {d.get('cartao_numero', '')}")],
    objeto="Registro de firma – Nome: {nomes}",
    titulo_documento="Cartão de autógrafo",
)

semelhanca = TipoAto(
    codigo="BAL-RF-SEM", atribuicao="notas", nome="Reconhecimento de firma por semelhança",
    descricao="Confronto da assinatura com o cartão de autógrafo arquivado.",
    fundamento=f"{CN_RN}, arts. 561 a 563 e 569; Tabela TJRN 2200569", etapas=[],
    emolumento="2200569", partes=("partes_docs",),
    servicos=lambda d: [S("2200569", quantidade=_n(d), rotulo="Reconhecimento de firma por semelhança")],
    objeto="Reconhecimento de firma por semelhança – Nome reconhecido: {nomes}",
    titulo_documento="Reconhecimento de firma",
)

autenticidade = TipoAto(
    codigo="BAL-RF-AUT", atribuicao="notas", nome="Reconhecimento de firma por autenticidade",
    descricao="Assinatura lançada na presença do tabelião ou escrevente, com termo de comparecimento.",
    fundamento=f"{CN_RN}, arts. 561, 565 e 568; Tabela TJRN 2200569 e 2200576", etapas=[],
    emolumento="2200569", partes=("partes_docs",),
    servicos=lambda d: [S("2200569", quantidade=_n(d), rotulo="Reconhecimento de firma por autenticidade"),
                        S("2200576", quantidade=_n(d), rotulo="Termo de comparecimento (livro de firma autêntica)")],
    objeto="Reconhecimento de firma por autenticidade – Nome reconhecido: {nomes}",
    titulo_documento="Reconhecimento de firma",
)

veiculo = TipoAto(
    codigo="BAL-RF-VEI", atribuicao="notas", nome="Reconhecimento por autenticidade – transferência de veículo (ATPV-e)",
    descricao="Firma do transmitente/adquirente na autorização de transferência do veículo, com termo de comparecimento.",
    fundamento=(f"{CN_RN}, art. 571 e §§ (Prov. 08/2025-CGJ); Resolução CONTRAN 809/2020; Lei Estadual 11.038/2021, art. 52; "
                "Tabela TJRN 2200577 e 2200576"), etapas=[],
    emolumento="2200577", partes=("partes_docs",),
    servicos=lambda d: [S("2200577", quantidade=_n(d), rotulo="Reconhecimento de firma para transferência de veículo"),
                        S("2200576", quantidade=_n(d), rotulo="Termo de comparecimento (livro de firma autêntica)")],
    objeto="Reconhecimento de firma para transferência de veículo – Nome reconhecido: {nomes}; placa {placa}",
    titulo_documento="Reconhecimento de firma – veículo",
)

autenticacao = TipoAto(
    codigo="BAL-AUT", atribuicao="notas", nome="Autenticação de cópia",
    descricao="Cópias conferidas com o original, emitidas sem o nome do requerente.",
    fundamento=f"{CN_RN}, arts. 583 a 593; Prov. CGJ 187/2019, art. 4º, §2º; Tabela TJRN 2200570 a 2200574", etapas=[],
    emolumento="2200570", servicos=_servicos_autenticacao,
    objeto="Autenticação de cópia",
    titulo_documento="Autenticação",
)

TIPOS = [ficha, semelhanca, autenticidade, veiculo, autenticacao]
TIPO_POR_ESPECIE = {"semelhanca": semelhanca, "autenticidade": autenticidade, "veiculo": veiculo}
