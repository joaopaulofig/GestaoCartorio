"""Tabelionato de Notas."""
from __future__ import annotations

from dataclasses import replace
from datetime import date

from .. import validacao as v
from .base import (SIM_NAO, Campo, Central, Etapa, Requisito, S, TipoAto, campos_pf, centavos, inteiro, maior,
                   regra_data_nao_futura, requisitos_identificacao)

CN_RN = "CN Extrajudicial TJRN (Prov. CGJ 156/2016)"
CNN = "CNN (Prov. CNJ 149/2023)"

PLD = [
    Requisito("pld_avaliacao", "Avaliação de risco PLD/FTP feita (partes, PEP, forma de pagamento, valor e atipicidade)",
              f"{CNN}, arts. 137 e seguintes (prevenção à lavagem de dinheiro); Lei 9.613/1998, art. 9º"),
    Requisito("pld_coaf", "Operação suspeita comunicada ao COAF/SISCOAF em até 24 horas, sem dar ciência às partes",
              f"{CNN}, PLD/FTP; Lei 9.613/1998, art. 11", obrigatorio=True, quando=("pld_suspeita", "Sim")),
]

ASSINATURA = [
    Requisito("leitura", "Ato lido às partes, que o acharam conforme e assinaram", "Código Civil, art. 215, §1º, VI e VII"),
    Requisito("assinatura_tabeliao", "Assinatura do tabelião ou escrevente autorizado", "Lei 8.935/1994, art. 20; Código Civil, art. 215, §1º, VII"),
]


def pf_com_genero(prefixo: str, papel: str, completo: bool = True) -> list[Campo]:
    """Qualificação da parte com o gênero, usado na concordância do texto lavrado (solteiro/solteira, vendedor/vendedora)."""
    cs = campos_pf(prefixo, papel, completo=completo)
    cs.insert(2, Campo(f"{prefixo}_genero", "Gênero (concordância no texto)", "opcoes", opcoes=["Masculino", "Feminino"], largura="terco"))
    return cs


# Na escritura e na procuração a leitura às partes e as assinaturas acontecem na lavratura: são confirmadas ao lavrar/selar
# (cartorio/servicos.py, selar), não no assistente, que é anterior à verificação da minuta e à conferência.
ASSINATURA_NA_LAVRATURA = ASSINATURA[0]


def _regra_valor_minimo(d: dict) -> list[str]:
    erros = []
    try:
        valor = v.para_centavos(d.get("valor_negocio", ""))
        venal = v.para_centavos(d.get("valor_venal", "")) if d.get("valor_venal") else 0
    except ValueError:
        return []
    if venal and valor < venal and not (d.get("justif_valor") or "").strip():
        erros.append("Valor do negócio menor que o valor fiscal/venal: informe a justificativa (base de cálculo de emolumentos e ITBI)")
    return erros


firma_semelhanca = TipoAto(
    codigo="NOT-RF-SEM", atribuicao="notas", nome="Reconhecimento de firma por semelhança",
    descricao="Confronto da assinatura do documento com a ficha-padrão arquivada na serventia.",
    fundamento=f"{CN_RN}, arts. 561 a 582 (reconhecimento de firmas); Lei 8.935/1994, art. 7º, IV; Tabela TJRN 2200569",
    emolumento="2200569", quantidade="quantidade", partes=("sig_cpf",),
    servicos=lambda d: [S("2200569", quantidade=inteiro(d, "quantidade"), rotulo="Reconhecimento de firma por semelhança")],
    objeto="Reconhecimento de firma por semelhança – Nome reconhecido: {sig_nome}",
    etapas=[
        Etapa("Signatário e documento", "Quem assinou e qual documento recebe o reconhecimento.", [
            Campo("sig_nome", "Nome do signatário", largura="inteira"),
            Campo("sig_cpf", "CPF do signatário", "cpf", pessoal=True),
            Campo("ficha_numero", "Nº da ficha-padrão de firma", "numero"),
            Campo("documento", "Documento (ex.: contrato particular de compra e venda)", largura="inteira"),
            Campo("quantidade", "Quantidade de assinaturas reconhecidas", "numero"),
        ], [
            Requisito("ficha", "Ficha-padrão do signatário localizada, com os elementos do art. 566 e assinada na presença do preposto",
                      f"{CN_RN}, arts. 563, 564 e 566"),
            Requisito("confronto", "Assinatura confrontada com o padrão da ficha e considerada semelhante", f"{CN_RN}, art. 569"),
            Requisito("sem_branco", "Documento datado e sem espaços em branco ou rasuras (é vedado reconhecer firma em documento sem data ou com campos em branco)",
                      f"{CN_RN}, art. 579"),
            Requisito("dut", "Não é transferência de veículo, que exige reconhecimento por autenticidade", f"{CN_RN}, art. 571"),
        ]),
    ],
    titulo_documento="Reconhecimento de firma",
    documento="Reconheço por SEMELHANÇA a(s) firma(s) de {sig_nome}, no documento “{documento}”. Quantidade: {quantidade}. Em testemunho da verdade.",
)

firma_autenticidade = TipoAto(
    codigo="NOT-RF-AUT", atribuicao="notas", nome="Reconhecimento de firma por autenticidade",
    descricao="Assinatura lançada na presença do tabelião/escrevente, com identificação pessoal do signatário.",
    fundamento=f"{CN_RN}, arts. 565, 571 e 571-A a 571-F; Resolução CONTRAN 809/2020 (ATPV-e); Tabela TJRN 2200569, 2200576, 2200577 e 2601598",
    emolumento="2200569", quantidade="quantidade", partes=("sig_cpf",),
    servicos=lambda d: (
        [S("2200577", quantidade=min(2, inteiro(d, "quantidade")), rotulo="Firma por autenticidade – transferência de veículo"),
         S("2200576", quantidade=min(2, inteiro(d, "quantidade")), rotulo="Termo de comparecimento (CN TJRN, art. 571, §3º)")]
        + ([S("2601598", rotulo="Comunicação eletrônica da venda ao DETRAN")] if d.get("comunicar_detran") == "Sim" else [])
        if d.get("veiculo") == "Sim" else
        [S("2200569", quantidade=inteiro(d, "quantidade"), rotulo="Reconhecimento de firma por autenticidade"),
         S("2200576", quantidade=min(2, inteiro(d, "quantidade")), rotulo="Termo de comparecimento (livro de autenticidade)")]),
    objeto="Reconhecimento de firma por autenticidade – Nome reconhecido: {sig_nome}",
    etapas=[
        Etapa("Signatário presente", "", [
            Campo("sig_nome", "Nome do signatário", largura="inteira"),
            Campo("sig_cpf", "CPF do signatário", "cpf", pessoal=True),
            Campo("sig_doc", "Documento de identidade apresentado", pessoal=True),
            Campo("ficha_numero", "Nº da ficha-padrão de firma", "numero"),
            Campo("documento", "Documento assinado", largura="inteira"),
            Campo("veiculo", "É transferência de veículo?", "sim_nao"),
            Campo("placa", "Placa / RENAVAM do veículo", quando=("veiculo", "Sim")),
            Campo("comprador", "Nome e CPF do comprador do veículo", quando=("veiculo", "Sim"), largura="inteira", pessoal=True),
            Campo("crlv", "Nº do CRLV do veículo", quando=("veiculo", "Sim"), ajuda="Tag <crlv> obrigatória no SIEX para os serviços 2200577 e 2601598"),
            Campo("comunicar_detran", "Fazer a comunicação eletrônica da venda ao DETRAN?", "sim_nao", quando=("veiculo", "Sim"),
                  ajuda="CN TJRN, arts. 571-A a 571-F (serviço 2601598)"),
            Campo("quantidade", "Quantidade de assinaturas", "numero"),
        ], [
            Requisito("presenca", "Signatário identificado por documento original e assinou na presença do tabelião/escrevente", f"{CN_RN}, art. 565"),
            Requisito("livro_autenticidade", "Termo de comparecimento lavrado no livro de reconhecimento por autenticidade, assinado pelo signatário",
                      f"{CN_RN}, art. 565"),
            Requisito("veiculo_campos", "Documento do veículo integralmente preenchido (comprador, valor, data) antes do reconhecimento",
                      f"{CN_RN}, arts. 571 e 579", quando=("veiculo", "Sim")),
            Requisito("detran", "Comunicação da venda enviada ao DETRAN/RN pelo sistema eletrônico", f"{CN_RN}, arts. 571-A a 571-F",
                      quando=("comunicar_detran", "Sim")),
        ]),
    ],
    titulo_documento="Reconhecimento de firma",
    documento="Reconheço por AUTENTICIDADE a firma de {sig_nome}, que assinou em minha presença o documento “{documento}”. Em testemunho da verdade.",
)

ESPECIES_AUTENTICACAO = {
    "Autenticação de cópia": "2200570",
    "Autenticação de cópia de documento com assinatura eletrônica": "2200572",
    "Autenticação de cópia expedida em meio digital": "2200573",
    "Autenticação de cópias eletrônicas impressas": "2200574",
}

autenticacao = TipoAto(
    codigo="NOT-AUT", atribuicao="notas", nome="Autenticação de cópia",
    descricao="Conferência da cópia com o documento original apresentado.",
    fundamento=f"{CN_RN}, arts. 583 a 593 (autenticação de cópias); Lei 8.935/1994, art. 7º, V; Tabela TJRN 2200570 a 2200574",
    emolumento="2200570", quantidade="quantidade",
    servicos=lambda d: [S(ESPECIES_AUTENTICACAO.get(d.get("especie_aut", ""), "2200570"), quantidade=inteiro(d, "quantidade"),
                          rotulo=d.get("especie_aut") or "Autenticação de cópia")],
    objeto="Autenticação – Nome do apresentante: {apresentante}",
    etapas=[
        Etapa("Documento", "", [
            Campo("apresentante", "Nome do apresentante", largura="inteira"),
            Campo("documento", "Descrição do documento original", largura="inteira"),
            Campo("especie_aut", "Espécie", "opcoes", opcoes=list(ESPECIES_AUTENTICACAO)),
            Campo("quantidade", "Quantidade de autenticações (cada face reproduzida é uma autenticação)", "numero",
                  ajuda="CN TJRN, art. 587. Num mesmo documento usa-se um selo com a quantidade (manual SIEX, tag <quantidade>)"),
        ], [
            Requisito("original", "Documento original apresentado (é vedado autenticar cópia de cópia)", f"{CN_RN}, arts. 584 e 586"),
            Requisito("conferencia", "Cópia conferida integralmente com o original", f"{CN_RN}, art. 585"),
            Requisito("nao_vedado", "Documento não é de autenticação vedada (ilegível, com rasura ou de reprodução proibida)", f"{CN_RN}, arts. 586 e 589"),
        ]),
    ],
    titulo_documento="Autenticação",
    documento="Autentico a presente cópia reprográfica ({documento}), conforme o original que me foi apresentado. Quantidade: {quantidade}.",
)

ficha_firma = TipoAto(
    codigo="NOT-FICHA", atribuicao="notas", nome="Abertura de ficha-padrão de firma",
    descricao="Cadastro do cartão de assinatura do usuário.",
    fundamento=f"{CN_RN}, arts. 563 a 566 (ficha-padrão); {CNN}, arts. 79 e seguintes (LGPD) e 145 (cadastro PLD); Tabela TJRN 2200568",
    emolumento="2200568", livro="NOT-FICHA", partes=("dep_cpf",),
    servicos=lambda d: [S("2200568", rotulo="Registro de firma (ficha-padrão)")],
    objeto="Registro de firma – Nome: {dep_nome}",
    etapas=[
        Etapa("Depositante", "Dados mínimos exigidos para a ficha.", campos_pf("dep", "depositante") + [
            Campo("dep_nascimento", "Data de nascimento", "data", pessoal=True),
            Campo("dep_mae", "Nome da mãe", pessoal=True),
            Campo("dep_pai", "Nome do pai", pessoal=True, ajuda="Escreva “Não consta” quando o pai não consta no registro"),
            Campo("dep_telefone", "Telefone (opcional, para contato)", "telefone", obrigatorio=False, pessoal=True),
        ], requisitos_identificacao("dep", "depositante") + [
            Requisito("foto", "Fotografia/biometria colhida quando o sistema dispuser do recurso", CNN, obrigatorio=False),
            Requisito("assinaturas", "Assinaturas colhidas na ficha na presença do preposto, com os elementos do art. 566", f"{CN_RN}, arts. 565 e 566"),
            Requisito("contato_consentimento", "Consentimento registrado para uso do telefone para avisos (opcional)",
                      "LGPD, art. 7º, I e art. 8º", obrigatorio=False),
        ], regra_data_nao_futura("dep_nascimento", "Data de nascimento")),
    ],
    titulo_documento="Ficha-padrão de firma",
    documento="Ficha-padrão nº {numero_ato} aberta em nome de {dep_nome}, CPF {dep_cpf}.",
)

escritura_cv = TipoAto(
    codigo="NOT-ESC-CV", atribuicao="notas", nome="Escritura pública de compra e venda de imóvel",
    descricao="Lavratura no Livro de Notas com qualificação das partes, do imóvel, do negócio e dos tributos.",
    fundamento=(f"Código Civil, arts. 108 e 215; Lei 7.433/1985; Decreto 93.240/1986; {CN_RN}, arts. 508 a 531 (escrituras), 524 (imóveis) e "
                f"532 a 541 (imóveis rurais); {CNN}, arts. 165-A, 320-F; Tabela TJRN 2200101 a 2200241"),
    emolumento="2200101-2200241", base_calculo="valor_negocio", livro="NOT-LIVRO-NOTAS", partes=("vend_cpf", "comp_cpf"),
    servicos=lambda d: [S("2200101-2200241", maior(centavos(d, "valor_negocio"), centavos(d, "valor_venal")),
                          rotulo="Escritura de compra e venda (sobre o maior entre o preço e o valor fiscal)")]
                       + ([S("2200101-2200241", centavos(d, "valor_financiado"), rotulo="Alienação fiduciária em garantia")]
                          if d.get("alienacao_fiduciaria") == "Sim" else []),
    objeto="ESCRITURA de compra e venda – Partes: {vend_nome}; {comp_nome}",
    centrais=[
        Central("CNIB", "Consulta de indisponibilidade de bens das partes alienantes", "antes da lavratura"),
        Central("DOI", "Declaração sobre Operações Imobiliárias (Receita Federal)", "até o último dia útil do mês seguinte"),
        Central("CENSEC", "Comunicação à CEP – Central de Escrituras e Procurações", "prazo do CNN"),
        Central("e-Notariado", "Ato eletrônico/videoconferência (quando a modalidade for eletrônica)", "no ato", quando=("modalidade", "Eletrônica (e-Notariado)")),
    ],
    etapas=[
        Etapa("Vendedor(es)", "Qualificação completa do alienante.", pf_com_genero("vend", "vendedor"), requisitos_identificacao("vend", "vendedor") + [
            Requisito("vend_outorga", "Outorga do cônjuge/companheiro(a) presente quando exigida pelo regime de bens", "Código Civil, art. 1.647",
                      quando=("vend_estado_civil", ("Casado(a)", "União estável")), dispensavel=True),
        ]),
        Etapa("Comprador(es)", "", pf_com_genero("comp", "comprador"), requisitos_identificacao("comp", "comprador")),
        Etapa("Imóvel", "Identificação conforme a matrícula.", [
            Campo("matricula", "Nº da matrícula", "matricula"),
            Campo("cartorio_ri", "Cartório de Registro de Imóveis", largura="inteira"),
            Campo("descricao_imovel", "Descrição do imóvel (como na matrícula)", "area", largura="inteira"),
            Campo("zona", "Imóvel urbano ou rural", "opcoes", opcoes=["Urbano", "Rural"]),
            Campo("inscricao", "Inscrição municipal", quando=("zona", "Urbano")),
            Campo("ccir", "CCIR", quando=("zona", "Rural")),
            Campo("nirf", "NIRF/CIB (ITR)", quando=("zona", "Rural")),
            Campo("car", "CAR", quando=("zona", "Rural"), obrigatorio=False),
        ], [
            Requisito("certidao_matricula", "Certidão de inteiro teor/ônus reais da matrícula com validade de 30 dias", f"Decreto 93.240/1986, art. 1º, IV; {CN_RN}, arts. 519 e 524"),
            Requisito("cnib", "Consulta à CNIB feita para os alienantes e resultado consignado no ato", f"{CNN}, arts. 320 e 320-F"),
            Requisito("docs_originais", "Documentos apresentados no original ou em cópia autenticada e arquivados", f"{CN_RN}, art. 521"),
            Requisito("rural_itr", "Comprovante de quitação do ITR dos últimos 5 exercícios e CCIR quitado", "Lei 9.393/1996, art. 21; Lei 4.947/1966, art. 22",
                      quando=("zona", "Rural")),
            Requisito("rural_geo", "Georreferenciamento certificado no SIGEF, quando exigível pelo prazo da área", "Lei 6.015/1973, art. 176, §§3º e 4º; Decreto 4.449/2002",
                      quando=("zona", "Rural"), obrigatorio=False),
            Requisito("estrangeiro", "Restrições de aquisição de imóvel rural por estrangeiro verificadas", "Lei 5.709/1971",
                      quando=("zona", "Rural"), obrigatorio=False),
            Requisito("debitos_condominio", "Declaração de inexistência de débitos condominiais (se em condomínio)", "Lei 7.433/1985, art. 2º, §2º",
                      obrigatorio=False),
        ]),
        Etapa("Negócio e tributos", "", [
            Campo("valor_negocio", "Valor do negócio (R$)", "dinheiro"),
            Campo("valor_venal", "Valor venal / de referência do ITBI (R$)", "dinheiro", obrigatorio=False),
            Campo("justif_valor", "Justificativa (se o valor for menor que o venal)", "area", obrigatorio=False, largura="inteira"),
            Campo("forma_pagamento", "Forma e meio de pagamento", "area", largura="inteira",
                  ajuda="Indique meios (PIX, TED, financiamento, espécie) – exigência do CNN art. 165-A"),
            Campo("itbi_guia", "Nº da guia/recolhimento do ITBI"),
            Campo("itbi_valor", "Valor do ITBI recolhido (R$)", "dinheiro"),
            Campo("alienacao_fiduciaria", "Há alienação fiduciária na mesma escritura?", "sim_nao",
                  ajuda="Cada negócio jurídico é um ato e recebe o seu selo (manual SIEX, tag <quantidade>; Prov. CGJ/RN 187/2019, art. 4º)"),
            Campo("valor_financiado", "Valor da dívida garantida (R$)", "dinheiro", quando=("alienacao_fiduciaria", "Sim")),
            Campo("modalidade", "Modalidade do ato", "opcoes", opcoes=["Presencial", "Eletrônica (e-Notariado)"]),
            Campo("pld_suspeita", "Há indício de operação suspeita (PLD/FTP)?", "sim_nao"),
        ], [
            Requisito("itbi", "ITBI recolhido ou reconhecida a imunidade/isenção", "CTN, art. 134, VI; legislação municipal", titulo=False, dispensavel=True),
            Requisito("cnd_federal", "Certidão conjunta federal (RFB/PGFN) do alienante PJ ou dispensa declarada", "Lei 8.212/1991, art. 47; Decreto 93.240/1986",
                      dispensavel=True),
            Requisito("meios_pagamento", "Meios de pagamento descritos na escritura", f"{CNN}, art. 165-A"),
        ] + PLD, _regra_valor_minimo),
        Etapa("Minuta e declarações", "Revise a minuta gerada. A leitura às partes e as assinaturas são confirmadas na lavratura.", [
            Campo("clausulas", "Cláusulas especiais (opcional)", "area", obrigatorio=False, largura="inteira"),
        ], ASSINATURA[1:] + [
            Requisito("declaracoes", "Declarações de praxe (inexistência de ações reais/pessoais reipersecutórias, débitos) colhidas", "Decreto 93.240/1986, art. 1º, §3º"),
        ]),
    ],
    titulo_documento="Escritura pública de compra e venda",
    documento=("ESCRITURA PÚBLICA DE COMPRA E VENDA. Saibam quantos esta pública escritura virem que, nesta serventia, perante mim, "
               "compareceram as partes entre si justas e contratadas, a saber: como {vendedor_rotulo} {vend_nome}, {vend_nacionalidade}, "
               "{vend_estado_civil}, {vend_profissao}, CPF {vend_cpf}, residente em {vend_endereco}; e como {comprador_rotulo} {comp_nome}, "
               "{comp_nacionalidade}, {comp_estado_civil}, {comp_profissao}, CPF {comp_cpf}, residente em {comp_endereco}; os presentes "
               "reconhecidos como os próprios à vista dos documentos apresentados, do que dou fé. I – DO IMÓVEL: o(a) vendedor(a) declara ser "
               "senhor(a) e legítimo(a) possuidor(a) do imóvel: {descricao_imovel}, objeto da matrícula nº {matricula} do {cartorio_ri}, "
               "com a situação de ônus constante da certidão apresentada. II – DA VENDA E DO PREÇO: pela presente escritura e na melhor forma de direito, "
               "vende o imóvel ao(à) comprador(a) pelo preço certo e ajustado de R$ {valor_negocio}, pago da seguinte forma: {forma_pagamento}, "
               "do qual dá plena e geral quitação, transmitindo-lhe desde já toda a posse, domínio, direito e ação sobre o imóvel e "
               "obrigando-se a fazer esta venda sempre boa, firme e valiosa e a responder pela evicção. III – DOS TRIBUTOS E CERTIDÕES: "
               "ITBI recolhido pela guia {itbi_guia}, no valor de R$ {itbi_valor}; foram apresentadas as certidões exigidas pela Lei "
               "7.433/1985 e pelo Decreto 93.240/1986, e consultada a Central Nacional de Indisponibilidade de Bens. IV – DAS DECLARAÇÕES: "
               "o(a) vendedor(a) declara, sob as penas da lei, que não há ações reais ou pessoais reipersecutórias relativas ao imóvel nem "
               "outros ônus reais além dos constantes da certidão da matrícula. Emitida a DOI. {clausulas} "
               "Assim o disseram, do que dou fé, e me pediram que lavrasse esta escritura, que, lida e achada conforme, aceitam e assinam. "
               "Livro {livro}, folha {folha}."),
)


# ---------------------------------------------------------------- escritura de doação
CLAUSULAS_DOACAO = [
    ("doacao_adiantamento", "Sim", "A doação é feita como adiantamento da legítima do(a) donatário(a), devendo o bem vir à colação no "
     "inventário do(a) doador(a) (CC, arts. 544 e 2.002)."),
    ("doacao_adiantamento", "Não", "A doação sai da parte disponível do(a) doador(a), com dispensa de colação (CC, arts. 2.005 e 2.006)."),
    ("doacao_reserva_usufruto", "Sim", "O(A) doador(a) reserva para si o usufruto vitalício do imóvel, que se extinguirá com o seu "
     "falecimento, consolidando-se então a propriedade plena no(a) donatário(a) (CC, arts. 1.390 e 1.410)."),
    ("doacao_inalienabilidade", "Sim", "O imóvel fica gravado com a cláusula de inalienabilidade vitalícia, que implica "
     "impenhorabilidade e incomunicabilidade (CC, art. 1.911)."),
    ("doacao_impenhorabilidade", "Sim", "O imóvel fica gravado com a cláusula de impenhorabilidade."),
    ("doacao_incomunicabilidade", "Sim", "O imóvel fica gravado com a cláusula de incomunicabilidade, não se comunicando ao cônjuge "
     "ou companheiro(a) do(a) donatário(a)."),
    ("doacao_reversao", "Sim", "Estipula-se a cláusula de reversão: se o(a) doador(a) sobreviver ao(à) donatário(a), o imóvel voltará "
     "ao seu patrimônio (CC, art. 547)."),
]


def clausulas_doacao(d: dict) -> str:
    out = [txt for campo, val, txt in CLAUSULAS_DOACAO if d.get(campo) == val]
    justa = str(d.get("doacao_justa_causa") or "").strip().rstrip(".")
    if justa and any(d.get(c) == "Sim" for c in ("doacao_inalienabilidade", "doacao_impenhorabilidade", "doacao_incomunicabilidade")):
        out.append(f"Justa causa das cláusulas restritivas sobre a legítima: {justa} (CC, art. 1.848).")
    return " ".join(out)


escritura_doacao = TipoAto(
    codigo="NOT-ESC-DOA", atribuicao="notas", nome="Escritura pública de doação de imóvel",
    descricao="Doação com ou sem reserva de usufruto, adiantamento de legítima e cláusulas restritivas geradas a partir das opções.",
    fundamento=(f"Código Civil, arts. 108, 215, 538 a 564, 1.848 e 2.002 a 2.006; Lei 7.433/1985; Lei Estadual RN 5.887/1989 (ITCD); "
                f"{CN_RN}, arts. 508 a 531; {CNN}, art. 320-F; Tabela TJRN 2200101 a 2200241"),
    emolumento="2200101-2200241", base_calculo="valor_negocio", livro="NOT-LIVRO-NOTAS", partes=("vend_cpf", "comp_cpf"),
    servicos=lambda d: [S("2200101-2200241", maior(centavos(d, "valor_negocio"), centavos(d, "valor_venal")), rotulo="Escritura de doação")],
    objeto="ESCRITURA de doação – Partes: {vend_nome}; {comp_nome}",
    centrais=[
        Central("CNIB", "Consulta de indisponibilidade de bens do(a) doador(a)", "antes da lavratura"),
        Central("DOI", "Declaração sobre Operações Imobiliárias (Receita Federal)", "até o último dia útil do mês seguinte"),
        Central("CENSEC", "Comunicação à CEP – Central de Escrituras e Procurações", "prazo do CNN"),
    ],
    etapas=[
        Etapa("Doador(es)", "Qualificação completa de quem doa.", pf_com_genero("vend", "doador"), requisitos_identificacao("vend", "doador") + [
            Requisito("vend_outorga", "Anuência do cônjuge/companheiro(a) quando exigida pelo regime de bens", "Código Civil, arts. 1.647, IV",
                      quando=("vend_estado_civil", ("Casado(a)", "União estável")), dispensavel=True),
        ]),
        Etapa("Donatário(s)", "", pf_com_genero("comp", "donatário"), requisitos_identificacao("comp", "donatário")),
        Etapa("Imóvel", escritura_cv.etapas[2].descricao, escritura_cv.etapas[2].campos, escritura_cv.etapas[2].requisitos),
        Etapa("Doação e ITCD", "Cada opção marcada gera a sua cláusula na minuta.", [
            Campo("valor_negocio", "Valor atribuído ao imóvel (R$)", "dinheiro"),
            Campo("valor_venal", "Valor venal / de avaliação do ITCD (R$)", "dinheiro", obrigatorio=False),
            Campo("justif_valor", "Justificativa (se o valor for menor que o venal)", "area", obrigatorio=False, largura="inteira"),
            Campo("itbi_guia", "Nº da guia/recolhimento do ITCD (SET/RN)"),
            Campo("itbi_valor", "Valor do ITCD recolhido (R$)", "dinheiro"),
            Campo("doacao_adiantamento", "É adiantamento da legítima (donatário herdeiro necessário)?", "sim_nao",
                  ajuda="“Não” = sai da parte disponível, com dispensa de colação"),
            Campo("doacao_reserva_usufruto", "Doador reserva o usufruto vitalício?", "sim_nao"),
            Campo("doacao_inalienabilidade", "Cláusula de inalienabilidade?", "sim_nao"),
            Campo("doacao_impenhorabilidade", "Cláusula de impenhorabilidade?", "sim_nao"),
            Campo("doacao_incomunicabilidade", "Cláusula de incomunicabilidade?", "sim_nao"),
            Campo("doacao_justa_causa", "Justa causa das cláusulas restritivas (exigida sobre a legítima)", "area", largura="inteira",
                  quando=("doacao_adiantamento", "Sim"), obrigatorio=False),
            Campo("doacao_reversao", "Cláusula de reversão (CC, art. 547)?", "sim_nao"),
            Campo("modalidade", "Modalidade do ato", "opcoes", opcoes=["Presencial", "Eletrônica (e-Notariado)"]),
            Campo("pld_suspeita", "Há indício de operação suspeita (PLD/FTP)?", "sim_nao"),
        ], [
            Requisito("itcd", "ITCD recolhido ou reconhecida a isenção pela SET/RN", "Lei Estadual RN 5.887/1989; CTN, art. 134, VI",
                      titulo=False, dispensavel=True),
            Requisito("doacao_universal", "Doador(a) declara reservar bens ou renda suficientes para a sua subsistência", "Código Civil, art. 548"),
            Requisito("doacao_inoficiosa", "Doação não excede a parte disponível, salvo adiantamento da legítima", "Código Civil, art. 549"),
        ] + PLD),
        Etapa("Minuta e declarações", "Revise a minuta gerada. A leitura às partes e as assinaturas são confirmadas na lavratura.", [
            Campo("clausulas", "Cláusulas especiais (opcional)", "area", obrigatorio=False, largura="inteira"),
        ], ASSINATURA[1:] + [
            Requisito("declaracoes", "Declarações de praxe (inexistência de ações reais/pessoais reipersecutórias, débitos) colhidas", "Decreto 93.240/1986, art. 1º, §3º"),
        ]),
    ],
    titulo_documento="Escritura pública de doação",
    documento=("ESCRITURA PÚBLICA DE DOAÇÃO. Saibam quantos esta pública escritura virem que, nesta serventia, perante mim, compareceram "
               "as partes: como {doador_rotulo} {vend_nome}, {vend_nacionalidade}, {vend_estado_civil}, {vend_profissao}, CPF {vend_cpf}, "
               "residente em {vend_endereco}; e como {donatario_rotulo} {comp_nome}, {comp_nacionalidade}, {comp_estado_civil}, "
               "{comp_profissao}, CPF {comp_cpf}, residente em {comp_endereco}; os presentes reconhecidos como os próprios à vista dos "
               "documentos apresentados, do que dou fé. I – DO IMÓVEL: o(a) doador(a) declara ser senhor(a) e legítimo(a) possuidor(a) do "
               "imóvel: {descricao_imovel}, objeto da matrícula nº {matricula} do {cartorio_ri}, ao qual atribui o valor de R$ {valor_negocio}. "
               "II – DA DOAÇÃO: por esta escritura e por mera liberalidade, doa o imóvel ao(à) donatário(a), transmitindo-lhe a posse, o "
               "domínio, direito e ação, e declara reservar bens ou renda suficientes para a própria subsistência (CC, art. 548). "
               "{doacao_clausulas} III – DA ACEITAÇÃO: o(a) donatário(a) aceita a doação nos termos em que é feita. IV – DO ITCD: "
               "recolhido pela guia {itbi_guia}, no valor de R$ {itbi_valor}, conforme a Lei Estadual RN 5.887/1989. Consultada a Central "
               "Nacional de Indisponibilidade de Bens e emitida a DOI. {clausulas} Assim o disseram, do que dou fé, e me pediram que "
               "lavrasse esta escritura, que, lida e achada conforme, aceitam e assinam. Livro {livro}, folha {folha}."),
)

# ---------------------------------------------------------------- procuração: minuta padrão com cláusulas por poder
# Cada poder marcado no assistente gera a sua cláusula, preenchida com os dados do próprio poder. Alienar, onerar, doar,
# transigir e casar saem como poderes especiais e expressos (CC, arts. 661, §1º, e 1.542).
# (chave, rótulo, campos de detalhe, texto da cláusula com {campos})
PODERES = [
    ("judicial", "Foro em geral (ad judicia et extra)", [], (
        "representá-lo(a) em juízo ou fora dele, com a cláusula ad judicia et extra, perante qualquer juízo, instância ou tribunal, "
        "podendo propor as ações competentes e defendê-lo(a) nas contrárias, seguindo umas e outras até final decisão, usando os recursos "
        "legais e acompanhando-os (CPC, art. 105)")),
    ("judicial_especiais", "Poderes especiais do foro (receber citação, transigir, desistir...)", [], (
        "com poderes especiais e expressos para receber citação, confessar, reconhecer a procedência do pedido, transigir, desistir, "
        "renunciar ao direito sobre o qual se funda a ação, receber, dar quitação, firmar compromisso e assinar declaração de "
        "hipossuficiência econômica (CPC, art. 105, parte final)")),
    ("previdenciario", "Benefício previdenciário (INSS)", [
        Campo("pod_previdenciario_beneficio", "Benefício (espécie e, se houver, nº do benefício)", largura="inteira")], (
        "representá-lo(a) perante o Instituto Nacional do Seguro Social – INSS, em qualquer de suas agências, inclusive pelos canais "
        "eletrônicos, relativamente ao benefício {pod_previdenciario_beneficio}, podendo requerer, acompanhar processos, cumprir "
        "exigências, apresentar e retirar documentos, receber valores e dar quitação (Lei 8.213/1991, art. 109)")),
    ("publico", "Repartições públicas em geral", [], (
        "representá-lo(a) perante quaisquer repartições públicas federais, estaduais e municipais, autarquias, Receita Federal, "
        "Secretaria de Estado da Tributação do RN, Prefeituras, serventias extrajudiciais, concessionárias de serviço público e empresas "
        "privadas, podendo requerer, protocolar, assinar requerimentos e declarações, pagar tributos e taxas, obter certidões e cumprir exigências")),
    ("administrar", "Administrar bens", [], (
        "administrar os seus bens, podendo locá-los e arrendá-los pelo preço e condições que ajustar, receber aluguéis e rendas, dar "
        "recibos e quitações, rescindir contratos, pagar tributos, taxas e despesas de condomínio e contratar reparos e conservação "
        "(CC, art. 661, caput)")),
    ("bancario", "Movimentar conta bancária", [
        Campo("pod_bancario_banco", "Banco", largura="terco"),
        Campo("pod_bancario_agencia", "Agência", largura="terco"),
        Campo("pod_bancario_conta", "Conta", largura="terco")], (
        "movimentar a conta nº {pod_bancario_conta}, agência {pod_bancario_agencia}, do banco {pod_bancario_banco}, podendo depositar, "
        "sacar, emitir e endossar cheques, transferir valores, inclusive por PIX e TED, requerer saldos e extratos, cadastrar e alterar "
        "senhas e receber cartões")),
    ("vender", "Vender imóvel (poderes especiais)", [
        Campo("pod_vender_imovel", "Imóvel a vender (descrição)", "area", largura="inteira"),
        Campo("pod_vender_matricula", "Matrícula", largura="terco"),
        Campo("pod_vender_ri", "Cartório de Registro de Imóveis", largura="inteira"),
        Campo("pod_vender_preco", "Preço e condições (em branco: “pelo preço que ajustar”)", obrigatorio=False, largura="inteira")], (
        "com poderes especiais e expressos (CC, art. 661, §1º), vender o imóvel {pod_vender_imovel}, matrícula nº {pod_vender_matricula} "
        "do {pod_vender_ri}, a quem convier, {pod_vender_preco}, podendo assinar a escritura pública e os contratos necessários, receber o "
        "preço e dar quitação, transmitir posse, domínio, direito e ação, responder pela evicção, prestar declarações, recolher o ITBI, "
        "requerer o registro e assinar escrituras de retificação e ratificação")),
    ("comprar", "Comprar imóvel", [
        Campo("pod_comprar_imovel", "Imóvel a comprar (descrição, ou “qualquer imóvel”)", "area", largura="inteira")], (
        "adquirir, por compra, o imóvel {pod_comprar_imovel}, pelo preço e condições que ajustar, podendo pagar o preço, aceitar a "
        "transmissão da posse e do domínio, assinar a escritura pública, recolher tributos e requerer o registro")),
    ("onerar", "Hipotecar / alienar fiduciariamente imóvel (poderes especiais)", [
        Campo("pod_onerar_imovel", "Imóvel dado em garantia (descrição e matrícula)", "area", largura="inteira"),
        Campo("pod_onerar_credor", "Credor (opcional)", obrigatorio=False, largura="inteira")], (
        "com poderes especiais e expressos (CC, art. 661, §1º), dar em garantia, por hipoteca ou alienação fiduciária, o imóvel "
        "{pod_onerar_imovel}, {pod_onerar_credor}, podendo contrair a dívida, aceitar prazos, juros e encargos, assinar contratos e "
        "escrituras e requerer os registros")),
    ("doar", "Doar imóvel (poderes especiais)", [
        Campo("pod_doar_imovel", "Imóvel doado (descrição e matrícula)", "area", largura="inteira"),
        Campo("pod_doar_donatario", "Donatário (nome e CPF)", largura="inteira", pessoal=True)], (
        "com poderes especiais e expressos (CC, art. 661, §1º), doar a {pod_doar_donatario} o imóvel {pod_doar_imovel}, podendo assinar a "
        "escritura de doação com as cláusulas indicadas pelo(a) outorgante, recolher o ITCD e requerer o registro")),
    ("veiculo", "Vender / transferir veículo", [
        Campo("pod_veiculo_descricao", "Veículo (marca/modelo e ano)", largura="inteira"),
        Campo("pod_veiculo_placa", "Placa", largura="terco"),
        Campo("pod_veiculo_renavam", "RENAVAM", largura="terco")], (
        "vender, ceder ou transferir o veículo {pod_veiculo_descricao}, placa {pod_veiculo_placa}, RENAVAM {pod_veiculo_renavam}, a quem "
        "convier e pelo preço que ajustar, podendo assinar a autorização para transferência (ATPV-e), receber o preço e dar quitação, "
        "representá-lo(a) perante o DETRAN/RN e demais órgãos de trânsito, pagar débitos, licenciar, requerer segunda via de documentos "
        "e indicar condutor infrator")),
    ("inventario", "Inventário e partilha", [
        Campo("pod_inventario_falecido", "Falecido(a) (autor da herança)", largura="inteira")], (
        "representá-lo(a) no inventário e partilha, judicial ou extrajudicial, dos bens deixados por {pod_inventario_falecido}, podendo "
        "concordar com as declarações, avaliações e partilha, recolher o ITCD, assinar a escritura pública de inventário e partilha e, "
        "com poderes especiais e expressos, aceitar ou renunciar à herança e ceder direitos hereditários")),
    ("casamento", "Casamento (CC, art. 1.542)", [
        Campo("pod_casamento_nubente", "Nome do(a) outro(a) nubente", largura="inteira"),
        Campo("pod_casamento_regime", "Regime de bens", largura="inteira")], (
        "com poderes especiais, receber em seu nome, em casamento, {pod_casamento_nubente}, sob o regime de {pod_casamento_regime}, "
        "podendo assinar a habilitação, o termo e o assento de casamento (CC, art. 1.542; eficácia de 90 dias)")),
]


def campos_poderes() -> list[Campo]:
    out = []
    for chave, rotulo, detalhes, _ in PODERES:
        out.append(Campo(f"pod_{chave}", rotulo, "sim_nao"))
        out += [replace(c, quando=(f"pod_{chave}", "Sim")) for c in detalhes]
    return out


def clausulas_poderes(d: dict) -> str:
    """Uma cláusula numerada por poder marcado, preenchida com os dados do poder, e por fim os poderes complementares (texto livre)."""
    class Vazio(dict):
        def __missing__(self, k):
            return "________"
    dados = Vazio({k: str(val or "").strip().rstrip(".;,") for k, val in d.items()})
    dados["pod_vender_preco"] = f"pelo preço de {dados['pod_vender_preco']}" if dados.get("pod_vender_preco") else "pelo preço e condições que ajustar"
    dados["pod_onerar_credor"] = f"em favor de {dados['pod_onerar_credor']}" if dados.get("pod_onerar_credor") else "em favor de quem convier"
    itens = [texto.format_map(dados) for chave, _, _, texto in PODERES if d.get(f"pod_{chave}") == "Sim"]
    if dados.get("poderes"):
        itens.append(dados["poderes"])
    return "; ".join(f"{i}) {t}" for i, t in enumerate(itens, 1)) + "." if itens else ""


def _servicos_procuracao(d: dict) -> list[dict]:
    if d.get("finalidade") == "Previdenciária":
        return [S("2200565", rotulo="Procuração para benefício previdenciário (gratuita)")]
    if d.get("em_causa_propria") == "Sim":
        return [S("2200101-2200241", centavos(d, "valor_causa_propria"), rotulo="Procuração em causa própria")]
    serv = [S("2200556", rotulo="Procuração (até 2 outorgantes)")]
    extra = inteiro(d, "outorgantes", 1) - 2
    if extra > 0:
        serv.append(S("2200557", quantidade=extra, rotulo="Outorgante adicional"))
    return serv


procuracao = TipoAto(
    codigo="NOT-PROC", atribuicao="notas", nome="Procuração pública",
    descricao="Outorga de poderes por instrumento público.",
    fundamento=f"Código Civil, arts. 653 a 692; {CN_RN}, arts. 508 a 518; {CNN}, arts. 264 a 283 (CENSEC) e 307; Tabela TJRN 2200556, 2200557 e 2200565",
    emolumento="2200556", livro="NOT-LIVRO-PROC", partes=("out_cpf", "oud_cpf"),
    servicos=lambda d: _servicos_procuracao(d),
    objeto="Procuração – Partes: {out_nome}; {oud_nome}",
    centrais=[Central("CENSEC", "Comunicação à CEP – Central de Escrituras e Procurações", "prazo do CNN")],
    etapas=[
        Etapa("Outorgante", "", pf_com_genero("out", "outorgante"), requisitos_identificacao("out", "outorgante")),
        Etapa("Outorgado(s)", "Para o outorgado bastam nome e CPF (dados mínimos).", campos_pf("oud", "outorgado", completo=False)),
        Etapa("Poderes", "", [
            Campo("finalidade", "Finalidade", "opcoes", opcoes=["Ad judicia", "Ad negotia – geral", "Ad negotia – imóvel específico", "Previdenciária", "Veículo", "Outra"]),
            *campos_poderes(),
            Campo("poderes", "Poderes complementares (texto livre)", "area", largura="inteira", obrigatorio=False,
                  ajuda="Marque acima os poderes: cada um gera a sua cláusula na minuta. Use este campo só para o que não estiver na lista."),
            Campo("prazo_validade", "Prazo de validade (opcional)", obrigatorio=False),
            Campo("substabelecimento", "Permite substabelecer?", "sim_nao"),
            Campo("em_causa_propria", "É procuração em causa própria?", "sim_nao"),
            Campo("valor_causa_propria", "Valor do negócio (R$)", "dinheiro", quando=("em_causa_propria", "Sim"),
                  ajuda="Procuração em causa própria é cobrada como escritura com valor (Tabela TJRN 2200101 a 2200241)"),
            Campo("outorgantes", "Número de outorgantes", "numero", ajuda="Acima de 2, cobra-se cada outorgante adicional (2200557)"),
            Campo("pld_suspeita", "Há indício de operação suspeita (PLD/FTP)?", "sim_nao"),
        ], [
            Requisito("poderes_especiais", "Poderes especiais e expressos para alienar/onerar descritos, se for o caso", "Código Civil, art. 661, §1º",
                      obrigatorio=False),
            Requisito("causa_propria", "Em causa própria: preço, objeto e quitação descritos e ITBI observado", "Código Civil, art. 685",
                      quando=("em_causa_propria", "Sim")),
        ] + PLD),
        Etapa("Assinatura", "A leitura às partes e as assinaturas são confirmadas na lavratura.", [], ASSINATURA[1:]),
    ],
    titulo_documento="Procuração pública",
    documento=("PROCURAÇÃO BASTANTE QUE FAZ {out_nome}. Saibam quantos este público instrumento de procuração virem que, nesta serventia, "
               "compareceu como {outorgante_rotulo} {out_nome}, {out_nacionalidade}, {out_estado_civil}, {out_profissao}, CPF {out_cpf}, "
               "residente em {out_endereco}, reconhecido(a) como o(a) próprio(a) à vista dos documentos apresentados, do que dou fé. "
               "E, por ele(a), me foi dito que, por este instrumento, nomeia e constitui seu(sua) bastante procurador(a) {oud_nome}, "
               "CPF {oud_cpf}, a quem confere poderes para: {poderes_clausulas} {substabelecimento_clausula} {prazo_clausula} "
               "Assim o disse, do que dou fé, e me pediu que lavrasse este instrumento, que, lido e achado conforme, aceita e assina. "
               "Livro {livro}, folha {folha}."),
)


def _regra_inventario(d: dict) -> list[str]:
    erros = []
    obito = v.ler_data(d.get("data_obito", ""))
    if obito and obito > date.today():
        erros.append("Data do óbito não pode ser futura")
    return erros


inventario = TipoAto(
    codigo="NOT-INV", atribuicao="notas", nome="Inventário e partilha extrajudicial",
    descricao="Escritura de inventário e partilha com herdeiros capazes e concordes, assistidos por advogado.",
    fundamento=(f"CPC, art. 610, §§1º e 2º; Res. CNJ 35/2007 (red. Res. CNJ 571/2024); {CN_RN}, arts. 545 a 549-A; {CNN}, arts. 264 a 283 (CESDI/RCTO);"
                " Tabela TJRN 2200242 a 2200382 e 2200544 (inventário negativo)"),
    emolumento="2200242-2200382", base_calculo="monte_mor", livro="NOT-LIVRO-NOTAS", partes=("falecido_cpf",),
    gratuidades=[7],
    servicos=lambda d: [S("2200544", rotulo="Inventário negativo")] if d.get("inventario_negativo") == "Sim" else
                       [S("2200242-2200382", centavos(d, "monte_mor"), rotulo="Inventário e partilha (sobre a avaliação fiscal dos bens)")],
    objeto="ESCRITURA de inventário e partilha – Partes: espólio de {falecido_nome}; herdeiros: {herdeiros}",
    centrais=[
        Central("CENSEC", "Comunicação à CESDI (separações, divórcios e inventários)", "prazo do CNN"),
        Central("CENSEC", "Consulta ao RCTO – Registro Central de Testamentos On-line", "antes da lavratura"),
        Central("CNIB", "Consulta de indisponibilidade de bens do espólio", "antes da lavratura"),
        Central("DOI", "DOI quando houver imóveis", "até o último dia útil do mês seguinte"),
    ],
    etapas=[
        Etapa("Autor da herança", "", [
            Campo("falecido_nome", "Nome do(a) falecido(a)", largura="inteira"),
            Campo("falecido_cpf", "CPF do(a) falecido(a)", "cpf", pessoal=True),
            Campo("data_obito", "Data do óbito", "data"),
            Campo("certidao_obito", "Certidão de óbito (matrícula)", largura="inteira"),
            Campo("deixou_testamento", "Deixou testamento?", "sim_nao"),
        ], [
            Requisito("rcto", "Busca no RCTO/CENSEC feita (certidão negativa ou testamento já registrado/cumprido)", f"{CNN}, art. 271; {CN_RN}, art. 546"),
            Requisito("testamento_judicial", "Testamento com abertura/registro judicial autorizando a via extrajudicial", "CPC, art. 610; jurisprudência STJ; CNN",
                      quando=("deixou_testamento", "Sim")),
        ], _regra_inventario),
        Etapa("Herdeiros e advogado", "", [
            Campo("herdeiros", "Herdeiros, meeiro(a) e qualificação resumida (um por linha)", "area", largura="inteira", pessoal=True),
            Campo("ha_incapaz", "Há herdeiro menor ou incapaz?", "sim_nao"),
            Campo("advogado", "Advogado(a) assistente (nome e OAB)", largura="inteira"),
        ], [
            Requisito("consenso", "Todos os herdeiros concordes com a partilha", "CPC, art. 610, §1º"),
            Requisito("advogado_presente", "Partes assistidas por advogado ou defensor público, que assina o ato", "CPC, art. 610, §2º"),
            Requisito("incapaz_mp", "Com interessado incapaz: requisitos do CNN observados (quinhão ideal e manifestação do MP)", f"{CNN} (Res. CNJ 571/2024)",
                      quando=("ha_incapaz", "Sim")),
        ]),
        Etapa("Bens, dívidas e tributos", "", [
            Campo("inventario_negativo", "É inventário negativo (sem bens)?", "sim_nao"),
            Campo("bens", "Relação de bens e direitos com valores", "area", largura="inteira", quando=("inventario_negativo", "Não")),
            Campo("monte_mor", "Valor dos bens pela avaliação do ITCD (R$)", "dinheiro", quando=("inventario_negativo", "Não"),
                  ajuda="Base de cálculo: avaliação para o ITCD/ITBI (Lei 10.169/2000, art. 2º, §1º)"),
            Campo("itcd_guia", "Guia/recolhimento do ITCD (SEFAZ/RN)", obrigatorio=False),
            Campo("partilha", "Plano de partilha", "area", largura="inteira"),
        ], [
            Requisito("itcd", "ITCD recolhido ou comprovada a forma de recolhimento admitida", "Lei estadual RN do ITCD; CNN; Res. CNJ 695/2026 (não bloquear indevidamente)",
                      dispensavel=True),
            Requisito("certidoes_bens", "Certidões dos bens (matrículas, veículos, contas) apresentadas", f"{CNN}"),
            Requisito("cnd_falecido", "Certidões negativas de débitos fiscais do falecido", f"{CNN}", dispensavel=True),
        ]),
        Etapa("Leitura e assinatura", "", [], ASSINATURA),
    ],
    titulo_documento="Escritura de inventário e partilha",
    documento=("Inventário e partilha dos bens deixados por {falecido_nome}, CPF {falecido_cpf}, falecido(a) em {data_obito}. Herdeiros: {herdeiros}. "
               "Bens: {bens}. Monte-mor: R$ {monte_mor}. Partilha: {partilha}. Assistência jurídica: {advogado}. Livro {livro}, folha {folha}."),
)

divorcio = TipoAto(
    codigo="NOT-DIV", atribuicao="notas", nome="Divórcio consensual extrajudicial",
    descricao="Escritura de divórcio consensual, com ou sem partilha.",
    fundamento=f"CPC, art. 733; Res. CNJ 35/2007; {CN_RN}, art. 550; {CNN}, arts. 264 a 283 (CESDI); Tabela TJRN 2200527 a 2200543 e 2200544",
    emolumento="2200544", livro="NOT-LIVRO-NOTAS", partes=("c1_cpf", "c2_cpf"), gratuidades=[7],
    servicos=lambda d: [S("2200527-2200543", centavos(d, "valor_bens"), rotulo="Divórcio com partilha de bens")]
                       if d.get("ha_bens") == "Sim" else [S("2200544", rotulo="Divórcio sem bens")],
    objeto="ESCRITURA de divórcio – Partes: {c1_nome}; {c2_nome}",
    centrais=[Central("CENSEC", "Comunicação à CESDI", "prazo do CNN"),
              Central("CRC", "Averbação do divórcio no registro de casamento (comunicação ao RCPN)", "após a lavratura")],
    etapas=[
        Etapa("Cônjuges", "", campos_pf("c1", "cônjuge 1", completo=False) + campos_pf("c2", "cônjuge 2", completo=False) + [
            Campo("certidao_casamento", "Certidão de casamento (matrícula)", largura="inteira"),
            Campo("advogado", "Advogado(a) assistente (nome e OAB)", largura="inteira"),
        ], requisitos_identificacao("c1", "cônjuge 1") + requisitos_identificacao("c2", "cônjuge 2") + [
            Requisito("advogado", "Assistência de advogado ou defensor público", "CPC, art. 733, §2º"),
        ]),
        Etapa("Filhos, nome e partilha", "", [
            Campo("filhos_incapazes", "Há filhos menores/incapazes ou nascituro?", "sim_nao"),
            Campo("guarda_resolvida", "Guarda/alimentos já resolvidos judicialmente?", "sim_nao", quando=("filhos_incapazes", "Sim")),
            Campo("nome", "Uso do nome após o divórcio", largura="inteira"),
            Campo("ha_bens", "Há bens a partilhar?", "sim_nao"),
            Campo("valor_bens", "Valor dos bens pela avaliação do órgão tributário (R$)", "dinheiro", quando=("ha_bens", "Sim")),
            Campo("partilha", "Partilha de bens (ou declaração de não haver bens)", "area", largura="inteira"),
            Campo("pensao", "Pensão entre os cônjuges", largura="inteira"),
        ], [
            Requisito("incapazes", "Questões relativas a filhos incapazes previamente resolvidas em juízo", f"{CNN} (Res. CNJ 571/2024)",
                      quando=("filhos_incapazes", "Sim")),
            Requisito("nao_gravidez", "Declaração de inexistência de gravidez/nascituro ou observância do CNN", f"{CNN}"),
        ], lambda d: ["Com filhos incapazes, guarda e alimentos precisam estar resolvidos judicialmente"]
           if d.get("filhos_incapazes") == "Sim" and d.get("guarda_resolvida") != "Sim" else []),
        Etapa("Leitura e assinatura", "", [], ASSINATURA),
    ],
    titulo_documento="Escritura de divórcio",
    documento=("Divórcio consensual de {c1_nome}, CPF {c1_cpf}, e {c2_nome}, CPF {c2_cpf}, casados conforme {certidao_casamento}. "
               "Nome: {nome}. Partilha: {partilha}. Pensão: {pensao}. Assistência jurídica: {advogado}. Livro {livro}, folha {folha}."),
)

ata_notarial = TipoAto(
    codigo="NOT-ATA", atribuicao="notas", nome="Ata notarial",
    descricao="Constatação de fatos pelo tabelião (inclusive conteúdo digital).",
    fundamento=f"CPC, art. 384; Lei 8.935/1994, art. 7º, III; {CN_RN}, arts. 559 e 560; Tabela TJRN 2200560 e 2200561",
    emolumento="2200560", livro="NOT-LIVRO-NOTAS", partes=("sol_cpf",),
    servicos=lambda d: [S("2200561", rotulo="Ata notarial com valor financeiro declarado")] if d.get("valor_financeiro") == "Sim"
                       else [S("2200560", rotulo="Ata notarial sem conteúdo financeiro")],
    objeto="ATA NOTARIAL – Partes: {sol_nome}",
    etapas=[
        Etapa("Solicitante", "", campos_pf("sol", "solicitante", completo=False), requisitos_identificacao("sol", "solicitante")),
        Etapa("Fato constatado", "", [
            Campo("local_fato", "Local / meio (endereço, URL, aplicativo)", largura="inteira"),
            Campo("data_constatacao", "Data e hora da constatação"),
            Campo("narrativa", "Narrativa objetiva do que foi constatado", "area", largura="inteira"),
            Campo("valor_financeiro", "A ata tem valor financeiro declarado?", "sim_nao"),
        ], [
            Requisito("constatacao_pessoal", "Fato percebido diretamente pelo tabelião/escrevente, sem juízo de valor", "CPC, art. 384"),
            Requisito("evidencias", "Arquivos digitais (prints, vídeos) preservados com hash", f"{CNN}", obrigatorio=False),
        ]),
        Etapa("Leitura e assinatura", "", [], ASSINATURA[1:]),
    ],
    titulo_documento="Ata notarial",
    documento="A pedido de {sol_nome}, CPF {sol_cpf}, constatei em {data_constatacao}, em {local_fato}, o seguinte: {narrativa}. Livro {livro}, folha {folha}.",
)

testamento = TipoAto(
    codigo="NOT-TEST", atribuicao="notas", nome="Testamento público",
    descricao="Testamento lavrado pelo tabelião com duas testemunhas.",
    fundamento=f"Código Civil, arts. 1.864 a 1.867; {CN_RN}, arts. 545 a 549-A; {CNN}, art. 271 (RCTO); Tabela TJRN 2200546 a 2200550 e 2200544",
    emolumento="2200546-2200550", livro="NOT-LIVRO-NOTAS", partes=("tes_cpf",),
    servicos=lambda d: [S("2200546-2200550", centavos(d, "valor_bens"), rotulo="Testamento com bens")] if d.get("com_bens") == "Sim"
                       else [S("2200544", rotulo="Testamento sem conteúdo patrimonial")],
    objeto="TESTAMENTO – Partes: {tes_nome}",
    centrais=[Central("CENSEC", "Comunicação ao RCTO – Registro Central de Testamentos On-line", "prazo do CNN")],
    etapas=[
        Etapa("Testador", "", campos_pf("tes", "testador"), requisitos_identificacao("tes", "testador") + [
            Requisito("lucidez", "Testador em pleno discernimento, sem coação aparente", "Código Civil, arts. 1.860 e 1.857"),
        ]),
        Etapa("Testemunhas e disposições", "", [
            Campo("test1", "Testemunha 1 (nome e CPF)", largura="inteira", pessoal=True),
            Campo("test2", "Testemunha 2 (nome e CPF)", largura="inteira", pessoal=True),
            Campo("disposicoes", "Disposições de última vontade", "area", largura="inteira"),
            Campo("com_bens", "O testamento dispõe sobre bens?", "sim_nao"),
            Campo("valor_bens", "Valor estimado dos bens (R$)", "dinheiro", quando=("com_bens", "Sim")),
        ], [
            Requisito("testemunhas_idoneas", "Duas testemunhas presentes e não impedidas", "Código Civil, arts. 1.864, II, e 228"),
            Requisito("legitima", "Respeito à legítima dos herdeiros necessários verificado", "Código Civil, arts. 1.789 e 1.846"),
            Requisito("leitura_testamento", "Leitura em voz alta ao testador e às testemunhas", "Código Civil, art. 1.864, II"),
        ]),
        Etapa("Assinatura", "", [], ASSINATURA[1:]),
    ],
    titulo_documento="Testamento público",
    documento="Testamento público de {tes_nome}, CPF {tes_cpf}. Disposições: {disposicoes}. Testemunhas: {test1}; {test2}. Livro {livro}, folha {folha}.",
)

uniao_estavel = TipoAto(
    codigo="NOT-UE", atribuicao="notas", nome="Escritura declaratória de união estável",
    descricao="Declaração de união estável e do regime de bens.",
    fundamento=f"Código Civil, arts. 1.723 a 1.727; {CNN} (termos declaratórios de união estável); {CN_RN}, arts. 164 a 187 (registro no Livro E); Tabela TJRN 2200552",
    emolumento="2200552", livro="NOT-LIVRO-NOTAS", partes=("c1_cpf", "c2_cpf"),
    servicos=lambda d: [S("2200552", rotulo="Escritura declaratória (declaração em notas)")],
    objeto="ESCRITURA declaratória de união estável – Partes: {c1_nome}; {c2_nome}",
    centrais=[Central("CRC", "Registro facultativo no Livro E do RCPN", "facultativo")],
    etapas=[
        Etapa("Companheiros", "", campos_pf("c1", "companheiro(a) 1") + campos_pf("c2", "companheiro(a) 2"),
              requisitos_identificacao("c1", "companheiro(a) 1") + requisitos_identificacao("c2", "companheiro(a) 2") + [
                  Requisito("impedimentos", "Inexistência de impedimentos do art. 1.521 do CC (ressalvada separação de fato)", "Código Civil, art. 1.723, §1º")]),
        Etapa("Declaração", "", [
            Campo("inicio", "Data de início da união", "data"),
            Campo("regime_ue", "Regime de bens", "opcoes", opcoes=["Comunhão parcial", "Comunhão universal", "Separação convencional", "Separação obrigatória"]),
        ], [], regra_data_nao_futura("inicio", "Data de início")),
        Etapa("Leitura e assinatura", "", [], ASSINATURA),
    ],
    titulo_documento="Escritura de união estável",
    documento="{c1_nome}, CPF {c1_cpf}, e {c2_nome}, CPF {c2_cpf}, declaram viver em união estável desde {inicio}, sob o regime de {regime_ue}. Livro {livro}, folha {folha}.",
)

TIPOS_CERTIDAO_NOTAS = {
    "Certidão em inteiro teor / segundo traslado de escritura": "2200553",
    "Certidão resumida de escritura ou contrato": "2200554",
    "Certidão de procuração (segundo traslado)": "2200563",
    "Certidão eletrônica": "2200558",
}

certidao_notas = TipoAto(
    codigo="NOT-CERT", atribuicao="notas", nome="Certidão / traslado de ato notarial",
    descricao="Expedição de certidão ou traslado de ato do acervo.",
    fundamento=f"Lei 8.935/1994, art. 6º; {CN_RN}, art. 543; {CNN}, art. 271 (sigilo do testamento); Tabela TJRN 2200553, 2200554, 2200558 e 2200563",
    emolumento="2200553", partes=("req_doc",),
    servicos=lambda d: [S(TIPOS_CERTIDAO_NOTAS.get(d.get("tipo_certidao", ""), "2200553"), rotulo=d.get("tipo_certidao") or "Certidão")],
    objeto="Certidão de notas – Requerente: {requerente}; pedido nº {protocolo_numero}; tipo: {tipo_certidao}",
    etapas=[
        Etapa("Pedido", "", [
            Campo("livro_ref", "Livro"), Campo("folha_ref", "Folha"),
            Campo("natureza", "Natureza do ato", largura="inteira"),
            Campo("requerente", "Requerente (nome)", largura="inteira"),
            Campo("req_doc", "CPF/CNPJ do requerente", "doc", pessoal=True),
            Campo("tipo_certidao", "Tipo", "opcoes", opcoes=list(TIPOS_CERTIDAO_NOTAS)),
            Campo("e_testamento", "É testamento?", "sim_nao"),
            Campo("partes_ato", "Partes do ato (resumida)", largura="inteira", obrigatorio=False),
            Campo("anotacoes", "Averbações/anotações à margem a constar", "area", largura="inteira", obrigatorio=False),
            Campo("conteudo", "Conteúdo conferido para a certidão (transcrição, ônus, dados do assento)", "area", largura="inteira", obrigatorio=False),
        ], [
            Requisito("localizado", "Ato localizado no acervo", CN_RN),
            Requisito("testamento_sigilo", "Testamento: solicitante é o testador, ou apresentada certidão de óbito, ou ordem judicial", f"{CNN}",
                      quando=("e_testamento", "Sim")),
        ]),
    ],
    titulo_documento="Certidão",
    documento="CERTIFICO, a pedido da parte interessada, {tipo_certidao} do ato “{natureza}” lavrado no Livro {livro_ref}, folha {folha_ref}.",
)

TIPOS = [firma_semelhanca, firma_autenticidade, autenticacao, ficha_firma, escritura_cv, escritura_doacao, procuracao, inventario, divorcio,
         uniao_estavel, ata_notarial, testamento, certidao_notas]
