"""Registro de Imóveis."""
from __future__ import annotations

from .. import validacao as v
from . import ri_outros
from .base import Campo, Central, Etapa, Requisito, S, TipoAto, campos_pf, centavos, inteiro, maior, medida

LRP = "Lei 6.015/1973 (LRP)"
CN_RN = "CN Extrajudicial TJRN (Prov. CGJ 156/2016)"
CNN = "CNN (Prov. CNJ 149/2023)"

# Tabela 1 do manual SIEX 2.7 (status do andamento no Registro de Imóveis), usados na prenotação
STATUS_PRENOTACAO = {"Análise de título": 1, "Loteamento": 2, "Incorporação": 3, "Retificação": 4, "Consolidação da propriedade fiduciária": 5}

TITULOS = ["Escritura pública", "Instrumento particular com força de escritura (SFH/SFI)", "Formal/carta de sentença",
           "Mandado judicial", "Título administrativo", "Extrato eletrônico (Prov. CNJ 228/2026)", "Outro"]

prenotacao = TipoAto(
    codigo="RI-PREN", atribuicao="ri", nome="Prenotação de título (Livro 1 – Protocolo)",
    descricao="Ingresso formal do título, que fixa a prioridade. O checklist documental NÃO bloqueia a prenotação.",
    fundamento=f"{LRP}, arts. 12, 174, 182 a 188 e 205; {CN_RN}, arts. 260 a 262 (protocolo), 276 a 286 (prazos) e 121-A (selo da prenotação); Tabela TJRN 2600103",
    emolumento="2600103", livro="RI-LIVRO1", partes=("apresentante_doc",), origem_siex="canal", gratuidades=[5],
    servicos=lambda d: [S("2600103", status=STATUS_PRENOTACAO.get(d.get("finalidade_pren", ""), 1), rotulo="Prenotação / exame / qualificação / cálculo")],
    objeto="Apresentante: {apresentante}; espécie do negócio jurídico: {descricao_titulo}",
    centrais=[Central("ONR", "Recepção via SAEC/ONR (quando o título chega eletronicamente)", "imediato",
                      quando=("canal", "Eletrônico (SAEC/ONR)"))],
    etapas=[
        Etapa("Título apresentado", "Dados mínimos para prenotar. Exigências documentais são analisadas depois, na qualificação.", [
            Campo("apresentante", "Apresentante (nome)", largura="inteira"),
            Campo("apresentante_doc", "CPF/CNPJ do apresentante", "doc", pessoal=True),
            Campo("natureza_titulo", "Natureza do título", "opcoes", opcoes=TITULOS),
            Campo("descricao_titulo", "Descrição (ex.: escritura de compra e venda, Livro 50, fl. 12, 1º Ofício de Notas)", largura="inteira"),
            Campo("matriculas", "Matrícula(s) envolvida(s)", obrigatorio=False),
            Campo("finalidade_pren", "Finalidade (status no SIEX)", "opcoes", opcoes=list(STATUS_PRENOTACAO)),
            Campo("canal", "Canal de entrada", "opcoes", opcoes=["Balcão", "Eletrônico (SAEC/ONR)", "Correio"]),
            Campo("pagamento_opcao", "Opção de pagamento", "opcoes", opcoes=["Depósito integral antecipado", "Prenotação + saldo após cálculo (LRP art. 206-A)"]),
        ], [
            Requisito("ordem", "Título prenotado na rigorosa ordem de apresentação", f"{LRP}, arts. 182 e 186; {CN_RN}, art. 260"),
        ]),
    ],
    titulo_documento="Recibo de prenotação",
    documento=("Prenotação nº {numero_ato} no Livro 1 – Protocolo. Apresentante: {apresentante}. Título: {natureza_titulo} – {descricao_titulo}. "
               "Prazo para registro ou nota devolutiva: 10 dias úteis (LRP art. 188), 5 dias úteis quando o título não tem exigências (art. 188, §1º). Eficácia da prenotação: 20 dias úteis (LRP art. 205), "
               "salvo hipóteses legais."),
)

registro_cv = TipoAto(
    codigo="RI-REG-CV", atribuicao="ri", nome="Registro de compra e venda",
    descricao="Qualificação registral e registro (R) na matrícula.",
    fundamento=f"{LRP}, arts. 167, I, 29; 176; 195; 198; 222 a 225; 232; {CN_RN}, arts. 291 (títulos) e 298 a 300 (matrícula); {CNN}, art. 320-F; Tabela TJRN 2600104 a 2600244",
    emolumento="2600104-2600244", base_calculo="valor_negocio", livro="RI-LIVRO2", partes=("trans_cpf", "adq_cpf"), gratuidades=[5],
    servicos=lambda d: [S("2600104-2600244", maior(centavos(d, "valor_negocio"), centavos(d, "valor_venal")), status=10,
                          rotulo="Registro de compra e venda (sobre o maior entre o preço e o valor fiscal)")],
    objeto="Adquirente: {adq_nome}; tipo do registro: R-{sequencia}; aquisição de imóvel rural por estrangeiro: {estrangeiro}",
    referencia=("RI-PREN", "prenotacao"),
    centrais=[Central("CNIB", "Consulta de indisponibilidade dos transmitentes", "antes do registro"),
              Central("DOI", "DOI à Receita Federal (se o tabelião não emitiu)", "até o último dia útil do mês seguinte"),
              Central("ONR", "Atualização SREI / resposta ao SAEC", "conforme ITN do ONR")],
    etapas=[
        Etapa("Prenotação e título", "", [
            Campo("prenotacao", "Nº da prenotação", "numero"),
            Campo("matricula", "Nº da matrícula", "matricula"),
            Campo("titulo", "Título (escritura: livro, folha, tabelionato e data)", largura="inteira"),
        ], [
            Requisito("prenotacao_vigente", "Prenotação vigente (dentro da eficácia)", f"{LRP}, art. 205"),
            Requisito("competencia", "Imóvel situado na circunscrição desta serventia", f"{LRP}, art. 169"),
            Requisito("contraditorio", "Sem título contraditório com prioridade anterior", f"{LRP}, arts. 190 e 191; {CN_RN}, arts. 278-279"),
        ]),
        Etapa("Partes", "", campos_pf("trans", "transmitente", completo=False) + campos_pf("adq", "adquirente"), [
            Requisito("continuidade", "Continuidade: transmitente é o titular inscrito na matrícula", f"{LRP}, arts. 195 e 237"),
            Requisito("especialidade_subj", "Especialidade subjetiva: qualificação completa do adquirente", f"{LRP}, art. 176, §1º, III, 4", titulo=True),
            Requisito("outorga", "Outorga conjugal ou regime que a dispense", "Código Civil, art. 1.647", titulo=True, dispensavel=True),
        ]),
        Etapa("Imóvel e tributos", "", [
            Campo("valor_negocio", "Valor do negócio (R$)", "dinheiro"),
            Campo("valor_venal", "Valor fiscal (avaliação do ITBI) (R$)", "dinheiro", obrigatorio=False,
                  ajuda="A tabela manda cobrar sobre o maior valor entre o preço e a avaliação fiscal"),
            Campo("zona", "Urbano ou rural", "opcoes", opcoes=["Urbano", "Rural"]),
            Campo("estrangeiro", "Aquisição de imóvel rural por estrangeiro?", "sim_nao", ajuda="Informação exigida no objeto do selo (Tabela 6 do manual SIEX)"),
        ], [
            Requisito("especialidade_obj", "Especialidade objetiva: descrição do título confere com a matrícula", f"{LRP}, arts. 176 e 225"),
            Requisito("itbi", "ITBI comprovado", "CTN, art. 134, VI; LRP, art. 289", titulo=True),
            Requisito("ccir_itr", "CCIR e ITR (imóvel rural)", "Lei 4.947/1966, art. 22; Lei 9.393/1996, art. 21", quando=("zona", "Rural"), titulo=True),
            Requisito("geo", "Georreferenciamento certificado (rural, quando exigível)", f"{LRP}, art. 176, §§3º e 4º", quando=("zona", "Rural"),
                      obrigatorio=False),
            Requisito("cnib", "Consulta à CNIB sem indisponibilidade impeditiva, com o resultado consignado", f"{CNN}, arts. 320 e 320-F; {CN_RN}, arts. 486 a 499"),
            Requisito("onus", "Ônus e restrições da matrícula analisados", f"{LRP}, art. 176"),
        ]),
        Etapa("Qualificação e minuta do registro", "Se houver exigência, emita nota devolutiva em vez de registrar.", [
            Campo("resultado", "Resultado da qualificação", "opcoes", opcoes=["Apto ao registro", "Nota devolutiva"]),
            Campo("exigencias", "Exigências (fundamentadas, uma por linha)", "area", largura="inteira", quando=("resultado", "Nota devolutiva")),
            Campo("texto_registro", "Texto complementar do registro (opcional; entra se marcar a cláusula “Complemento”)", "area", largura="inteira",
                  obrigatorio=False, quando=("resultado", "Apto ao registro")),
        ], [
            Requisito("qualificacao", "Qualificação registral concluída pelo oficial/substituto", f"{LRP}, arts. 188 e 198"),
        ], lambda d: ["Com nota devolutiva, use o ato “Nota devolutiva”: o registro não pode ser selado"] if d.get("resultado") == "Nota devolutiva" else []),
    ],
    titulo_documento="Certidão do registro",
    documento="R-{sequencia}/{matricula}: {texto_registro} Título: {titulo}. Prenotação nº {prenotacao}. Valor: R$ {valor_negocio}.",
)

ESP_CONSTRUCAO = "Construção"
ESP_DESM_URB = "Desmembramento de imóvel urbano"
ESP_DESM_RUR = "Desmembramento de imóvel rural"
ESP_RET_URB = "Retificação de área de imóvel urbano (com acréscimo)"
ESP_RET_RUR = "Retificação de área de imóvel rural (com acréscimo)"
ESP_RET_DEC = "Retificação de área com decréscimo (urbano ou rural)"
ESP_INCORP = "Modificação de incorporação, loteamento ou condomínio"
ESP_VALOR = "Com valor declarado (consolidação da propriedade, extinção de dívida, aditivo, portabilidade, fusão/cisão)"
ESPECIES_AV = ["Construção", "Casamento / divórcio / óbito", "Cancelamento de ônus", "Alteração de denominação/logradouro", ESP_DESM_URB, ESP_DESM_RUR,
               ESP_RET_URB, ESP_RET_RUR, ESP_RET_DEC, ESP_INCORP, ESP_VALOR, "Outra"]
ESP_TEXTO_LIVRE = (ESP_DESM_URB, ESP_DESM_RUR, ESP_RET_URB, ESP_RET_RUR, ESP_RET_DEC, ESP_INCORP, ESP_VALOR, "Outra")


def _servicos_averbacao(d: dict) -> list[dict]:
    """Tabela VI-D: a espécie escolhe o item; construção e desmembramentos cobram por área (cada lote ou gleba à parte, sem a remanescente)."""
    e = d.get("especie")
    if e == ESP_CONSTRUCAO:
        com = d.get("uso_construcao") == "Comercial"  # no JSON da tabela o bloco comercial do 2600962 é a variante "v2"
        return [S("2600962-2601102", medida(d, "area_construida"), status=10, variante="v2" if com else "",
                  rotulo=f"Averbação de construção {'comercial' if com else 'residencial'} (por área)")]
    if e == ESP_DESM_URB:
        return [S("2601103-2601243", a, status=10, rotulo="Desmembramento de imóvel urbano (por lote)") for a in ri_outros.lista_de_medidas(d.get("areas_desmembradas"))] \
            or [S("2601103-2601243", None, status=10, rotulo="Desmembramento de imóvel urbano (por lote)")]
    if e == ESP_DESM_RUR:
        lista = [S("2601244-2601268", a, status=10, rotulo="Desmembramento de imóvel rural (por gleba)") for a in ri_outros.lista_de_medidas(d.get("areas_desmembradas"))] \
            or [S("2601244-2601268", None, status=10, rotulo="Desmembramento de imóvel rural (por gleba)")]
        if d.get("com_processo") == "Sim":
            lista.append(S("2601269", status=10, rotulo="Pelo processo de desmembramento rural, além da diligência"))
        return lista
    if e == ESP_RET_URB:
        return [S("2601270-2601410", medida(d, "area_acrescimo"), status=10, rotulo="Retificação de área urbana, com acréscimo (sobre a área acrescida)")]
    if e == ESP_RET_RUR:
        return [S("2601411-2601435", medida(d, "area_acrescimo"), status=10, rotulo="Retificação de área rural, com acréscimo (sobre a área acrescida)")]
    if e == ESP_RET_DEC:
        return [S("2601436", status=10, rotulo="Retificação com decréscimo de área")]
    if e == ESP_INCORP:
        return [S("2600961", status=10, rotulo="Modificação no processo de incorporação, condomínio ou loteamento")]
    if e == ESP_VALOR or d.get("com_valor") == "Sim":
        # nota 1 da Tabela D-VIII: aditivo sem acréscimo de valor fica na faixa mínima (centavo 1 cai na primeira faixa)
        return [S("2601437-2601577", centavos(d, "valor_averbacao") or (1 if d.get("sem_acrescimo") == "Sim" else None), status=10, rotulo="Averbação com valor declarado")]
    return [S("2600960", status=10, rotulo="Averbação sem valor declarado")]


def _regra_averbacao(d: dict) -> list[str]:
    e = d.get("especie")
    if (e == ESP_VALOR or d.get("com_valor") == "Sim") and not (d.get("valor_averbacao") or "").strip() and d.get("sem_acrescimo") != "Sim":
        return ["Informe o valor declarado da averbação (ou marque aditivo sem acréscimo de valor)"]
    if e in (ESP_DESM_URB, ESP_DESM_RUR) and not ri_outros.lista_de_medidas(d.get("areas_desmembradas")):
        return ["Informe a área de cada lote ou gleba desmembrada"]
    return []


averbacao = TipoAto(
    codigo="RI-AV", atribuicao="ri", nome="Averbação na matrícula",
    descricao="Averbação (AV): construção, casamento/divórcio, cancelamento de ônus, alteração de dados etc.",
    fundamento=f"{LRP}, arts. 167, II, 246 e seguintes; {CN_RN}, arts. 291 e 298 a 300; Tabela TJRN 2600960, 2600962 a 2601102 e 2601437 a 2601577",
    emolumento="2600960", livro="RI-LIVRO2", partes=("interessado_doc",), gratuidades=[5],
    servicos=_servicos_averbacao,
    regra_final=lambda d: _regra_averbacao(d),
    objeto="Parte interessada: {interessado}; tipo da averbação: AV-{sequencia}; aquisição de imóvel rural por estrangeiro: Não",
    referencia=("RI-PREN", "prenotacao"),
    centrais=[Central("ONR", "Atualização SREI", "conforme ITN do ONR")],
    etapas=[
        Etapa("Averbação", "", [
            Campo("prenotacao", "Nº da prenotação", "numero"),
            Campo("matricula", "Nº da matrícula", "matricula"),
            Campo("especie", "Espécie", "opcoes", opcoes=ESPECIES_AV),
            Campo("interessado", "Proprietário ou parte interessada (nome)", largura="inteira"),
            Campo("interessado_doc", "CPF/CNPJ do interessado", "doc", pessoal=True),
            Campo("uso_construcao", "Uso da construção", "opcoes", opcoes=["Residencial", "Comercial"], quando=("especie", "Construção")),
            Campo("area_construida", "Área construída (m²)", quando=("especie", "Construção"), ajuda="A tabela cobra a construção por área, residencial ou comercial"),
            Campo("areas_desmembradas", "Área de cada lote ou gleba desmembrada (uma por linha ou separadas por ;), sem a remanescente",
                  "area", largura="inteira", quando=("especie", (ESP_DESM_URB, ESP_DESM_RUR)), ajuda="Urbano em m²; rural em hectares. Cada área é cobrada à parte"),
            Campo("com_processo", "Há processo a cobrar, além da diligência? (desmembramento rural)", "sim_nao", quando=("especie", ESP_DESM_RUR)),
            Campo("area_acrescimo", "Área acrescida (m² no urbano, hectares no rural)", quando=("especie", (ESP_RET_URB, ESP_RET_RUR)),
                  ajuda="A tabela cobra sobre a área que acresce ao imóvel"),
            Campo("com_valor", "A averbação tem valor declarado?", "sim_nao", quando=("especie", ("Cancelamento de ônus", "Outra", ESP_VALOR))),
            Campo("sem_acrescimo", "Aditivo sem acréscimo de valor? (cobra a faixa mínima)", "sim_nao", quando=("especie", ESP_VALOR),
                  ajuda="Nota 1 da Tabela D-VIII: nos aditivos a base é o que exceder o valor do contrato aditado"),
            Campo("valor_averbacao", "Valor declarado (R$)", "dinheiro", quando=("com_valor", "Sim"), obrigatorio=False),
            Campo("habite_se", "Nº do habite-se", quando=("especie", "Construção")),
            Campo("cnd_inss", "CND de obra (CNO/SERO) ou dispensa legal", quando=("especie", "Construção")),
            Campo("texto_averbacao", "Texto da averbação (AV)", "area", largura="inteira", quando=("especie", ESP_TEXTO_LIVRE)),
        ], [
            Requisito("documento_habil", "Documento hábil à averbação apresentado", f"{LRP}, art. 246"),
            Requisito("construcao_docs", "Habite-se e regularidade previdenciária da obra", "Lei 8.212/1991, art. 47, II; LRP, art. 247-A",
                      quando=("especie", "Construção"), dispensavel=True),
        ]),
    ],
    titulo_documento="Certidão da averbação",
    documento="AV-{sequencia}/{matricula}: {texto_averbacao} Prenotação nº {prenotacao}.",
)

abertura_matricula = TipoAto(
    codigo="RI-MAT", atribuicao="ri", nome="Abertura de matrícula",
    descricao="Abertura de matrícula no Livro 2 (por transporte, desmembramento, unificação ou primeiro registro).",
    fundamento=f"{LRP}, arts. 176, 227 a 235; {CN_RN}, arts. 298 a 300; Prov. CNJ 195/2025 (matrícula estruturada); Tabela TJRN 2600101",
    emolumento="2600101", livro="RI-MATRICULA", exige_selo=True, partes=("proprietarios",), gratuidades=[5],
    servicos=lambda d: [S("2600101", status=10, rotulo="Abertura de matrícula")],
    objeto="Proprietário: {proprietarios}; abertura da matrícula nº {numero_ato}",
    etapas=[
        Etapa("Imóvel", "", [
            Campo("origem", "Origem", "opcoes", opcoes=["Transporte de transcrição", "Desmembramento", "Unificação", "Primeiro registro", "Outra"]),
            Campo("registro_anterior", "Registro anterior (transcrição/matrícula de origem)"),
            Campo("descricao_imovel", "Descrição completa do imóvel", "area", largura="inteira"),
            Campo("zona", "Urbano ou rural", "opcoes", opcoes=["Urbano", "Rural"]),
            Campo("inscricao", "Inscrição municipal", quando=("zona", "Urbano"), obrigatorio=False),
            Campo("ccir", "CCIR", quando=("zona", "Rural")),
            Campo("car", "CAR", quando=("zona", "Rural"), obrigatorio=False),
            Campo("proprietarios", "Proprietário(s) e qualificação", "area", largura="inteira", pessoal=True),
        ], [
            Requisito("especialidade", "Descrição atende ao princípio da especialidade (medidas, confrontações, área)", f"{LRP}, art. 176, §1º, II, 3"),
            Requisito("registro_anterior", "Registro anterior indicado e conferido", f"{LRP}, art. 176, §1º, II, 5"),
        ]),
    ],
    titulo_documento="Matrícula",
    documento="MATRÍCULA Nº {numero_ato}. IMÓVEL: {descricao_imovel}. PROPRIETÁRIO(S): {proprietarios}. REGISTRO ANTERIOR: {registro_anterior}.",
)

nota_devolutiva = TipoAto(
    codigo="RI-NOTA", atribuicao="ri", nome="Nota devolutiva (exigências)",
    descricao="Exigências claras, objetivas, fundamentadas e de uma só vez.",
    fundamento=f"{LRP}, arts. 188 e 198; {CN_RN}, arts. 79 a 92 (qualificação) e 121-A (atualização do selo da prenotação, status 6 – exigência)",
    emolumento="", exige_selo=False, servicos=lambda d: [],
    atualiza=("RI-PREN", "prenotacao", 6),
    objeto="Título em exigência – prenotação nº {prenotacao}",
    etapas=[
        Etapa("Exigências", "", [
            Campo("prenotacao", "Nº da prenotação", "numero"),
            Campo("prazo_cumprimento", "Prazo para cumprimento (dias úteis)", "numero"),
        ], [
            Requisito("todas", "Todas as exigências formuladas de uma só vez", f"{LRP}, art. 198"),
            Requisito("fundamentadas", "Cada exigência com fundamento legal e indicação do modo de cumprir", f"{LRP}, art. 198, I a IV"),
            Requisito("suscitacao", "Interessado informado do direito de requerer suscitação de dúvida", f"{LRP}, art. 198"),
        ]),
    ],
    titulo_documento="Nota devolutiva",
    documento="NOTA DEVOLUTIVA – Prenotação nº {prenotacao}. Exigências:\n{exigencias}\nPrazo: {prazo_cumprimento} dias úteis. Não concordando, o interessado pode requerer a suscitação de dúvida (LRP art. 198).",
)

CERTIDOES_RI = {
    "Inteiro teor / ônus reais da matrícula": "2601578",
    "Situação jurídica atualizada do imóvel": "2601578",
    "Negativa": "2601579",
    "De averbação de construção (exceto a 1ª)": "2601580",
    "De cancelamento de ônus reais (exceto a 1ª)": "2601581",
    "Vintenária e ônus reais": "2601582",
    "Inteiro teor de escritura ou contrato arquivado": "2601584",
    "Inteiro teor eletrônico de matrícula (Prov. CNJ 127)": "260158404",
    "Certidão de registro no Livro 3 – Auxiliar": "2600959",
}


def _servicos_certidao_ri(d: dict) -> list[dict]:
    cod = CERTIDOES_RI.get(d.get("tipo_certidao", ""), "2601578")
    serv = [S(cod, status=9, rotulo=d.get("tipo_certidao") or "Certidão")]
    if cod == "2601582" and inteiro(d, "itens", 5) > 5:
        serv.append(S("2601583", quantidade=inteiro(d, "itens", 5) - 5, status=9, rotulo="Item excedente da vintenária"))
    return serv


certidao_ri = TipoAto(
    codigo="RI-CERT", atribuicao="ri", nome="Certidão de matrícula (inteiro teor / ônus reais)",
    descricao="Certidão de inteiro teor, ônus reais ou situação jurídica.",
    fundamento=f"{LRP}, arts. 16 a 21 e 19, §§ 9º a 12 (Lei 14.382/2022); {CN_RN}, arts. 486 a 499 (centrais); {CNN} (SAEC); Tabela TJRN 2601578 a 2601584",
    emolumento="2601578", partes=("req_doc",), origem_siex="canal",
    servicos=lambda d: _servicos_certidao_ri(d),
    objeto="Pedido nº {protocolo_numero}; tipo: {tipo_certidao}; solicitante: {requerente}; matrícula: {matricula}",
    centrais=[Central("ONR", "Pedido recebido pelo SAEC (certidão digital)", "prazo legal", quando=("canal", "Eletrônico (SAEC/ONR)"))],
    etapas=[
        Etapa("Pedido", "", [
            Campo("requerente", "Solicitante (nome)", largura="inteira"),
            Campo("req_doc", "CPF/CNPJ do solicitante", "doc", pessoal=True),
            Campo("matricula", "Nº da matrícula (deixe em branco na negativa)", "matricula", obrigatorio=False),
            Campo("tipo_certidao", "Tipo", "opcoes", opcoes=list(CERTIDOES_RI)),
            Campo("itens", "Quantidade de itens (vintenária)", "numero", quando=("tipo_certidao", "Vintenária e ônus reais"),
                  ajuda="Até 5 itens no valor base; cada item excedente é cobrado à parte (2601583)"),
            Campo("canal", "Canal", "opcoes", opcoes=["Balcão", "Eletrônico (SAEC/ONR)"]),
            Campo("objeto_busca", "Negativa: nome/CPF ou imóvel pesquisado", largura="inteira", quando=("tipo_certidao", "Negativa")),
            Campo("periodo", "Negativa: período pesquisado", quando=("tipo_certidao", "Negativa")),
            Campo("descricao_imovel", "Descrição vigente do imóvel", "area", largura="inteira", quando=("tipo_certidao", "Situação jurídica atualizada do imóvel")),
            Campo("contribuinte", "Inscrição imobiliária/CCIR", quando=("tipo_certidao", "Situação jurídica atualizada do imóvel")),
            Campo("proprietarios", "Proprietário(s) atual(is) e frações", largura="inteira", quando=("tipo_certidao", "Situação jurídica atualizada do imóvel")),
            Campo("prenotacoes", "Títulos prenotados pendentes (Livro 1)", largura="inteira", obrigatorio=False),
            Campo("conteudo", "Conteúdo conferido para a certidão (transcrição, ônus, dados do assento)", "area", largura="inteira", obrigatorio=False),
        ], [
            Requisito("prazo", "Expedição no prazo legal do art. 19, §10: 4 horas (inteiro teor eletrônico com nº da matrícula), 1 dia (situação jurídica) ou 5 dias (demais)", f"{LRP}, art. 19, §10"),
        ]),
    ],
    titulo_documento="Certidão de matrícula",
    documento="CERTIFICO que a matrícula nº {matricula} foi reproduzida em {tipo_certidao}, conforme os assentamentos desta serventia.",
)

TIPOS = [prenotacao, registro_cv, averbacao, abertura_matricula, nota_devolutiva, certidao_ri] + ri_outros.TIPOS


# ---- minutas padronizadas com cláusulas selecionáveis (cartorio/catalogo/clausulas.py)
from . import clausulas as CL  # noqa: E402
from .minutas import Clausula, etapa_minuta  # noqa: E402,F401


def _uma_exigencia(d: dict) -> list[str]:
    from .minutas import escolhida
    n = sum(1 for c in CL.RI_NOTA if not c.fixa and escolhida(c, d))
    return [] if n else ["Marque ao menos uma exigência para a nota devolutiva"]


for _t, _cl, _estilo, _titulo, _regra in [
    (registro_cv, CL.RI_REG_CV, "corrido", "Minuta do registro (R)", None),
    (averbacao, CL.RI_AV, "corrido", "Minuta da averbação (AV)", None),
    (abertura_matricula, CL.RI_MAT, "corrido", "Minuta da matrícula", None),
    (nota_devolutiva, CL.RI_NOTA, "itens", "Exigências da nota devolutiva", _uma_exigencia),
]:
    _t.etapas.append(etapa_minuta(_titulo, "Marque as cláusulas aplicáveis e preencha os dados de cada uma; o texto é gerado automaticamente.", _cl, regra=_regra))
    _t.clausulas, _t.estilo_clausulas = _cl, _estilo
registro_cv.documento = "{clausulas_minuta}"
averbacao.documento = "{clausulas_minuta}"
abertura_matricula.documento = "{clausulas_minuta}"
nota_devolutiva.documento = "NOTA DEVOLUTIVA\n{clausulas_minuta}"
