"""Tabelionato de Protesto de Títulos."""
from __future__ import annotations

from datetime import date

from .. import validacao as v
from .base import Campo, Central, Etapa, Requisito, S, TipoAto, centavos, inteiro

L = "Lei 9.492/1997"
CN_RN = "CN Extrajudicial TJRN (Prov. CGJ 156/2016)"
CNN = "CNN (Prov. CNJ 149/2023), incl. Prov. CNJ 225/2026 (CENPROT e ordens judiciais)"
CENPROT = Central("CENPROT", "Atualização da CENPROT (protestos, cancelamentos e ordens judiciais)", "tempo real ou periodicidade da Central (Lei 9.492/1997, art. 41-A)")
APONT = "2100101-2100211"  # título apresentado para protesto, sustação ou desistência, pelo valor do título
# Tabelas 8 e 9 do manual SIEX 2.7
TIPO_INTIMACAO = {"Edital": 1, "Correio com AR": 2, "Pessoal / portador": 3, "Meio eletrônico": 3}
MOTIVO_CANCELAMENTO = {"Ordem judicial": 1, "Carta de anuência do credor": 2, "Título original": 3, "Pagamento pela CENPROT": 3}

TITULO = [
    Campo("especie", "Espécie do título", "opcoes", opcoes=["Duplicata mercantil", "Duplicata de serviço", "Nota promissória", "Cheque", "Letra de câmbio",
                                                          "CDA – Certidão de Dívida Ativa", "Contrato/confissão de dívida", "Sentença judicial", "Outro"]),
    Campo("numero_titulo", "Nº do título"),
    Campo("valor_titulo", "Valor (R$)", "dinheiro"),
    Campo("vencimento", "Vencimento", "data"),
    Campo("credor", "Credor / apresentante (nome)", largura="inteira"),
    Campo("credor_doc", "CPF/CNPJ do credor", "doc"),
    Campo("devedor_nome", "Devedor (nome)", largura="inteira"),
    Campo("devedor_doc", "CPF/CNPJ do devedor", "doc", pessoal=True),
    Campo("devedor_endereco", "Endereço do devedor", largura="inteira", pessoal=True),
]


def _regra_lavratura(d: dict) -> list[str]:
    erros = []
    prot = v.ler_data(d.get("data_protocolo", ""))
    if prot:
        limite = v.somar_dias_uteis(prot, 3)
        if date.today() <= limite:
            erros.append(f"O prazo de 3 dias úteis para pagamento (art. 12) só termina em {limite.strftime('%d/%m/%Y')}: aguarde para lavrar")
    if d.get("pago_ou_sustado") == "Sim":
        erros.append("Título pago, retirado ou sustado: o protesto não pode ser lavrado")
    return erros


protocolizacao = TipoAto(
    codigo="PROT-APONT", atribuicao="protesto", nome="Protocolização (apontamento) e intimação",
    descricao="Recepção do título, exame formal e expedição da intimação do devedor.",
    fundamento=(f"{L}, arts. 5º, 9º, 12, 14 e 15; {CN_RN}, arts. 594 a 621 (601 livro protocolo, 604 declarações do apresentante, "
                f"615-A e 615-B postergação, 616 a 621 intimação); Prov. CNJ 86/2019; {CNN}, arts. 257 e seguintes; Tabela TJRN 2100101 a 2100211"),
    emolumento=APONT, base_calculo="valor_titulo", livro="PROT-PROTOCOLO", partes=("devedor_doc",), credor="credor_doc", origem_siex="origem_titulo",
    servicos=lambda d: [S(APONT, centavos(d, "valor_titulo"), status=20, rotulo="Título apresentado para protesto (pelo valor do título)")]
                       + ([S("2100219", status=20, rotulo="Diligência além da condução")] if d.get("diligencia") == "Sim" else []),
    objeto="Apresentante: {credor}; credor: {credor}; espécie: {especie}; valor do título: R$ {valor_titulo}",
    siex_extra=lambda d: {"tipoDeIntimacaoDeProtesto": TIPO_INTIMACAO.get(d.get("forma_intimacao", ""), 3)},
    etapas=[
        Etapa("Título", "Exame apenas dos caracteres formais; não se investiga prescrição ou caducidade.", TITULO, [
            Requisito("formal", "Caracteres formais do título examinados", f"{L}, art. 9º"),
            Requisito("indicacao_duplicata", "Duplicata por indicação: declaração do apresentante de posse do comprovante de entrega", f"{L}, art. 8º, parágrafo único",
                      obrigatorio=False),
            Requisito("competencia", "Praça de pagamento / domicílio do devedor na competência territorial", f"{L}, art. 6º e art. 28"),
        ]),
        Etapa("Intimação", "", [
            Campo("data_protocolo", "Data da protocolização", "data"),
            Campo("forma_intimacao", "Forma de intimação", "opcoes", opcoes=["Pessoal / portador", "Correio com AR", "Meio eletrônico", "Edital"]),
            Campo("motivo_edital", "Motivo do edital", quando=("forma_intimacao", "Edital")),
            Campo("origem_titulo", "Origem do título", "opcoes", opcoes=["Balcão", "Central eletrônica", "Distribuidor"],
                  ajuda="Tag <origem> obrigatória no protesto (manual SIEX, Tabela 11)"),
            Campo("postergar", "Emolumentos postergados para o final?", "sim_nao",
                  ajuda="Prov. CNJ 86/2019 e CN TJRN, art. 615-B: o apresentante não adianta; quem paga é o devedor no pagamento/cancelamento "
                        "ou o apresentante na desistência. A hipossuficiência não gera gratuidade (art. 615-A)."),
            Campo("diligencia", "Houve diligência além da condução?", "sim_nao"),
        ], [
            Requisito("declaracoes", "Declarações do apresentante colhidas (endereço do devedor, origem da dívida, responsabilidade pelos dados)",
                      f"{CN_RN}, art. 604; {L}, art. 5º"),
            Requisito("intimacao_expedida", "Intimação expedida ao endereço fornecido pelo apresentante", f"{L}, art. 14; {CN_RN}, arts. 616 a 621"),
            Requisito("edital_hipotese", "Edital: devedor desconhecido, incerto, ignorado, fora da competência ou recusou a intimação", f"{L}, art. 15",
                      quando=("forma_intimacao", "Edital")),
        ]),
    ],
    titulo_documento="Intimação de protesto",
    documento=("INTIMAÇÃO – Protocolo nº {numero_ato}. Fica {devedor_nome} intimado(a) a pagar, aceitar ou devolver o título {especie} nº {numero_titulo}, "
               "valor R$ {valor_titulo}, vencido em {vencimento}, apresentado por {credor}, no prazo de 3 dias úteis contados da protocolização "
               "({data_protocolo}), sob pena de protesto (Lei 9.492/1997, art. 12)."),
)

lavratura = TipoAto(
    codigo="PROT-LAV", atribuicao="protesto", nome="Lavratura e registro do protesto",
    descricao="Lavratura após o prazo legal sem pagamento, aceite, devolução ou sustação.",
    fundamento=f"{L}, arts. 20 a 24; {CN_RN}, arts. 622 a 635 e 121-H (o selo do apontamento é atualizado para o status 23 – protestado); {CNN}",
    emolumento="", livro="PROT-LIVRO", centrais=[CENPROT], exige_selo=False, servicos=lambda d: [],
    atualiza=("PROT-APONT", "protocolo_titulo", 23),
    objeto="Devedor: {devedor_nome}; motivo: falta de pagamento; data da intimação: {data_intimacao}; data do protesto: {data_hoje}",
    etapas=[
        Etapa("Título e prazo", "", [
            Campo("protocolo_titulo", "Nº do protocolo do título", "numero"),
            Campo("data_protocolo", "Data da protocolização", "data"),
            Campo("data_intimacao", "Data da intimação", "data"),
            Campo("pago_ou_sustado", "Houve pagamento, retirada ou sustação judicial?", "sim_nao"),
        ] + TITULO, [
            Requisito("intimacao_cumprida", "Intimação cumprida (pessoal, AR, meio eletrônico ou edital)", f"{L}, arts. 14 e 15; {CN_RN}, arts. 616 a 621"),
            Requisito("prazo_tres_dias", "Decorrido o prazo de 3 dias úteis da protocolização sem pagamento, aceite, devolução ou sustação", f"{L}, art. 12; {CN_RN}, art. 627"),
            Requisito("ordem_judicial", "Consulta a ordens judiciais de sustação/cancelamento", f"{CNN}, arts. 263-A e seguintes"),
        ], _regra_lavratura),
    ],
    titulo_documento="Instrumento de protesto",
    documento=("INSTRUMENTO DE PROTESTO – Livro {livro}, folha {folha}. Certifico que o título {especie} nº {numero_titulo}, valor R$ {valor_titulo}, "
               "vencimento {vencimento}, apresentado por {credor}, foi PROTESTADO contra {devedor_nome}, CPF/CNPJ {devedor_doc}, por falta de pagamento, "
               "decorrido o prazo legal após a intimação em {data_intimacao}."),
)

cancelamento = TipoAto(
    codigo="PROT-CANC", atribuicao="protesto", nome="Cancelamento de protesto",
    descricao="Cancelamento por carta de anuência, título original ou ordem judicial.",
    fundamento=f"{L}, art. 26; {CN_RN}, arts. 636 a 640; Prov. CNJ 86/2019 (emolumentos postergados); {CNN}, arts. 263-A a 263-C; Tabela TJRN 2100216",
    emolumento="2100216", livro="PROT-LIVRO", centrais=[CENPROT], partes=("devedor_doc",), credor="credor_doc",
    servicos=lambda d: [S("2100216", status=24, rotulo="Cancelamento de protesto (inclui certidão do título cancelado)")],
    objeto="Requerente: {requerente_canc}; data do cancelamento: {data_hoje}",
    atualiza=("PROT-APONT", "protocolo_titulo", 24), referencia=("PROT-APONT", "protocolo_titulo"),
    siex_extra=lambda d: {"motivoCancelamentoDeProtesto": MOTIVO_CANCELAMENTO.get(d.get("fundamento_canc", ""), 2), "visivelinternet": 0},
    etapas=[
        Etapa("Cancelamento", "", [
            Campo("protocolo_titulo", "Nº do protocolo (apontamento) do título protestado", "numero"),
            Campo("livro_ref", "Livro / folha do protesto"),
            Campo("devedor_nome", "Devedor", largura="inteira"),
            Campo("devedor_doc", "CPF/CNPJ do devedor", "doc", pessoal=True),
            Campo("credor_doc", "CPF/CNPJ do credor", "doc"),
            Campo("requerente_canc", "Quem requer (devedor, credor, vara judicial, preposto)", largura="inteira"),
            Campo("fundamento_canc", "Fundamento", "opcoes", opcoes=["Carta de anuência do credor", "Título original", "Ordem judicial", "Pagamento pela CENPROT"]),
            Campo("processo", "Nº do processo (padrão CNJ)", quando=("fundamento_canc", "Ordem judicial")),
        ], [
            Requisito("anuencia_firma", "Carta de anuência com firma reconhecida ou assinatura eletrônica válida", f"{L}, art. 26, §1º",
                      quando=("fundamento_canc", "Carta de anuência do credor")),
            Requisito("ordem_valida", "Ordem judicial autêntica, com comunicação estruturada à CENPROT", f"{CNN}, arts. 263-A a 263-C",
                      quando=("fundamento_canc", "Ordem judicial")),
        ]),
    ],
    titulo_documento="Certidão de cancelamento de protesto",
    documento="CANCELADO o protesto registrado em {livro_ref}, contra {devedor_nome}, com fundamento em: {fundamento_canc} {processo}.",
)

certidao_prot = TipoAto(
    codigo="PROT-CERT", atribuicao="protesto", nome="Certidão de protesto",
    descricao="Certidão negativa/positiva por CPF/CNPJ, abrangendo 5 anos.",
    fundamento=f"{L}, arts. 27 a 31; {CN_RN}, arts. 641 a 648; Tabela TJRN 2100212 a 2100214",
    emolumento="2100214", partes=("pesquisado_doc",),
    servicos=lambda d: ([S("2100212", status=9, rotulo="Certidão positiva (até 10 títulos)")]
                        + ([S("2100213", quantidade=inteiro(d, "titulos", 10) - 10, status=9, rotulo="Título excedente")]
                           if inteiro(d, "titulos", 10) > 10 else [])) if d.get("resultado") == "Positiva"
                       else [S("2100214", status=9, rotulo="Certidão negativa (inclui buscas)")],
    objeto="Solicitante: {pesquisado}; tipo: certidão {resultado}; {detalhes}",
    etapas=[
        Etapa("Pedido", "", [
            Campo("pesquisado", "Nome pesquisado", largura="inteira"),
            Campo("pesquisado_doc", "CPF/CNPJ pesquisado", "doc", pessoal=True),
            Campo("resultado", "Resultado", "opcoes", opcoes=["Negativa", "Positiva"]),
            Campo("titulos", "Quantidade de títulos na certidão positiva", "numero", quando=("resultado", "Positiva")),
            Campo("detalhes", "Protestos encontrados (devedor, nº do instrumento e data do protesto)", "area", largura="inteira", quando=("resultado", "Positiva")),
        ], [
            Requisito("periodo", "Busca abrangendo os últimos 5 anos e excluídos os cancelados", f"{L}, arts. 27 e 29"),
        ]),
    ],
    titulo_documento="Certidão de protesto",
    documento="CERTIFICO que, revendo os livros dos últimos 5 anos, em nome de {pesquisado} ({pesquisado_doc}), a certidão é {resultado}. {detalhes}",
)

pagamento = TipoAto(
    codigo="PROT-PAGO", atribuicao="protesto", nome="Pagamento do título no tabelionato",
    descricao="Recebimento do valor do título antes do protesto, com quitação e repasse ao apresentante.",
    fundamento=f"{L}, arts. 19 e 37; {CN_RN}, arts. 615-B e 121-H (o selo do apontamento é atualizado para o status 22 – pago); Prov. CNJ 86/2019",
    emolumento="", exige_selo=False, servicos=lambda d: [],
    atualiza=("PROT-APONT", "protocolo_titulo", 22),
    objeto="Apresentante: {credor}; credor: {credor}; título pago em {data_hoje}",
    etapas=[
        Etapa("Pagamento", "Os emolumentos postergados do apontamento são cobrados agora, do devedor.", [
            Campo("protocolo_titulo", "Nº do protocolo (apontamento) do título", "numero"),
            Campo("credor", "Credor (nome)", largura="inteira"),
            Campo("devedor_nome", "Devedor que pagou", largura="inteira"),
            Campo("valor_pago_titulo", "Valor do título pago (R$)", "dinheiro"),
            Campo("forma_repasse", "Forma do repasse ao apresentante", "opcoes", opcoes=["PIX", "Transferência", "Cheque administrativo", "Espécie"]),
        ], [
            Requisito("prazo_pagamento", "Pagamento dentro do prazo legal, antes da lavratura do protesto", f"{L}, arts. 12 e 19"),
            Requisito("quitacao", "Recibo de quitação entregue ao devedor e valor disponibilizado ao apresentante no 1º dia útil", f"{L}, art. 19, §§2º e 3º"),
        ]),
    ],
    titulo_documento="Recibo de pagamento de título",
    documento="Recebido de {devedor_nome} o valor de R$ {valor_pago_titulo}, referente ao título protocolado sob o nº {protocolo_titulo}, em favor de {credor}.",
)

retirada = TipoAto(
    codigo="PROT-RET", atribuicao="protesto", nome="Desistência / retirada do título",
    descricao="Retirada do título pelo apresentante antes da lavratura do protesto.",
    fundamento=f"{L}, art. 16; {CN_RN}, art. 615-B (na desistência o apresentante paga os emolumentos postergados); Prov. CNJ 86/2019",
    emolumento="", exige_selo=False, servicos=lambda d: [],
    atualiza=("PROT-APONT", "protocolo_titulo", 21),
    objeto="Apresentante: {credor}; credor: {credor}; título retirado em {data_hoje}",
    etapas=[
        Etapa("Desistência", "", [
            Campo("protocolo_titulo", "Nº do protocolo (apontamento) do título", "numero"),
            Campo("credor", "Apresentante / credor (nome)", largura="inteira"),
            Campo("motivo_retirada", "Motivo informado", largura="inteira", obrigatorio=False),
        ], [
            Requisito("antes_lavratura", "Pedido de desistência apresentado antes da lavratura do protesto", f"{L}, art. 16"),
        ]),
    ],
    titulo_documento="Termo de desistência",
    documento="O apresentante {credor} desistiu do protesto do título protocolado sob o nº {protocolo_titulo}, que lhe foi devolvido.",
)

TIPOS = [protocolizacao, lavratura, pagamento, retirada, cancelamento, certidao_prot]


# ---- minutas padronizadas com cláusulas selecionáveis (cartorio/catalogo/clausulas.py)
from . import clausulas as CL  # noqa: E402
from .minutas import etapa_minuta  # noqa: E402

for _t, _cl, _titulo, _doc in [
    (protocolizacao, CL.PROT_INT, "Minuta da intimação", "INTIMAÇÃO – Protocolo nº {numero_ato}.\n{clausulas_minuta}"),
    (lavratura, CL.PROT_LAV, "Minuta do instrumento de protesto", "INSTRUMENTO DE PROTESTO – Livro {livro}, folha {folha}.\n{clausulas_minuta}"),
    (cancelamento, CL.PROT_CANC, "Minuta do cancelamento", "{clausulas_minuta}"),
]:
    _t.etapas.append(etapa_minuta(_titulo, "Marque as cláusulas aplicáveis e preencha os dados de cada uma; o texto é gerado automaticamente.", _cl))
    _t.clausulas, _t.estilo_clausulas, _t.documento = _cl, "itens" if _t is protocolizacao else "corrido", _doc
