"""Biblioteca de cláusulas padrão por especialidade (RI, RCPN, Protesto, RTD e RCPJ).

Textos de praxe redigidos a partir da Lei 6.015/1973 (LRP), Lei 9.492/1997, Código Civil, Lei 8.560/1992,
CNN (Prov. CNJ 149/2023) e CN Extrajudicial do TJRN, conforme os capítulos 04, 06, 07, 08, 16 e 17 da
documentação. São modelos: o oficial deve revisar e ajustar à praxe da serventia antes do uso.
"""
from __future__ import annotations

from .base import Campo
from .minutas import Clausula as C

LRP = "LRP (Lei 6.015/1973)"
SN = ["Sim", "Não"]

# =========================================================================== REGISTRO DE IMÓVEIS

RI_REG_CV = [
    C("abertura", "Abertura", "R-{sequencia}/{matricula} – Prot. nº {prenotacao}. COMPRA E VENDA.", fixa=True,
      fundamento=f"{LRP}, art. 176, §1º, III"),
    C("transmitente", "Transmitente", "TRANSMITENTE(S): {trans_nome}, CPF {trans_cpf}, já qualificado(a) nesta matrícula.", fixa=True),
    C("adquirente", "Adquirente", "ADQUIRENTE(S): {adq_nome}, {adq_nacionalidade}, {adq_estado_civil}, {adq_profissao}, CPF {adq_cpf}, residente em {adq_endereco}.",
      fixa=True, fundamento=f"{LRP}, art. 176, §1º, III, 2"),
    C("regime", "Regime de bens do adquirente", "Casado(a)/convivente sob o regime de {adq_regime} com {adq_conjuge}{rcv_pacto_txt}.", fixa=True,
      quando=("adq_estado_civil", ("Casado(a)", "União estável")),
      campos=[Campo("rcv_pacto_txt", "Pacto antenupcial registrado (ex.: “, pacto registrado sob o nº 1.234 do Livro 3”)", obrigatorio=False, largura="inteira")]),
    C("titulo", "Título", "TÍTULO: {titulo}.", fixa=True),
    C("valor", "Valor", "VALOR: R$ {valor_negocio}.", fixa=True),
    C("avaliacao", "Avaliação fiscal", "Avaliação fiscal para fins de ITBI: R$ {valor_venal}.",
      fundamento="Tabela TJRN: base de cálculo é o maior entre o preço e a avaliação"),
    C("fracao", "Fração ideal", "OBJETO: fração ideal de {rcv_fracao} do imóvel desta matrícula.",
      campos=[Campo("rcv_fracao", "Fração ideal transmitida (ex.: 50% ou 1/2)")]),
    C("itbi", "ITBI", {"Recolhido": "ITBI recolhido pela guia nº {rcv_itbi_guia}, no valor de R$ {rcv_itbi_valor}.",
                       "Imunidade/isenção": "ITBI: reconhecida a {rcv_itbi_dispensa} pela Fazenda Municipal, conforme {rcv_itbi_doc}."},
      fixa=True, variante="rcv_itbi_situacao", fundamento="CTN, art. 134, VI; LRP, art. 289",
      campos=[Campo("rcv_itbi_situacao", "Situação do ITBI", "opcoes", opcoes=["Recolhido", "Imunidade/isenção"]),
              Campo("rcv_itbi_guia", "Nº da guia do ITBI", quando=("rcv_itbi_situacao", "Recolhido")),
              Campo("rcv_itbi_valor", "Valor do ITBI (R$)", "dinheiro", quando=("rcv_itbi_situacao", "Recolhido")),
              Campo("rcv_itbi_dispensa", "Imunidade ou isenção (qual)", quando=("rcv_itbi_situacao", "Imunidade/isenção")),
              Campo("rcv_itbi_doc", "Documento da Fazenda que a reconheceu", quando=("rcv_itbi_situacao", "Imunidade/isenção"))]),
    C("rural", "Dados do imóvel rural", "Imóvel rural: CCIR nº {rcv_ccir}; CIB/NIRF nº {rcv_cib}; CAR nº {rcv_car}.", fixa=True, quando=("zona", "Rural"),
      fundamento="Lei 4.947/1966, art. 22; Lei 9.393/1996, art. 21; Lei 12.651/2012",
      campos=[Campo("rcv_ccir", "CCIR", de=("@matricula.ccir", "{}")), Campo("rcv_cib", "CIB/NIRF"), Campo("rcv_car", "CAR", de=("@matricula.car", "{}"))]),
    C("cnib", "Consulta à CNIB", "Consultada a CNIB em {rcv_cnib_data}, código {rcv_cnib_codigo}, com resultado negativo para os transmitentes.", fixa=True,
      fundamento="CNN, art. 320-F (consignar o resultado da consulta)",
      campos=[Campo("rcv_cnib_data", "Data da consulta à CNIB", "data"), Campo("rcv_cnib_codigo", "Código (hash) da consulta")]),
    C("usufruto", "Reserva de usufruto", "Reservou o(a) transmitente para si o usufruto vitalício do imóvel, objeto de registro autônomo nesta data.",
      fundamento="Código Civil, arts. 1.390 a 1.411; LRP, art. 167, I, 7"),
    C("condicao", "Condição resolutiva / pacto", "Consta do título a seguinte condição/pacto: {rcv_condicao}.",
      fundamento="Código Civil, arts. 127, 474 e 505 a 508",
      campos=[Campo("rcv_condicao", "Condição resolutiva, retrovenda ou outro pacto adjeto", "area", largura="inteira")]),
    C("doi", "DOI", "DOI emitida pelo tabelião lavrador do título.", fundamento="IN RFB 1.112/2010"),
    C("complemento", "Complemento", "{texto_registro}", fundamento="Texto livre do registrador, revisado pelo oficial"),
]

RI_AV = [
    C("abertura", "Abertura", "AV-{sequencia}/{matricula} – Prot. nº {prenotacao}.", fixa=True),
    C("corpo", "Averbação", {
        "Construção": ("CONSTRUÇÃO. A requerimento de {interessado}, averba-se a construção de {avc_descricao}, com {area_construida} m² de área construída, "
                       "que recebeu o nº {avc_numero}, conforme habite-se nº {habite_se} expedido pela Prefeitura Municipal em {avc_habite_data} e "
                       "{cnd_inss}. Valor atribuído à obra: R$ {avc_valor}."),
        "Casamento / divórcio / óbito": ("ALTERAÇÃO DE ESTADO CIVIL. Averba-se, à vista de {avs_certidao}, que o(a) proprietário(a) {interessado} {avs_fato} "
                                         "em {avs_data}{avs_complemento}."),
        "Cancelamento de ônus": ("CANCELAMENTO. Fica cancelado o registro {avo_ref}, relativo a {avo_onus}, em virtude de {avo_motivo}, "
                                 "conforme {avo_documento}."),
        "Alteração de denominação/logradouro": ("ALTERAÇÃO DE LOGRADOURO. Averba-se, à vista de {avl_documento}, que o logradouro onde se situa o imóvel, "
                                                "antes denominado {avl_antigo}, passou a denominar-se {avl_novo}{avl_numero}."),
        "Outra": "{texto_averbacao}",
        "*": "{texto_averbacao}",
    }, fixa=True, variante="especie", fundamento=f"{LRP}, arts. 167, II, 246 e 247-A",
      campos=[Campo("avc_descricao", "Descrição da construção (ex.: uma casa residencial de alvenaria com 2 quartos…)", "area", largura="inteira",
                    quando=("especie", "Construção")),
              Campo("avc_numero", "Número que recebeu no logradouro", quando=("especie", "Construção")),
              Campo("avc_habite_data", "Data do habite-se", "data", quando=("especie", "Construção")),
              Campo("avc_valor", "Valor atribuído à obra (R$)", "dinheiro", quando=("especie", "Construção")),
              Campo("avs_fato", "Fato averbado", "opcoes", opcoes=["contraiu casamento", "divorciou-se", "separou-se judicialmente", "faleceu",
                                                                "teve reconhecida união estável"], quando=("especie", "Casamento / divórcio / óbito")),
              Campo("avs_data", "Data do fato", "data", quando=("especie", "Casamento / divórcio / óbito")),
              Campo("avs_certidao", "Certidão apresentada (espécie, matrícula/termo e cartório)", largura="inteira", quando=("especie", "Casamento / divórcio / óbito")),
              Campo("avs_complemento", "Complemento (ex.: “ com Fulana, sob o regime da comunhão parcial”)", obrigatorio=False, largura="inteira",
                    quando=("especie", "Casamento / divórcio / óbito")),
              Campo("avo_ref", "Registro cancelado (ex.: R-3)", quando=("especie", "Cancelamento de ônus")),
              Campo("avo_onus", "Ônus cancelado", "opcoes", opcoes=["hipoteca", "alienação fiduciária", "penhora", "usufruto", "cláusulas restritivas", "outro ônus"],
                    quando=("especie", "Cancelamento de ônus")),
              Campo("avo_motivo", "Motivo", "opcoes", opcoes=["quitação da dívida", "autorização expressa do credor", "ordem judicial", "falecimento do usufrutuário",
                                                           "renúncia"], quando=("especie", "Cancelamento de ônus")),
              Campo("avo_documento", "Documento hábil (termo de quitação, mandado, certidão de óbito…)", largura="inteira", quando=("especie", "Cancelamento de ônus")),
              Campo("avl_antigo", "Denominação antiga", quando=("especie", "Alteração de denominação/logradouro")),
              Campo("avl_novo", "Denominação atual", quando=("especie", "Alteração de denominação/logradouro")),
              Campo("avl_numero", "Novo número (ex.: “, nº 120”)", obrigatorio=False, quando=("especie", "Alteração de denominação/logradouro")),
              Campo("avl_documento", "Documento (lei/certidão da Prefeitura)", largura="inteira", quando=("especie", "Alteração de denominação/logradouro"))]),
    C("complemento", "Complemento", "{av_complemento}", campos=[Campo("av_complemento", "Texto complementar", "area", largura="inteira")]),
]

RI_MAT = [
    C("abertura", "Abertura", "MATRÍCULA Nº {numero_ato}.", fixa=True),
    C("imovel", "Imóvel", "IMÓVEL: {descricao_imovel}.", fixa=True, fundamento=f"{LRP}, art. 176, §1º, II, 3"),
    C("urbano", "Inscrição municipal", "Inscrição imobiliária municipal nº {inscricao}.", quando=("zona", "Urbano")),
    C("rural", "Dados rurais", "Imóvel rural: CCIR nº {ccir}{mat_car}{mat_geo}.", fixa=True, quando=("zona", "Rural"),
      campos=[Campo("mat_car", "CAR (ex.: “; CAR nº RN-…”)", obrigatorio=False, largura="inteira", de=("car", "; CAR nº {}")),
              Campo("mat_geo", "Certificação SIGEF (ex.: “; georreferenciado, certificação INCRA nº …”)", obrigatorio=False, largura="inteira")]),
    C("proprietarios", "Proprietário(s)", "PROPRIETÁRIO(S): {proprietarios}.", fixa=True, fundamento=f"{LRP}, art. 176, §1º, II, 4"),
    C("origem", "Registro anterior e origem", {
        "Transporte de transcrição": "REGISTRO ANTERIOR: {registro_anterior}, transportado para esta matrícula.",
        "Desmembramento": "REGISTRO ANTERIOR: {registro_anterior}. Matrícula aberta por desmembramento, conforme {mat_doc_origem}; a área remanescente permanece na matrícula de origem.",
        "Unificação": "REGISTRO ANTERIOR: {registro_anterior}. Matrícula aberta por unificação dos imóveis ali descritos, conforme {mat_doc_origem}, encerrando-se as matrículas unificadas.",
        "*": "REGISTRO ANTERIOR: {registro_anterior}.",
    }, fixa=True, variante="origem", fundamento=f"{LRP}, arts. 176, §1º, II, 5, 233 e 234",
      campos=[Campo("mat_doc_origem", "Documento que autoriza (requerimento, planta, aprovação municipal)", largura="inteira",
                    quando=("origem", ("Desmembramento", "Unificação")))]),
]

RI_NOTA = [
    C("cab", "Cabeçalho", "Examinado o título prenotado sob o nº {prenotacao}, foram verificadas as exigências abaixo, formuladas de uma só vez:", fixa=True,
      fundamento=f"{LRP}, art. 198"),
    C("itbi", "ITBI não comprovado", "Apresentar a guia de recolhimento do ITBI quitada, ou o reconhecimento de imunidade/isenção pela Fazenda Municipal (CTN, art. 134, VI; LRP, art. 289)."),
    C("continuidade", "Quebra da continuidade", "O(a) transmitente não figura como titular do imóvel na matrícula, onde consta {nd_titular}. Apresentar o título anterior para registro prévio (LRP, arts. 195 e 237).",
      campos=[Campo("nd_titular", "Titular que consta na matrícula", largura="inteira", de=("@matricula.proprietarios", "{}"))]),
    C("especialidade", "Divergência na descrição do imóvel", "A descrição do imóvel no título diverge da matrícula: {nd_divergencia}. Retificar o título ou promover a retificação do registro (LRP, arts. 176, 212, 213 e 225).",
      campos=[Campo("nd_divergencia", "Divergência encontrada", "area", largura="inteira")]),
    C("qualificacao", "Qualificação incompleta das partes", "Completar a qualificação de {nd_parte}: {nd_faltante} (LRP, art. 176, §1º, III, 2).",
      campos=[Campo("nd_parte", "Parte"), Campo("nd_faltante", "O que falta (estado civil, regime, CPF, endereço…)", largura="inteira")]),
    C("outorga", "Outorga conjugal", "Apresentar a anuência do cônjuge de {nd_outorga_parte} ou comprovar regime que a dispense (Código Civil, art. 1.647).",
      campos=[Campo("nd_outorga_parte", "Parte casada")]),
    C("rural", "Documentos do imóvel rural", "Apresentar CCIR quitado e prova de quitação do ITR dos últimos 5 anos (Lei 4.947/1966, art. 22; Lei 9.393/1996, art. 21){nd_geo}.",
      campos=[Campo("nd_geo", "Georreferenciamento (ex.: “, e certificação do georreferenciamento no SIGEF – LRP, art. 176, §§3º e 4º”)", obrigatorio=False, largura="inteira")]),
    C("indisponibilidade", "Indisponibilidade (CNIB)", "Consta indisponibilidade de bens de {nd_indisp_nome} na CNIB (protocolo {nd_indisp_prot}), que impede o registro até o seu levantamento (CNN, art. 320-F).",
      campos=[Campo("nd_indisp_nome", "Atingido pela indisponibilidade"), Campo("nd_indisp_prot", "Protocolo da ordem")]),
    C("judicial", "Título judicial", "Apresentar certidão de trânsito em julgado e {nd_judicial} (LRP, art. 221, IV; CN TJRN, art. 291).",
      campos=[Campo("nd_judicial", "Peças faltantes (ex.: cálculo do imposto, formal completo)", largura="inteira")]),
    C("representacao", "Representação", "Comprovar os poderes de {nd_repr} (procuração/ato constitutivo atualizado, com certidão de vigência) (Código Civil, arts. 115 a 120 e 661).",
      campos=[Campo("nd_repr", "Representante / representado", largura="inteira")]),
    C("emolumentos", "Complementação de emolumentos", "Depositar o complemento de emolumentos de R$ {nd_complemento}, conforme cálculo anexo (LRP, art. 206-A; Lei Estadual de custas).",
      campos=[Campo("nd_complemento", "Valor do complemento (R$)", "dinheiro")]),
    C("outras", "Outras exigências", "{exigencias}", campos=[Campo("exigencias", "Outras exigências (uma por linha, cada uma com fundamento legal)", "area", largura="inteira")]),
    C("prazo", "Prazo e direitos", ("Prazo para cumprimento: {prazo_cumprimento} dias úteis, dentro da vigência da prenotação (LRP, art. 205). Não se conformando, "
                                    "o interessado poderá requerer a suscitação de dúvida ao juízo competente (LRP, art. 198)."), fixa=True),
]

# =========================================================================== REGISTRO CIVIL DAS PESSOAS NATURAIS

RCPN_NASC = [
    C("corpo", "Assento", ("Aos {data_hoje}, nesta serventia, lavro o registro de {reg_nome}, do sexo {sexo}, nascido(a) em {data_nascimento}{nas_hora}, "
                           "em {local_nascimento}."), fixa=True, fundamento=f"{LRP}, art. 54",
      campos=[Campo("nas_hora", "Hora (ex.: “, às 10h15”)", obrigatorio=False, de=("hora_nascimento", ", às {}"))]),
    C("naturalidade", "Naturalidade", "Naturalidade: {nas_naturalidade}, por opção do declarante.", fixa=True,
      fundamento=f"{LRP}, art. 54, §4º (Lei 13.484/2017: município do nascimento ou de residência da mãe)",
      campos=[Campo("nas_naturalidade", "Naturalidade (município do nascimento ou da residência da mãe)")]),
    C("filiacao", "Filiação", "Filiação: {mae}, {mae_qualificacao}; {pai}, {pai_qualificacao}. Avós maternos: {avo_materno} e {avo_materna}. Avós paternos: {avo_paterno} e {avo_paterna}.", fixa=True, quando=("pai_presente", "Sim")),
    C("filiacao_mae", "Filiação materna", "Filiação: {mae}, {mae_qualificacao}. Avós maternos: {avo_materno} e {avo_materna}.", fixa=True, quando=("pai_presente", "Não")),
    C("dnv", "DNV", {"Sim": "Declaração de Nascido Vivo nº {dnv}.",
                     "Não": "Sem DNV, o nascimento foi atestado pelas testemunhas {nas_testemunhas}."},
      fixa=True, variante="tem_dnv", fundamento=f"{LRP}, arts. 54, 10º e 54, §3º",
      campos=[Campo("nas_testemunhas", "Testemunhas (nome e CPF de duas)", largura="inteira", quando=("tem_dnv", "Não"))]),
    C("declarante", "Declarante", "Declarante: {declarante}, CPF {declarante_doc}.", fixa=True, fundamento=f"{LRP}, art. 52"),
    C("gemeos", "Gêmeos", "O(A) registrado(a) é gêmeo(a) de {nas_gemeo}, nascido(a) às {nas_gemeo_hora}.", fundamento=f"{LRP}, art. 63",
      campos=[Campo("nas_gemeo", "Nome do(a) irmão(ã) gêmeo(a)"), Campo("nas_gemeo_hora", "Hora do nascimento do(a) gêmeo(a)")]),
    C("tardio", "Registro tardio", "Registro tardio feito mediante requerimento assinado por {nas_tardio_req} e duas testemunhas ({nas_tardio_test}), nos termos do CNN.",
      quando=("registro_tardio", "Sim"), fixa=True, fundamento=f"{LRP}, art. 46; CNN (registro tardio de nascimento)",
      campos=[Campo("nas_tardio_req", "Requerente"), Campo("nas_tardio_test", "Testemunhas (nomes e CPF)", largura="inteira")]),
    C("averiguacao", "Averiguação oficiosa de paternidade", "Sem paternidade estabelecida, a mãe {nas_averig}, remetendo-se o termo ao juiz para averiguação oficiosa.",
      quando=("pai_presente", "Não"), fixa=True, fundamento="Lei 8.560/1992, art. 2º",
      campos=[Campo("nas_averig", "Indicação do suposto pai", "opcoes", opcoes=["indicou o suposto pai, cujos dados constam de termo apartado",
                                                                                 "declarou não desejar indicar o suposto pai"])]),
    C("cpf", "CPF emitido no ato", "Inscrito(a) no CPF sob o nº {nas_cpf}, gerado no ato do registro.", fundamento="Prov. CNJ 63/2017 (CNN)",
      campos=[Campo("nas_cpf", "CPF gerado", "cpf")]),
]

RCPN_OBITO = [
    C("corpo", "Assento", ("Aos {data_hoje}, nesta serventia, lavro o registro de óbito de {fal_nome}{obi_cpf_txt}, {obi_qualificacao}, filho(a) de {fal_pai} e de {fal_mae}, falecido(a) em {data_obito}"
                           "{obi_hora}, em {local_obito}."), fixa=True, fundamento=f"{LRP}, art. 80",
      campos=[Campo("obi_cpf_txt", "CPF (ex.: “, CPF 000.000.000-00”)", obrigatorio=False, de=("fal_cpf", ", CPF {}")),
              Campo("obi_qualificacao", "Qualificação (sexo, idade, estado civil, profissão, naturalidade e domicílio)", "area", largura="inteira", pessoal=True),
              Campo("obi_hora", "Hora (ex.: “, às 3h”)", obrigatorio=False)]),
    C("causa", "Causa e atestado", "Causa da morte: {causa}, conforme Declaração de Óbito nº {do_numero}, firmada por {medico}.", fixa=True,
      fundamento=f"{LRP}, arts. 77 e 80, 9º"),
    C("sem_medico", "Óbito sem assistência médica", "Sem médico no local, o óbito foi atestado pelas testemunhas {obi_testemunhas}, que presenciaram ou verificaram a morte.",
      fundamento=f"{LRP}, art. 77", campos=[Campo("obi_testemunhas", "Duas testemunhas (nome e CPF)", largura="inteira")]),
    C("conjuge", "Cônjuge", "Era {obi_estado} de {obi_conjuge}.", fundamento=f"{LRP}, art. 80, 4º",
      campos=[Campo("obi_estado", "Situação", "opcoes", opcoes=["casado(a)", "viúvo(a)", "convivente em união estável"]), Campo("obi_conjuge", "Nome do cônjuge/companheiro(a)")]),
    C("filhos", "Filhos", "Deixou filhos: {obi_filhos}.", fundamento=f"{LRP}, art. 80, 7º",
      campos=[Campo("obi_filhos", "Nomes e idades dos filhos", "area", largura="inteira")]),
    C("bens", "Bens e testamento", "{obi_bens}. {obi_testamento}.", fixa=True, fundamento=f"{LRP}, art. 80, 5º e 6º",
      campos=[Campo("obi_bens", "Bens", "opcoes", opcoes=["Deixou bens", "Não deixou bens", "Ignora-se se deixou bens"]),
              Campo("obi_testamento", "Testamento", "opcoes", opcoes=["Deixou testamento conhecido", "Não deixou testamento conhecido"])]),
    C("eleitor", "Eleitor / benefícios", "Era eleitor(a), título nº {obi_titulo}{obi_beneficio}.", fundamento=f"{LRP}, art. 80, 12º e 80, parágrafo único",
      campos=[Campo("obi_titulo", "Título de eleitor"), Campo("obi_beneficio", "Benefício do INSS (ex.: “; NB 123…”)", obrigatorio=False)]),
    C("sepultamento", "Sepultamento / cremação", {"Não": "Sepultamento no {sepultamento}.",
                                                  "Sim": "Será cremado(a) no {sepultamento}, {obi_cremacao}."},
      fixa=True, variante="cremacao", fundamento=f"{LRP}, art. 77, §2º",
      campos=[Campo("obi_cremacao", "Base da cremação", "opcoes", opcoes=["por vontade manifestada em vida, atestado o óbito por dois médicos",
                                                                         "por vontade da família, atestado o óbito por dois médicos",
                                                                         "mediante autorização judicial (morte violenta)"], quando=("cremacao", "Sim"))]),
    C("fora_prazo", "Fora do prazo", "Registro feito fora do prazo legal, mediante {obi_tardio}.", quando=("fora_prazo", "Sim"), fixa=True,
      fundamento=f"{LRP}, arts. 78 e 79; CN TJRN",
      campos=[Campo("obi_tardio", "Fundamento (requerimento com testemunhas / autorização judicial)", largura="inteira")]),
    C("declarante", "Declarante", "Declarante: {declarante}, CPF {declarante_doc}.", fixa=True, fundamento=f"{LRP}, art. 79"),
]

RCPN_CAS = [
    C("corpo", "Assento", ("Aos {data_celebracao}, perante {celebrante}, contraíram casamento {n1_nome}, CPF {n1_cpf}, {n1}, filho(a) de {n1_pai} e de {n1_mae}, e {n2_nome}, CPF {n2_cpf}, {n2}, filho(a) de {n2_pai} e de {n2_mae}, "
                           "habilitados conforme certificado de {data_habilitacao}, precedido de edital publicado em {data_edital}."), fixa=True,
      fundamento=f"{LRP}, art. 70; Código Civil, arts. 1.525 a 1.535"),
    C("regime", "Regime de bens", {"Comunhão parcial": "Regime de bens: comunhão parcial (Código Civil, art. 1.640).",
                                   "Separação obrigatória": "Regime de bens: separação obrigatória, por {cas_motivo_sep} (Código Civil, art. 1.641).",
                                   "*": "Regime de bens: {regime}, conforme pacto antenupcial lavrado em {pacto}, a ser registrado no Registro de Imóveis do domicílio (Código Civil, art. 1.657)."},
      fixa=True, variante="regime", fundamento=f"{LRP}, art. 70, 7º",
      campos=[Campo("cas_motivo_sep", "Motivo da separação obrigatória", "opcoes", opcoes=["ser o(a) nubente maior de 70 anos", "depender de suprimento judicial",
                                                                                         "causa suspensiva (Código Civil, art. 1.523)"], quando=("regime", "Separação obrigatória"))]),
    C("nomes", "Nomes adotados", "Os cônjuges passam a assinar: {nome_apos}.", fixa=True, fundamento=f"{LRP}, art. 70, 8º; Código Civil, art. 1.565, §1º"),
    C("testemunhas", "Testemunhas", "Testemunhas: {testemunhas}.", fixa=True, fundamento="Código Civil, art. 1.534"),
    C("procuracao", "Casamento por procuração", "O(A) nubente {cas_proc_nubente} foi representado(a) por {cas_proc_nome}, com poderes especiais outorgados por {cas_proc_inst}.",
      fundamento="Código Civil, art. 1.542 (instrumento público, eficácia de 90 dias)",
      campos=[Campo("cas_proc_nubente", "Nubente representado"), Campo("cas_proc_nome", "Procurador(a)"),
              Campo("cas_proc_inst", "Procuração (tabelionato, livro, folha e data)", largura="inteira")]),
    C("religioso", "Efeitos civis do religioso", "Casamento religioso celebrado em {data_celebracao} por {celebrante}, registrado com efeitos civis a requerimento de {cas_rel_req}.",
      quando=("religioso", "Sim"), fixa=True, fundamento="Código Civil, arts. 1.515 e 1.516; LRP, arts. 71 a 75",
      campos=[Campo("cas_rel_req", "Requerente do registro")]),
    C("suprimento", "Consentimento / suprimento", "Nubente entre 16 e 18 anos, com {cas_suprimento}.", quando=("menor_16_18", "Sim"), fixa=True,
      fundamento="Código Civil, arts. 1.517 a 1.520",
      campos=[Campo("cas_suprimento", "Consentimento ou suprimento", "opcoes", opcoes=["consentimento de ambos os pais/representantes", "suprimento judicial"])]),
]

RCPN_AV = [
    C("cab", "Cabeçalho", "AVERBAÇÃO à margem do termo {termo_ref}, Livro {livro_ref}, folha {folha_ref}, de {registrado}:", fixa=True),
    C("corpo", "Averbação", {
        "Divórcio": "Averba-se o DIVÓRCIO do casal, decretado/formalizado por {titulo}{rav_nome_volta}.",
        "Reconhecimento de paternidade/maternidade": ("Averba-se o RECONHECIMENTO de {rav_tipo_filiacao} feito por {rav_reconhecente}, por {titulo}; "
                                                      "o(a) registrado(a) passa a chamar-se {rav_novo_nome}."),
        "Alteração de prenome (LRP art. 56)": "Averba-se a ALTERAÇÃO DO PRENOME, a requerimento pessoal do(a) registrado(a), maior de 18 anos, de {rav_antes} para {rav_depois}, nos termos do art. 56 da LRP.",
        "Alteração de sobrenome (LRP art. 57)": "Averba-se a ALTERAÇÃO DE SOBRENOME, de {rav_antes} para {rav_depois}, com fundamento no art. 57 da LRP ({rav_hipotese}).",
        "Alteração de gênero": "Averba-se, a requerimento do(a) registrado(a), a alteração do prenome de {rav_antes} para {rav_depois} e do gênero para {rav_genero}, nos termos do CNN.",
        "Retificação administrativa (LRP art. 110)": "Averba-se a RETIFICAÇÃO do assento para constar {rav_depois} onde constou {rav_antes}, nos termos do art. 110 da LRP.",
        "Outra": "{texto}",
    }, fixa=True, variante="especie", fundamento=f"{LRP}, arts. 29, §1º, 56, 57, 97 a 110",
      campos=[Campo("rav_nome_volta", "Nome após o divórcio (ex.: “, voltando a cônjuge a usar o nome de solteira Maria Silva”)", obrigatorio=False, largura="inteira",
                    quando=("especie", "Divórcio")),
              Campo("rav_tipo_filiacao", "Filiação reconhecida", "opcoes", opcoes=["paternidade", "maternidade", "paternidade socioafetiva", "maternidade socioafetiva"],
                    quando=("especie", "Reconhecimento de paternidade/maternidade")),
              Campo("rav_reconhecente", "Quem reconhece (nome e qualificação)", largura="inteira", quando=("especie", "Reconhecimento de paternidade/maternidade")),
              Campo("rav_novo_nome", "Nome do registrado após a averbação", largura="inteira", quando=("especie", "Reconhecimento de paternidade/maternidade")),
              Campo("rav_antes", "Como constava", largura="inteira", quando=("especie", ("Alteração de prenome (LRP art. 56)", "Alteração de sobrenome (LRP art. 57)",
                                                                                         "Alteração de gênero", "Retificação administrativa (LRP art. 110)"))),
              Campo("rav_depois", "Como passa a constar", largura="inteira", quando=("especie", ("Alteração de prenome (LRP art. 56)", "Alteração de sobrenome (LRP art. 57)",
                                                                                                 "Alteração de gênero", "Retificação administrativa (LRP art. 110)"))),
              Campo("rav_hipotese", "Hipótese do art. 57 (ex.: inclusão de sobrenome familiar)", quando=("especie", "Alteração de sobrenome (LRP art. 57)")),
              Campo("rav_genero", "Gênero", "opcoes", opcoes=["feminino", "masculino"], quando=("especie", "Alteração de gênero"))]),
    C("avos", "Avós acrescidos (reconhecimento)", {
        "paternidade": "Acrescentam-se os avós paternos: {rav_avo_paterno} e {rav_avo_paterna}.",
        "paternidade socioafetiva": "Acrescentam-se os avós paternos: {rav_avo_paterno} e {rav_avo_paterna}.",
        "*": "Acrescentam-se os avós maternos: {rav_avo_materno} e {rav_avo_materna}."},
      variante="rav_tipo_filiacao", quando=("especie", "Reconhecimento de paternidade/maternidade"), fundamento=f"{LRP}, art. 54, 3º",
      campos=[Campo("rav_avo_paterno", "Avô paterno", obrigatorio=False, quando=("rav_tipo_filiacao", ("paternidade", "paternidade socioafetiva"))),
              Campo("rav_avo_paterna", "Avó paterna", obrigatorio=False, quando=("rav_tipo_filiacao", ("paternidade", "paternidade socioafetiva"))),
              Campo("rav_avo_materno", "Avô materno", obrigatorio=False, quando=("rav_tipo_filiacao", ("maternidade", "maternidade socioafetiva"))),
              Campo("rav_avo_materna", "Avó materna", obrigatorio=False, quando=("rav_tipo_filiacao", ("maternidade", "maternidade socioafetiva")))]),
    C("sigilo", "Sigilo", "Esta averbação não constará das certidões de breve relato, salvo requerimento do(a) registrado(a) ou ordem judicial.",
      fundamento="CNN (alteração de gênero e reconhecimento: sigilo das informações)"),
    C("comunicacao", "Comunicações", "Feitas as comunicações aos órgãos competentes e anotações nos assentos correlatos ({rav_anotacoes}).",
      fundamento=f"{LRP}, art. 106; CNN", campos=[Campo("rav_anotacoes", "Assentos/órgãos comunicados", largura="inteira")]),
]

# =========================================================================== PROTESTO

PROT_INT = [
    C("cab", "Intimação", ("Fica {devedor_nome}, CPF/CNPJ {devedor_doc}, INTIMADO(A) a, no prazo de 3 (três) dias úteis contados da protocolização ({data_protocolo}), "
                           "pagar, aceitar ou devolver o título abaixo, ou dar as razões da recusa, sob pena de protesto."), fixa=True,
      fundamento="Lei 9.492/1997, arts. 12 e 14"),
    C("titulo", "Título", "Título: {especie} nº {numero_titulo}, valor R$ {valor_titulo}, vencimento {vencimento}. Apresentante/credor: {credor}.", fixa=True,
      fundamento="Lei 9.492/1997, art. 14, §2º"),
    C("edital", "Intimação por edital", "Intimação feita por edital, afixado no tabelionato e publicado, por {motivo_edital}.", quando=("forma_intimacao", "Edital"), fixa=True,
      fundamento="Lei 9.492/1997, art. 15"),
    C("valores", "Valores para pagamento", "Valor a pagar: título R$ {valor_titulo}, acrescido dos emolumentos e despesas de R$ {pi_despesas}{pi_meio}.",
      fundamento="Lei 9.492/1997, art. 19",
      campos=[Campo("pi_despesas", "Emolumentos e despesas (R$)", "dinheiro"), Campo("pi_meio", "Meio de pagamento (ex.: “, por boleto/PIX anexo”)", obrigatorio=False)]),
    C("postergacao", "Emolumentos postergados", "Os emolumentos serão pagos pelo devedor no ato do pagamento ou do cancelamento, conforme a postergação prevista no CN TJRN.",
      quando=("postergar", "Sim"), fixa=True, fundamento="CN TJRN, arts. 615-A e 615-B"),
    C("aviso", "Aviso de efeitos", "O protesto será comunicado à CENPROT e às entidades de proteção ao crédito, nos termos da lei.", fundamento="Lei 9.492/1997, arts. 29 e 41-A"),
    C("atendimento", "Local e horário", "Atendimento: {pi_endereco}, das {pi_horario}.", campos=[Campo("pi_endereco", "Endereço do tabelionato", largura="inteira", de=("@serventia.endereco", "{}")),
                                                                                             Campo("pi_horario", "Horário de atendimento", de=("@serventia.horario_funcionamento", "{}"))]),
]

PROT_LAV = [
    C("cab", "Protesto", ("Certifico que o título adiante descrito, protocolizado sob o nº {protocolo_titulo} em {data_protocolo}, foi PROTESTADO por falta de {pl_motivo}, "
                          "decorrido o prazo legal após a intimação de {devedor_nome}, CPF/CNPJ {devedor_doc}, residente em {devedor_endereco}, feita em {data_intimacao}."),
      fixa=True, fundamento="Lei 9.492/1997, arts. 21 e 22, I e VII",
      campos=[Campo("pl_motivo", "Motivo do protesto", "opcoes", opcoes=["pagamento", "aceite", "devolução"])]),
    C("titulo", "Título", "Título: {especie} nº {numero_titulo}, valor R$ {valor_titulo}, vencimento {vencimento}; apresentante: {credor}, CPF/CNPJ {credor_doc}.", fixa=True,
      fundamento="Lei 9.492/1997, art. 22, II e III"),
    C("forma_intimacao", "Certidão da intimação", "A intimação foi feita {pl_forma}.", fixa=True, fundamento="Lei 9.492/1997, art. 22, IV",
      campos=[Campo("pl_forma", "Forma da intimação", "opcoes", opcoes=["pessoalmente", "por carta com aviso de recebimento", "por meio eletrônico", "por edital"])]),
    C("resposta", "Resposta do devedor", "O devedor respondeu à intimação: {pl_resposta}.", campos=[Campo("pl_resposta", "O que o devedor respondeu")]),
    C("coobrigados", "Endossantes / avalistas", "Constam como coobrigados: {pl_coobrigados}.", fundamento="Lei 9.492/1997, art. 22, V",
      campos=[Campo("pl_coobrigados", "Endossantes e avalistas indicados", largura="inteira")]),
    C("falimentar", "Protesto para fins falimentares", "Protesto tirado para fins falimentares, identificada a pessoa que recebeu a intimação: {pl_recebedor}.",
      fundamento="Lei 11.101/2005, art. 94, §3º; Súmula 361/STJ", campos=[Campo("pl_recebedor", "Quem recebeu a intimação")],
      quando=("especie", ("Duplicata mercantil", "Duplicata de serviço", "Nota promissória", "Cheque", "Letra de câmbio", "Contrato/confissão de dívida"))),
    C("cda", "Certidão de Dívida Ativa", "Título apresentado pela Fazenda Pública como CDA nº {numero_titulo}, inscrição {pl_inscricao}.",
      fundamento="Lei 9.492/1997, art. 1º, parágrafo único", campos=[Campo("pl_inscricao", "Nº da inscrição em dívida ativa")],
      quando=("especie", "CDA – Certidão de Dívida Ativa")),
]

PROT_CANC = [
    C("corpo", "Cancelamento", {
        "Carta de anuência do credor": "CANCELADO o protesto lavrado em {livro_ref}, contra {devedor_nome}, CPF/CNPJ {devedor_doc}, à vista de carta de anuência do credor, CPF/CNPJ {credor_doc}, com firma reconhecida{pc_anuente}.",
        "Título original": "CANCELADO o protesto lavrado em {livro_ref}, contra {devedor_nome}, CPF/CNPJ {devedor_doc}, mediante a apresentação do título original protestado, que fica arquivado.",
        "Ordem judicial": "CANCELADO o protesto lavrado em {livro_ref}, contra {devedor_nome}, CPF/CNPJ {devedor_doc}, em cumprimento à ordem judicial do processo nº {processo}, {pc_juizo}.",
        "Pagamento pela CENPROT": "CANCELADO o protesto lavrado em {livro_ref}, contra {devedor_nome}, CPF/CNPJ {devedor_doc}, em razão do pagamento comprovado pela CENPROT.",
    }, fixa=True, variante="fundamento_canc", fundamento="Lei 9.492/1997, art. 26",
      campos=[Campo("pc_anuente", "Quem assinou a anuência (ex.: “, firmada por Fulano, representante”)", obrigatorio=False, largura="inteira",
                    quando=("fundamento_canc", "Carta de anuência do credor")),
              Campo("pc_juizo", "Juízo (ex.: “1ª Vara Cível de Assú”)", quando=("fundamento_canc", "Ordem judicial"))]),
    C("requerente", "Requerente", "Requerido por {requerente_canc}.", fixa=True),
    C("emolumentos", "Emolumentos", "Pagos os emolumentos devidos pelo cancelamento{pc_post}.", fundamento="CN TJRN, arts. 615-A e 615-B",
      campos=[Campo("pc_post", "Complemento (ex.: “, inclusive os postergados do apontamento”)", obrigatorio=False, largura="inteira")]),
    C("cenprot", "Comunicação", "Comunicado o cancelamento à CENPROT e às entidades de proteção ao crédito.", fixa=True, fundamento="Lei 9.492/1997, art. 41-A"),
]

# =========================================================================== RTD

RTD_REG = [
    C("corpo", "Registro", "Registrado sob o nº {numero_ato} no Livro {livro} ({livro_tipo}): {natureza} – {descricao}. Partes: {partes}. Páginas: {paginas}.", fixa=True,
      fundamento=f"{LRP}, arts. 127, 142 e 143"),
    C("finalidade", "Finalidade", {"Eficácia contra terceiros": "Registro para valer contra terceiros, nos termos do art. 129 da LRP.",
                                   "Conservação": "Registro facultativo para fins de conservação (LRP, art. 127, VII), sem atribuir eficácia ao conteúdo.",
                                   "Prova de data": "Registro para prova da data do documento e de suas obrigações (LRP, art. 127, I)."},
      fixa=True, variante="rtd_finalidade", campos=[Campo("rtd_finalidade", "Finalidade do registro", "opcoes",
                                                          opcoes=["Eficácia contra terceiros", "Conservação", "Prova de data"])]),
    C("valor", "Valor", "Valor declarado: R$ {valor_documento}."),
    C("traducao", "Documento estrangeiro", "Documento em língua estrangeira registrado com a tradução de {rtd_tradutor}.", fundamento=f"{LRP}, arts. 129, 6º e 148",
      quando=("natureza", "Documento estrangeiro traduzido"), fixa=True, campos=[Campo("rtd_tradutor", "Tradutor público (nome e matrícula na Junta)", largura="inteira")]),
    C("extrato", "Registro por extrato", "Registrado por extrato, ficando o original/cópia arquivado na serventia.", quando=("livro_tipo", "Por extrato (Livro C)"), fixa=True,
      fundamento=f"{LRP}, art. 128"),
    C("domicilio", "Domicílio das partes", "Partes domiciliadas em {rtd_domicilio}.", fundamento=f"{LRP}, art. 130 (registro no domicílio das partes)",
      campos=[Campo("rtd_domicilio", "Município(s) de domicílio das partes")]),
]

RTD_NOTIF = [
    C("cab", "Certidão", "CERTIFICO que, para cumprimento da notificação de {notificante} a {notificado}, registrada sob o nº {numero_ato}, diligenciei ao endereço {endereco}", fixa=True),
    C("resultado", "Resultado", {
        "Notificado pessoalmente": "e, em {data_diligencia}, às {rn_hora}, NOTIFIQUEI pessoalmente o(a) destinatário(a), que recebeu a contrafé e exarou o ciente.",
        "Recusou-se a receber": "e, em {data_diligencia}, às {rn_hora}, o(a) destinatário(a), identificado(a), RECUSOU-SE a receber e a assinar, ficando ciente do conteúdo.",
        "Não encontrado": "e, após {rn_tentativas} diligências, em dias e horários diferentes, a última em {data_diligencia}, NÃO ENCONTREI o(a) destinatário(a): {rn_motivo}.",
        "Em diligência": "estando a diligência em andamento.",
    }, fixa=True, variante="resultado", fundamento=f"{LRP}, arts. 160 e 161",
      campos=[Campo("rn_hora", "Hora da entrega", quando=("resultado", ("Notificado pessoalmente", "Recusou-se a receber"))),
              Campo("rn_tentativas", "Nº de tentativas", "numero", quando=("resultado", "Não encontrado")),
              Campo("rn_motivo", "Motivo (mudou-se, endereço inexistente, ausente…)", quando=("resultado", "Não encontrado"))]),
    C("terceiro", "Recebido por terceiro", "A notificação foi recebida por {rn_terceiro}, que se comprometeu a entregá-la ao destinatário.",
      campos=[Campo("rn_terceiro", "Quem recebeu (nome, documento e vínculo – ex.: porteiro)", largura="inteira")]),
    C("eletronica", "Notificação eletrônica", "Notificação também encaminhada por meio eletrônico a {rn_email}, com confirmação de leitura em {rn_leitura}.",
      fundamento="CNN (notificação eletrônica em RTD)", campos=[Campo("rn_email", "E-mail/canal"), Campo("rn_leitura", "Data da confirmação", "data")]),
    C("resumo", "Resumo do conteúdo", "Conteúdo resumido: {conteudo}.", fixa=True),
]

# =========================================================================== RCPJ

RCPJ_CONST = [
    C("corpo", "Registro", "Registrada sob o nº {numero_ato} no Livro A a pessoa jurídica {denominacao} ({tipo_pj}), com sede em {sede}.", fixa=True,
      fundamento=f"{LRP}, arts. 114 e 120"),
    C("fins", "Fins e duração", "Fins: {objeto}. Prazo de duração: {prazo}.", fixa=True, fundamento=f"{LRP}, art. 120, I"),
    C("fundo", "Fundo social", "Fundo social: {pj_fundo}.", fixa=True, fundamento=f"{LRP}, art. 120, I", campos=[Campo("pj_fundo", "Fundo social (ou “não há”)")]),
    C("administracao", "Administração e representação", "Administração e representação: {pj_representacao}. Diretoria: {administradores}.", fixa=True,
      fundamento=f"{LRP}, art. 120, II", campos=[Campo("pj_representacao", "Modo de administração e representação ativa/passiva, judicial e extrajudicial", "area", largura="inteira")]),
    C("reforma", "Reforma do estatuto", "O estatuto é reformável quanto à administração: {pj_reforma}.", fixa=True, fundamento=f"{LRP}, art. 120, III",
      campos=[Campo("pj_reforma", "Reformável? Como (quórum)")]),
    C("responsabilidade", "Responsabilidade dos membros", "Os membros {pj_responde} subsidiariamente pelas obrigações sociais.", fixa=True, fundamento=f"{LRP}, art. 120, IV",
      campos=[Campo("pj_responde", "Responsabilidade subsidiária", "opcoes", opcoes=["não respondem", "respondem"])]),
    C("extincao", "Extinção e patrimônio", "Em caso de extinção, o patrimônio terá o seguinte destino: {pj_destino}.", fixa=True, fundamento=f"{LRP}, art. 120, V; Código Civil, art. 61",
      campos=[Campo("pj_destino", "Condições de extinção e destino do patrimônio", "area", largura="inteira")]),
    C("fundadores", "Fundadores", "Fundadores/instituidores: {pj_fundadores}.", fixa=True, fundamento=f"{LRP}, art. 120, VI",
      campos=[Campo("pj_fundadores", "Nomes dos fundadores/instituidores", "area", largura="inteira", pessoal=True)]),
    C("advogado", "Visto de advogado", "Ato constitutivo visado pelo(a) advogado(a) {pj_advogado}.", fundamento="Lei 8.906/1994, art. 1º, §2º (dispensado para ME/EPP)",
      campos=[Campo("pj_advogado", "Advogado(a) e OAB")]),
    C("mp", "Aprovação do Ministério Público", "Estatuto aprovado pelo Ministério Público (Curadoria de Fundações), conforme {pj_mp}.", quando=("tipo_pj", "Fundação"), fixa=True,
      fundamento="Código Civil, arts. 65 e 66", campos=[Campo("pj_mp", "Ato de aprovação do MP")]),
]

RCPJ_AV = [
    C("cab", "Averbação", "AVERBAÇÃO no registro nº {registro_ref} de {denominacao}, CNPJ {cnpj}:", fixa=True),
    C("corpo", "Conteúdo", {
        "Eleição/posse de diretoria": "Averba-se a ata da assembleia de {pa_data_ata}, que elegeu e deu posse à diretoria para o mandato de {pa_mandato}: {pa_diretoria}.",
        "Alteração estatutária": "Averba-se a alteração do estatuto aprovada em assembleia de {pa_data_ata}, que modificou: {resumo}.",
        "Mudança de sede": "Averba-se a mudança da sede para {pa_nova_sede}, aprovada em assembleia de {pa_data_ata}.",
        "Dissolução": "Averba-se a DISSOLUÇÃO da entidade, aprovada em assembleia de {pa_data_ata}, com destinação do patrimônio a {pa_destino}.",
        "Outra": "{resumo}",
    }, fixa=True, variante="especie", fundamento=f"{LRP}, art. 121; Código Civil, arts. 45 e 59",
      campos=[Campo("pa_data_ata", "Data da assembleia/ata", "data", quando=("especie", ("Eleição/posse de diretoria", "Alteração estatutária", "Mudança de sede", "Dissolução"))),
              Campo("pa_mandato", "Mandato (de … a …)", quando=("especie", "Eleição/posse de diretoria")),
              Campo("pa_diretoria", "Diretoria (nome e cargo)", "area", largura="inteira", quando=("especie", "Eleição/posse de diretoria"), pessoal=True),
              Campo("pa_nova_sede", "Nova sede (endereço completo)", largura="inteira", quando=("especie", "Mudança de sede")),
              Campo("pa_destino", "Destino do patrimônio", largura="inteira", quando=("especie", "Dissolução"))]),
    C("quorum", "Quórum", "Deliberação tomada com o quórum estatutário: {pa_quorum}.", fundamento="Código Civil, art. 59, parágrafo único",
      campos=[Campo("pa_quorum", "Quórum verificado (presentes e votos)")]),
    C("lista", "Lista de presença", "Acompanha a ata a lista de presença, arquivada.", fundamento="CN TJRN (RCPJ)"),
]
