"""Registro de Imóveis: serviços da Tabela VI do TJRN (Anexo II, versão 1.0 de 19/03/2026) além da compra e venda, da averbação e da certidão.

Cada tipo escolhe o item da tabela pela espécie informada. As faixas, os valores e os fundos vêm da tabela instalada no banco
(cartorio/dados/tabela_tjrn_2026.json); aqui só se decide QUAL item cobrar e SOBRE QUE BASE. O ISS não entra na tabela: é calculado pelo
motor (emolumentos.lancamento) sobre os emolumentos, com a alíquota do cadastro da serventia.
"""
from __future__ import annotations

import re
from functools import lru_cache

from .. import tabela_tjrn
from .base import Campo, Central, Etapa, Requisito, S, TipoAto, centavos, inteiro, medida
from .clausulas import C
from .minutas import etapa_minuta

LRP = "Lei 6.015/1973 (LRP)"
CN_RN = "CN Extrajudicial TJRN (Prov. CGJ 156/2016)"
REF_PREN = ("RI-PREN", "prenotacao")


@lru_cache(maxsize=1)
def _tabela() -> dict[str, dict]:
    return {x["codigo"]: x for x in tabela_tjrn.carregar_2026()}


def por_unidade(d: dict, campo: str, primeiro: str, excedente: str, maximo: str, limite: int, rotulo: str, status: int = 10) -> list[dict]:
    """"Por cada lote ou gleba, até `limite` unidades" + "por cada excedente", limitados ao "valor máximo" da tabela."""
    n = inteiro(d, campo, 1)
    t = _tabela()
    total = t[primeiro]["emolumento"] * min(n, limite) + t[excedente]["emolumento"] * max(0, n - limite)
    if total > t[maximo]["emolumento"]:
        return [S(maximo, status=status, rotulo=f"{rotulo}: {n} unidades (valor máximo da tabela)")]
    lista = [S(primeiro, quantidade=min(n, limite), status=status, rotulo=f"{rotulo}: até {limite} unidades")]
    if n > limite:
        lista.append(S(excedente, quantidade=n - limite, status=status, rotulo=f"{rotulo}: unidades excedentes"))
    return lista


def lista_de_medidas(texto: str) -> list[int]:
    """Áreas separadas por linha ou ponto e vírgula ("120,5; 300") em centésimos, como a faixa da tabela."""
    out = []
    for parte in re.split(r"[;\n]+", texto or ""):
        parte = parte.strip()
        if parte:
            m = medida({"x": parte}, "x")
            if m is not None:
                out.append(m)
    return out


# ---------------------------------------------------------------- registro de outros títulos (Livro 2)

COMPRA_VENDA_E_OUTROS = "Hipoteca, alienação fiduciária, inventário e partilha extrajudiciais, usucapião extrajudicial, locação, comodato e outros títulos constitutivos ou translativos"
CESSAO = "Cessão de direitos ou promessa de compra e venda"
DIVORCIO = "Divórcio ou separação (escritura)"
JUDICIAL = "Título judicial (formal de partilha, carta de adjudicação, arrematação, sentença de usucapião, penhora, arresto, sequestro)"
SEM_VALOR = "Instituição de bem de família, servidão, usufruto, enfiteuse, dote ou meação (sem valor)"
EXTINCAO = "Extinção amigável (sem valor)"
INCORP_RES = "Incorporação ou instituição de condomínio – residencial (por área construída)"
INCORP_COM = "Incorporação ou instituição de condomínio – comercial (por área construída)"
HORIZONTAL = "Condomínio horizontal de lotes (por lote ou gleba)"
LOTEAMENTO = "Loteamento (por lote ou gleba)"

POR_VALOR = {COMPRA_VENDA_E_OUTROS: "2600104-2600244", CESSAO: "2600245-2600385", DIVORCIO: "2600386-2600526", JUDICIAL: "2600529-2600669"}
ESPECIES_REGISTRO = [COMPRA_VENDA_E_OUTROS, CESSAO, DIVORCIO, JUDICIAL, SEM_VALOR, EXTINCAO, INCORP_RES, INCORP_COM, HORIZONTAL, LOTEAMENTO]


def servicos_registro(d: dict) -> list[dict]:
    e = d.get("especie_registro", "")
    if e in POR_VALOR:
        return [S(POR_VALOR[e], centavos(d, "valor_base"), status=10, rotulo=e.split(" (")[0])]
    if e == SEM_VALOR:
        return [S("2600527", status=10, rotulo="Registro de título sem valor (bem de família, servidão, usufruto…)")]
    if e == EXTINCAO:
        return [S("2600528", status=10, rotulo="Registro de extinção amigável")]
    if e in (INCORP_RES, INCORP_COM):
        return [S("2600670-2600810", medida(d, "area_global"), status=10, variante="comercial" if e == INCORP_COM else "residencial",
                  rotulo="Incorporação/condomínio " + ("comercial" if e == INCORP_COM else "residencial") + " (por área global)")]
    if e == HORIZONTAL:
        return por_unidade(d, "qtd_lotes", "2600811", "2600812", "2600813", 100, "Condomínio horizontal de lotes")
    if e == LOTEAMENTO:
        return por_unidade(d, "qtd_lotes", "2600814", "2600815", "2600816", 100, "Loteamento")
    return [S("2600104-2600244", centavos(d, "valor_base"), status=10, rotulo="Registro")]


def _regra_registro(d: dict) -> list[str]:
    e = d.get("especie_registro", "")
    if e in (HORIZONTAL, LOTEAMENTO) and inteiro(d, "qtd_lotes", 0) < 1:
        return ["Informe a quantidade de lotes ou glebas"]
    return []


registro_outros = TipoAto(
    codigo="RI-REG-OUT", atribuicao="ri", nome="Registro de outros títulos (hipoteca, cessão, divórcio, judicial, loteamento…)",
    descricao="Registro (R) na matrícula de título que não é compra e venda: o item da tabela depende da espécie.",
    fundamento=f"{LRP}, arts. 167, I, 176, 195, 222 a 225 e 232; {CN_RN}, arts. 291 e 298 a 300; Tabela TJRN 2600104 a 2600816 (Tabela VI-B)",
    emolumento="2600104-2600816", base_calculo="valor_base", livro="RI-LIVRO2", partes=("parte_doc",), gratuidades=[5],
    servicos=servicos_registro,
    objeto="Parte: {parte_nome}; espécie: {especie_registro}; tipo do registro: R-{sequencia}",
    referencia=REF_PREN, regra_final=_regra_registro,
    centrais=[Central("CNIB", "Consulta de indisponibilidade das partes", "antes do registro"),
              Central("ONR", "Atualização SREI / resposta ao SAEC", "conforme ITN do ONR")],
    etapas=[
        Etapa("Prenotação e título", "", [
            Campo("prenotacao", "Nº da prenotação", "numero"),
            Campo("matricula", "Nº da matrícula", "matricula", ajuda="Loteamento e condomínio: matrícula do imóvel de origem"),
            Campo("especie_registro", "Espécie do registro", "opcoes", opcoes=ESPECIES_REGISTRO, largura="inteira"),
            Campo("titulo", "Título (espécie, livro, folha, tabelionato ou juízo e data)", largura="inteira"),
            Campo("parte_nome", "Parte principal (outorgante, credor ou requerente)", largura="inteira"),
            Campo("parte_doc", "CPF/CNPJ da parte principal", "doc", pessoal=True),
        ], [
            Requisito("prenotacao_vigente", "Prenotação vigente (dentro da eficácia)", f"{LRP}, art. 205"),
            Requisito("competencia", "Imóvel situado na circunscrição desta serventia", f"{LRP}, art. 169"),
            Requisito("contraditorio", "Sem título contraditório com prioridade anterior", f"{LRP}, arts. 190 e 191"),
        ]),
        Etapa("Base de cálculo", "A tabela cobra por faixa de valor, por área ou por quantidade de unidades, conforme a espécie.", [
            Campo("valor_base", "Valor base (R$)", "dinheiro", quando=("especie_registro", tuple(POR_VALOR)),
                  ajuda="Preço certo e ajustado; havendo ITIV ou ITCMD, o valor da avaliação (Lei 10.169/2000, art. 2º, §1º). Hipoteca: valor do imóvel, se não superior ao do título"),
            Campo("area_global", "Área de construção global do empreendimento (m²)", quando=("especie_registro", (INCORP_RES, INCORP_COM))),
            Campo("qtd_lotes", "Quantidade de lotes ou glebas", "numero", quando=("especie_registro", (HORIZONTAL, LOTEAMENTO))),
        ], [
            Requisito("especialidade_obj", "Especialidade objetiva: descrição do título confere com a matrícula", f"{LRP}, arts. 176 e 225"),
            Requisito("tributos", "Tributos e documentos do título conferidos (ITBI/ITCMD, quitação, aprovação do loteamento ou habite-se, conforme a espécie)", f"{LRP}, art. 289; Lei 6.766/1979, arts. 18 a 21"),
            Requisito("cnib", "Consulta à CNIB sem indisponibilidade impeditiva, com o resultado consignado", f"{CN_RN}, arts. 486 a 499"),
            Requisito("qualificacao", "Qualificação registral concluída pelo oficial/substituto", f"{LRP}, arts. 188 e 198"),
        ]),
        Etapa("Texto do registro", "Texto do registro (R) que será lançado na matrícula.", [
            Campo("texto_registro", "Texto do registro", "area", largura="inteira"),
        ], []),
    ],
    titulo_documento="Certidão do registro",
    documento="R-{sequencia}/{matricula}: {texto_registro} Título: {titulo}. Prenotação nº {prenotacao}.",
)

# ---------------------------------------------------------------- Livro 3 (registro auxiliar)

L3_TITULO = "Debênture, cédula de crédito, penhor e outros títulos (valor declarado)"
L3_RURAL = "Cédula ou nota de crédito rural"
L3_CONVENCAO = "Convenção de condomínio ou pacto antenupcial"
ESPECIES_L3 = [L3_TITULO, L3_RURAL, L3_CONVENCAO]


def servicos_livro3(d: dict) -> list[dict]:
    e = d.get("especie_l3", "")
    if e == L3_CONVENCAO:
        return [S("2600958", status=10, rotulo="Convenção de condomínio ou pacto antenupcial")]
    if e == L3_RURAL:  # Decreto-Lei 167/67: o valor máximo é o da faixa mínima do item 2600817
        return [S("2600817", 1, status=10, rotulo="Cédula/nota de crédito rural (limite do Decreto-Lei 167/1967: faixa mínima)")]
    return [S("2600817-2600957", centavos(d, "valor_declarado"), status=10, rotulo="Registro no Livro 3 (sobre o valor declarado)")]


registro_livro3 = TipoAto(
    codigo="RI-L3", atribuicao="ri", nome="Registro no Livro 3 – Auxiliar (cédula, penhor, convenção, pacto antenupcial)",
    descricao="Registro de títulos que não incidem na matrícula: cédulas, debêntures, penhores, convenção de condomínio e pacto antenupcial.",
    fundamento=f"{LRP}, arts. 167, I, 178 e 182; Decreto-Lei 167/1967; Tabela TJRN 2600817 a 2600958 (Tabela VI-C)",
    emolumento="2600817-2600958", base_calculo="valor_declarado", livro="RI-LIVRO3", partes=("parte_doc",), gratuidades=[5],
    servicos=servicos_livro3, objeto="Parte: {parte_nome}; espécie: {especie_l3}",
    referencia=REF_PREN,
    etapas=[
        Etapa("Prenotação e título", "", [
            Campo("prenotacao", "Nº da prenotação", "numero"),
            Campo("especie_l3", "Espécie", "opcoes", opcoes=ESPECIES_L3, largura="inteira"),
            Campo("valor_declarado", "Valor declarado (R$)", "dinheiro", quando=("especie_l3", L3_TITULO)),
            Campo("titulo", "Título (espécie, data e partes)", largura="inteira"),
            Campo("parte_nome", "Parte principal", largura="inteira"),
            Campo("parte_doc", "CPF/CNPJ da parte principal", "doc", pessoal=True),
            Campo("texto_registro", "Texto do registro", "area", largura="inteira"),
        ], [
            Requisito("prenotacao_vigente", "Prenotação vigente (dentro da eficácia)", f"{LRP}, art. 205"),
            Requisito("qualificacao", "Qualificação registral concluída pelo oficial/substituto", f"{LRP}, arts. 188 e 198"),
        ]),
    ],
    titulo_documento="Certidão do registro no Livro 3",
    documento="Registro nº {numero_ato} no Livro 3 – Auxiliar, fl. {folha}. {texto_registro} Título: {titulo}. Prenotação nº {prenotacao}.",
)

# ---------------------------------------------------------------- encerramento e fusão de matrículas


def servicos_encerramento(d: dict) -> list[dict]:
    n = inteiro(d, "qtd_matriculas", 1)
    lista = [S("2600102", quantidade=n, status=10, rotulo="Encerramento de matrícula" + ("s" if n > 1 else ""))]
    if d.get("fusao") == "Sim":  # Tabela VI-A, nota 1: cada encerramento, a abertura da nova matrícula e a averbação
        lista += [S("2600101", status=10, rotulo="Abertura da matrícula resultante da fusão"),
                  S("2600960", status=10, rotulo="Averbação da fusão")]
    return lista


encerramento = TipoAto(
    codigo="RI-ENC", atribuicao="ri", nome="Encerramento de matrícula (e fusão ou reunião)",
    descricao="Encerramento de uma ou mais matrículas; na fusão ou reunião cobra-se também a abertura da nova matrícula e a averbação.",
    fundamento=f"{LRP}, arts. 233 a 235; Tabela TJRN 2600101, 2600102 e 2600960 (Tabela VI-A, nota 1)",
    emolumento="2600102", servicos=servicos_encerramento, objeto="Encerramento de {qtd_matriculas} matrícula(s): {matriculas}",
    referencia=REF_PREN, partes=("interessado_doc",), gratuidades=[5],
    etapas=[
        Etapa("Encerramento", "", [
            Campo("prenotacao", "Nº da prenotação", "numero"),
            Campo("matriculas", "Matrícula(s) a encerrar (números)", largura="inteira"),
            Campo("qtd_matriculas", "Quantidade de matrículas encerradas", "numero"),
            Campo("fusao", "É fusão ou reunião (abre nova matrícula)?", "sim_nao"),
            Campo("motivo", "Motivo do encerramento", "opcoes", opcoes=["Fusão ou reunião", "Unificação", "Cancelamento da matrícula", "Outro"]),
            Campo("interessado", "Requerente", largura="inteira"),
            Campo("interessado_doc", "CPF/CNPJ do requerente", "doc", pessoal=True),
        ], [
            Requisito("requerimento", "Requerimento do proprietário e documentos conferidos", f"{LRP}, arts. 234 e 235"),
            Requisito("qualificacao", "Qualificação registral concluída pelo oficial/substituto", f"{LRP}, art. 198"),
        ]),
    ],
    titulo_documento="Certidão de encerramento",
    documento="Encerrada(s) a(s) matrícula(s) nº {matriculas}, por {motivo}, a requerimento de {interessado}. Prenotação nº {prenotacao}.",
)

# ---------------------------------------------------------------- procedimentos (usucapião e intimação do devedor fiduciante)

USUCAPIAO = "Usucapião extrajudicial"
FIDUCIANTE = "Intimação do devedor fiduciante"


def servicos_procedimento(d: dict) -> list[dict]:
    notif = inteiro(d, "qtd_notificacoes", 1)
    dil = inteiro(d, "qtd_diligencias", 0)
    if d.get("procedimento") == FIDUCIANTE:
        lista = [S("2601589", status=4, rotulo="Autuação do procedimento de intimação"),
                 S("2601590", quantidade=notif, status=4, rotulo="Intimação dos devedores fiduciantes")]
        if d.get("com_edital") == "Sim":
            lista.append(S("2601591", status=4, rotulo="Elaboração de edital"))
        if dil:
            lista.append(S("2601592", quantidade=dil, status=4, rotulo="Diligência por endereço"))
        if d.get("via_central") == "Sim":
            lista.append(S("2601595", status=4, rotulo="Recepção de requerimento eletrônico de intimação (cumulativa)"))
        return lista
    lista = [S("2601585", status=10, rotulo="Autuação do processo de usucapião"),
             S("2601586", quantidade=notif, status=10, rotulo="Notificações (titulares, confinantes e entes públicos)")]
    if d.get("com_edital") == "Sim":
        lista.append(S("2601587", status=10, rotulo="Elaboração de edital"))
    if dil:
        lista.append(S("2601588", quantidade=dil, status=10, rotulo="Diligências"))
    return lista


procedimento = TipoAto(
    codigo="RI-PROC", atribuicao="ri", nome="Procedimento extrajudicial (usucapião e intimação do devedor fiduciante)",
    descricao="Autuação, notificações, edital e diligências. O registro da aquisição é cobrado à parte, como título com valor.",
    fundamento=f"{LRP}, art. 216-A; Lei 9.514/1997, art. 26; {CN_RN}; Tabela TJRN 2601585 a 2601595 (Tabela VI-F)",
    emolumento="2601585", servicos=servicos_procedimento, objeto="Procedimento: {procedimento}; requerente: {requerente}",
    referencia=REF_PREN, partes=("requerente_doc",), gratuidades=[5],
    etapas=[
        Etapa("Procedimento", "", [
            Campo("prenotacao", "Nº da prenotação", "numero"),
            Campo("procedimento", "Procedimento", "opcoes", opcoes=[USUCAPIAO, FIDUCIANTE], largura="inteira"),
            Campo("matricula", "Nº da matrícula", "matricula", obrigatorio=False),
            Campo("requerente", "Requerente", largura="inteira"),
            Campo("requerente_doc", "CPF/CNPJ do requerente", "doc", pessoal=True),
            Campo("qtd_notificacoes", "Quantidade de pessoas a notificar ou intimar", "numero"),
            Campo("com_edital", "Haverá edital?", "sim_nao"),
            Campo("qtd_diligencias", "Quantidade de diligências por endereço", "numero", obrigatorio=False),
            Campo("via_central", "Requerimento recebido pela central eletrônica?", "sim_nao", quando=("procedimento", FIDUCIANTE)),
        ], [
            Requisito("requerimento", "Requerimento instruído e partes identificadas", f"{LRP}, art. 216-A"),
            Requisito("qualificacao", "Qualificação registral concluída pelo oficial/substituto", f"{LRP}, art. 198"),
        ]),
    ],
    titulo_documento="Certidão do procedimento",
    documento="Procedimento de {procedimento}, prenotação nº {prenotacao}, requerente {requerente}: autuado, com {qtd_notificacoes} notificação(ões).",
)

# ---------------------------------------------------------------- serviços da central eletrônica (cumulativos aos principais)

CENTRAL = {
    "Visualização eletrônica de imagens de fichas de matrícula ou documento arquivado": "2601593",
    "Busca de informação pelos indicadores pessoal e real (sem certidão)": "2601594",
    "Recepção de requerimento eletrônico de intimação do devedor fiduciante": "2601595",
    "Recepção eletrônica de títulos para registro ou averbação": "2601596",
    "Recepção de requerimento para cancelamento de hipoteca, alienação fiduciária e outros ônus": "2601597",
    "Comunicação eletrônica de alienação de veículo ao DETRAN": "2601598",
    "Recepção de pedido de certidão por meio eletrônico": "2601599",
    "Busca de registros e matrículas pelos indicadores pessoal e real": "2601600",
}

central_eletronica = TipoAto(
    codigo="RI-CENTRAL", atribuicao="ri", nome="Serviço da central eletrônica (recepção, visualização e buscas)",
    descricao="Itens cumulativos aos serviços principais (recepção) ou prestados via central estadual (visualização e buscas).",
    fundamento=f"{CN_RN}; Prov. CNJ 127/2022; Tabela TJRN 2601593 a 2601600 (Tabela VI-F, notas 6, 8 e 12)",
    emolumento="2601593-2601600",
    servicos=lambda d: [S(CENTRAL.get(d.get("servico_central", ""), "2601593"), quantidade=inteiro(d, "quantidade", 1), status=9,
                          rotulo=d.get("servico_central") or "Central eletrônica")],
    quantidade="quantidade", objeto="{servico_central}; solicitante: {requerente}", partes=("requerente_doc",), origem_siex="canal", gratuidades=[5],
    etapas=[
        Etapa("Pedido", "", [
            Campo("servico_central", "Serviço", "opcoes", opcoes=list(CENTRAL), largura="inteira"),
            Campo("quantidade", "Quantidade", "numero"),
            Campo("requerente", "Solicitante", largura="inteira"),
            Campo("requerente_doc", "CPF/CNPJ do solicitante", "doc", pessoal=True),
            Campo("canal", "Canal", "opcoes", opcoes=["Balcão", "Eletrônico (SAEC/ONR)"]),
        ], [
            Requisito("pedido", "Pedido conferido e vinculado ao serviço principal (quando cumulativo)", "Tabela TJRN VI-F, nota 8"),
        ]),
    ],
    titulo_documento="Comprovante do serviço",
    documento="{servico_central}, solicitado por {requerente}.",
)

# ---------------------------------------------------------------- minutas simples (texto do registro digitado na etapa)

for _t, _cl in [
    (registro_outros, [C("abertura", "Abertura", "R-{sequencia}/{matricula} – Prot. nº {prenotacao}.", fixa=True),
                       C("corpo", "Registro", "{especie_registro}. {texto_registro}", fixa=True),
                       C("titulo", "Título", "TÍTULO: {titulo}.", fixa=True)]),
    (registro_livro3, [C("abertura", "Abertura", "Registro nº {numero_ato} – Prot. nº {prenotacao}.", fixa=True),
                       C("corpo", "Registro", "{especie_l3}. {texto_registro}", fixa=True)]),
]:
    _t.etapas.append(etapa_minuta("Minuta do registro", "Confira o texto gerado e ajuste se necessário.", _cl))
    _t.clausulas, _t.estilo_clausulas = _cl, "corrido"
    _t.documento = "{clausulas_minuta}"

TIPOS = [registro_outros, registro_livro3, encerramento, procedimento, central_eletronica]
