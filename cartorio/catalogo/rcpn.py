"""Registro Civil das Pessoas Naturais."""
from __future__ import annotations

from datetime import date, timedelta

from .. import validacao as v
from .base import Campo, Central, Etapa, Requisito, S, TipoAto, regra_data_nao_futura

LRP = "Lei 6.015/1973 (LRP)"
CNN = "CNN (Prov. CNJ 149/2023)"
CN_RN = "CN Extrajudicial TJRN (Prov. CGJ 156/2016)"
GRATUITO = "Lei 9.534/1997 e LRP, art. 30: registro de nascimento e de óbito e a primeira certidão são gratuitos"

SIRC = Central("SIRC", "Envio ao SIRC (INSS, IBGE, Justiça Eleitoral, Receita Federal)", "até 1 dia útil (Decreto 9.929/2019)")
CRC = Central("CRC", "Comunicação à CRC / ON-RCPN", "prazo do CNN")


def _regra_nascimento(d: dict) -> list[str]:
    erros = []
    nasc = v.ler_data(d.get("data_nascimento", ""))
    if nasc:
        if nasc > date.today():
            erros.append("Data de nascimento não pode ser futura")
        limite = 90 if d.get("distante") == "Sim" else 15
        tardio = (date.today() - nasc).days > limite
        if tardio and d.get("registro_tardio") != "Sim":
            erros.append(f"Nascimento há mais de {limite} dias: marque “registro tardio” e siga o procedimento do CNN")
    dnv = v.so_digitos(d.get("dnv", ""))
    if d.get("tem_dnv") == "Sim" and len(dnv) != 11:
        erros.append("Número da DNV deve ter 11 dígitos")
    return erros


nascimento = TipoAto(
    codigo="RCPN-NASC", atribuicao="rcpn", nome="Registro de nascimento",
    descricao="Registro no Livro A, com emissão da primeira certidão gratuita e CPF.",
    fundamento=f"{LRP}, arts. 50 a 66; Lei 12.662/2012 (DNV); {CN_RN}, arts. 127 a 151-A; {CNN} (registro tardio, CPF no registro, paternidade); Tabela TJRN 2300101",
    emolumento="2300101", livro="RCPN-LIVRO-A", motivo_isencao_lei=3, partes=("declarante_doc",),
    servicos=lambda d: [S("2300101", rotulo="Registro de nascimento com a 1ª certidão (gratuito – Lei 9.534/1997)")],
    objeto="Tipo de registro: nascimento; registrando: {reg_nome}",
    gratuito_por_lei=GRATUITO, centrais=[SIRC, CRC, Central("Receita Federal", "Inscrição no CPF do registrado (convênio RFB/ARPEN)", "no ato")],
    etapas=[
        Etapa("Registrado(a)", "", [
            Campo("reg_nome", "Nome do(a) registrado(a)", largura="inteira"),
            Campo("sexo", "Sexo", "opcoes", opcoes=["Feminino", "Masculino", "Ignorado"]),
            Campo("data_nascimento", "Data de nascimento", "data"),
            Campo("hora_nascimento", "Hora", "hora", obrigatorio=False),
            Campo("local_nascimento", "Local (hospital/domicílio) e município", largura="inteira"),
            Campo("tem_dnv", "Há DNV (Declaração de Nascido Vivo)?", "sim_nao"),
            Campo("dnv", "Nº da DNV", quando=("tem_dnv", "Sim")),
            Campo("distante", "Residência a mais de 30 km do cartório?", "sim_nao", ajuda="Amplia o prazo para 3 meses (LRP art. 50)"),
            Campo("registro_tardio", "É registro tardio?", "sim_nao"),
        ], [
            Requisito("dnv_original", "DNV original retida e arquivada", "Lei 12.662/2012", quando=("tem_dnv", "Sim")),
            Requisito("tardio_procedimento", "Registro tardio: requerimento, testemunhas e declarações do CNN", CNN, quando=("registro_tardio", "Sim")),
            Requisito("prenome", "Prenome não expõe ao ridículo", f"{LRP}, art. 55, §1º"),
        ], _regra_nascimento),
        Etapa("Filiação e declarante", "", [
            Campo("pai_presente", "Paternidade declarada pelo pai presente ou por procuração?", "sim_nao"),
            Campo("mae", "Nome da mãe", largura="metade", pessoal=True),
            Campo("mae_qualificacao", "Mãe: naturalidade, profissão e residência", largura="metade", pessoal=True),
            Campo("pai", "Nome do pai", largura="metade", pessoal=True, quando=("pai_presente", "Sim")),
            Campo("pai_qualificacao", "Pai: naturalidade, profissão e residência", largura="metade", pessoal=True, quando=("pai_presente", "Sim")),
            Campo("avo_materno", "Avô materno", largura="metade", pessoal=True, ajuda="Escreva “Ignorado” quando não for conhecido"),
            Campo("avo_materna", "Avó materna", largura="metade", pessoal=True, ajuda="Escreva “Ignorada” quando não for conhecida"),
            Campo("avo_paterno", "Avô paterno", largura="metade", pessoal=True, quando=("pai_presente", "Sim"), ajuda="Escreva “Ignorado” quando não for conhecido"),
            Campo("avo_paterna", "Avó paterna", largura="metade", pessoal=True, quando=("pai_presente", "Sim"), ajuda="Escreva “Ignorada” quando não for conhecida"),
            Campo("declarante", "Declarante (nome e relação com o registrado)", largura="inteira", pessoal=True),
            Campo("declarante_doc", "CPF do declarante", "cpf", pessoal=True),
        ], [
            Requisito("legitimidade_declarante", "Declarante legitimado na ordem legal", f"{LRP}, art. 52"),
            Requisito("identificacao", "Identificação documental do declarante e dos genitores presentes", CNN),
            Requisito("paternidade_ausente", "Sem pai declarado: oferecido o procedimento de averiguação oficiosa", "Lei 8.560/1992, art. 2º",
                      quando=("pai_presente", "Não")),
        ]),
    ],
    titulo_documento="Certidão de nascimento",
    documento="Registro de nascimento nº {numero_ato}, Livro A, folha {folha}. {reg_nome}, sexo {sexo}, nascido(a) em {data_nascimento} em {local_nascimento}. Filiação: {mae}; {pai}. Avós maternos: {avo_materno} e {avo_materna}. Avós paternos: {avo_paterno} e {avo_paterna}. DNV: {dnv}.",
)


def _regra_obito(d: dict) -> list[str]:
    erros = regra_data_nao_futura("data_obito", "Data do óbito")(d)
    ob = v.ler_data(d.get("data_obito", ""))
    limite = 90 if d.get("distante_obito") == "Sim" else 15  # LRP art. 78 remete aos prazos do art. 50 (até 3 meses se a mais de 30 km)
    if ob and (date.today() - ob).days > limite and d.get("fora_prazo") != "Sim":
        erros.append(f"Óbito há mais de {limite} dias: registro fora do prazo exige requerimento e, se for o caso, autorização (LRP art. 78 e CNN)")
    return erros


obito = TipoAto(
    codigo="RCPN-OBITO", atribuicao="rcpn", nome="Registro de óbito",
    descricao="Registro no Livro C, à vista da Declaração de Óbito (DO).",
    fundamento=f"{LRP}, arts. 77 a 88; {CN_RN}, arts. 188 a 195; {CNN}; Tabela TJRN 2300106",
    emolumento="2300106", livro="RCPN-LIVRO-C", gratuito_por_lei=GRATUITO, centrais=[SIRC, CRC], motivo_isencao_lei=3, partes=("declarante_doc",),
    servicos=lambda d: [S("2300106", rotulo="Registro de óbito com a 1ª certidão (gratuito – Lei 9.534/1997)")],
    objeto="Tipo de registro: óbito; falecido: {fal_nome}",
    etapas=[
        Etapa("Falecido(a)", "", [
            Campo("fal_nome", "Nome do(a) falecido(a)", largura="inteira"),
            Campo("fal_cpf", "CPF", "cpf", obrigatorio=False, pessoal=True),
            Campo("fal_mae", "Nome da mãe do(a) falecido(a)", pessoal=True, ajuda="Escreva “Ignorada” quando não for conhecida"),
            Campo("fal_pai", "Nome do pai do(a) falecido(a)", pessoal=True, ajuda="Escreva “Ignorado” quando não for conhecido"),
            Campo("data_obito", "Data do óbito", "data"),
            Campo("local_obito", "Local do óbito", largura="inteira"),
            Campo("causa", "Causa da morte (conforme DO)", largura="inteira"),
            Campo("do_numero", "Nº da Declaração de Óbito (DO)"),
            Campo("medico", "Médico atestante (nome e CRM)"),
            Campo("sepultamento", "Local de sepultamento/cremação"),
            Campo("deixou_bens", "Deixou bens? / Deixou testamento? / Filhos?", largura="inteira", obrigatorio=False),
            Campo("cremacao", "Haverá cremação?", "sim_nao"),
            Campo("distante_obito", "Local do óbito a mais de 30 km do cartório?", "sim_nao", ajuda="Amplia o prazo para 3 meses (LRP arts. 50 e 78)"),
            Campo("fora_prazo", "Registro fora do prazo legal?", "sim_nao"),
        ], [
            Requisito("do_original", "DO original assinada por médico retida", f"{LRP}, art. 77"),
            Requisito("cremacao", "Cremação: atestado por dois médicos ou autorização judicial em morte violenta", f"{LRP}, art. 77, §2º",
                      quando=("cremacao", "Sim")),
        ], _regra_obito),
        Etapa("Declarante", "", [
            Campo("declarante", "Declarante (nome e relação com o falecido)", largura="inteira", pessoal=True),
            Campo("declarante_doc", "CPF do declarante", "cpf", pessoal=True),
        ], [Requisito("declarante_legitimo", "Declarante legitimado", f"{LRP}, art. 79")]),
    ],
    titulo_documento="Certidão de óbito",
    documento="Registro de óbito nº {numero_ato}, Livro C, folha {folha}. Faleceu {fal_nome} em {data_obito}, em {local_obito}. Causa: {causa}. DO nº {do_numero}, atestado por {medico}. Sepultamento: {sepultamento}. Declarante: {declarante}.",
)


def _regra_nubentes(d: dict) -> list[str]:
    erros = []
    c1, c2 = v.so_digitos(d.get("n1_cpf", "")), v.so_digitos(d.get("n2_cpf", ""))
    if c1 and c1 == c2:
        erros.append("Os dois nubentes não podem ter o mesmo CPF: confira a identificação de cada um")
    if (d.get("n1_nome") or "").strip().lower() and (d.get("n1_nome") or "").strip().lower() == (d.get("n2_nome") or "").strip().lower():
        erros.append("Os dois nubentes não podem ter o mesmo nome completo")
    return erros


def _regra_habilitacao(d: dict) -> list[str]:
    """Ordem do processo: edital (publicidade) → certificado de habilitação → celebração (LRP art. 67, §§1º e 5º; CC art. 1.532)."""
    erros = []
    ed = v.ler_data(d.get("data_edital", ""))
    hab = v.ler_data(d.get("data_habilitacao", ""))
    if ed and ed > date.today():
        erros.append("A data da publicação do edital não pode ser futura")
    if hab and hab > date.today():
        erros.append("A data do certificado de habilitação não pode ser futura")
    if ed and hab and hab < ed:
        erros.append("O certificado de habilitação não pode ser anterior à publicação do edital")
    return erros


def _regra_casamento(d: dict) -> list[str]:
    erros = _regra_habilitacao(d)
    hab = v.ler_data(d.get("data_habilitacao", ""))
    cel = v.ler_data(d.get("data_celebracao", ""))
    if hab and cel:
        if cel < hab:
            erros.append("Celebração não pode ser anterior ao certificado de habilitação")
        elif (cel - hab).days > 90:
            erros.append("Certificado de habilitação vencido: eficácia de 90 dias (CC art. 1.532)")
    return erros


def _servicos_casamento(d: dict) -> list[dict]:
    """Manual SIEX 2.7, Tabela 4: o edital (2300103) e a certidão de casamento (2300108, casamento=1) referenciam o selo da habilitação."""
    serv = [S("2300102", status=55, rotulo="Habilitação e lavratura do termo de casamento", extra={"dataDeCasamento": d.get("data_celebracao", "")}),
            S("2300103", status=55, rotulo="Edital de proclamas", ref_primeiro=True)]
    if d.get("pedido_dispensa") == "Sim":
        serv.append(S("2300104", rotulo="Pedido de dispensa / suplementação de idade", ref_primeiro=True))
    serv.append(S("2300108", status=55, rotulo="Certidão de casamento", ref_primeiro=True,
                  extra={"casamento": 1, "dataDeCasamento": d.get("data_celebracao", "")}))
    return serv


casamento = TipoAto(
    codigo="RCPN-CAS", atribuicao="rcpn", nome="Habilitação e registro de casamento",
    descricao="Processo de habilitação, publicação do edital eletrônico, celebração e registro no Livro B.",
    fundamento=(f"Código Civil, arts. 1.511 a 1.570; {LRP}, arts. 67 a 76 (red. Lei 14.382/2022); {CN_RN}, arts. 152 a 163 e 121-B (selos do casamento "
                "vinculados ao selo da habilitação); Tabela TJRN 2300102, 2300103, 2300104 e 2300108"),
    emolumento="2300102", livro="RCPN-LIVRO-B", centrais=[CRC, SIRC], partes=("n1_cpf", "n2_cpf"), gratuidades=[3],
    servicos=lambda d: _servicos_casamento(d),
    objeto="Tipo de registro: casamento; nubentes: {n1_nome} e {n2_nome}",
    etapas=[
        Etapa("Nubentes", "", [
            Campo("n1_nome", "Nome do(a) nubente 1", largura="inteira"),
            Campo("n1_cpf", "CPF do(a) nubente 1", "cpf", pessoal=True),
            Campo("n1_mae", "Nome da mãe do(a) nubente 1", pessoal=True),
            Campo("n1_pai", "Nome do pai do(a) nubente 1", pessoal=True, ajuda="Escreva “Ignorado” quando não for conhecido"),
            Campo("n1", "Nubente 1: nascimento, estado civil e endereço", "area", largura="inteira", pessoal=True),
            Campo("n2_nome", "Nome do(a) nubente 2", largura="inteira"),
            Campo("n2_cpf", "CPF do(a) nubente 2", "cpf", pessoal=True),
            Campo("n2_mae", "Nome da mãe do(a) nubente 2", pessoal=True),
            Campo("n2_pai", "Nome do pai do(a) nubente 2", pessoal=True, ajuda="Escreva “Ignorado” quando não for conhecido"),
            Campo("n2", "Nubente 2: nascimento, estado civil e endereço", "area", largura="inteira", pessoal=True),
            Campo("pedido_dispensa", "Há pedido de dispensa de edital, de consentimento ou suplemento de idade?", "sim_nao"),
            Campo("menor_16_18", "Algum nubente entre 16 e 18 anos?", "sim_nao"),
            Campo("nome_apos", "Nomes adotados após o casamento", largura="inteira"),
        ], [
            Requisito("certidoes", "Certidões de nascimento/casamento com averbações atualizadas", "Código Civil, art. 1.525, I e V"),
            Requisito("declaracao_testemunhas", "Declaração de duas testemunhas sobre a inexistência de impedimento", "Código Civil, art. 1.525, III"),
            Requisito("autorizacao_pais", "Autorização dos pais/representantes", "Código Civil, arts. 1.517 e 1.525, II", quando=("menor_16_18", "Sim")),
            Requisito("impedimentos", "Ausência de impedimentos (CC art. 1.521) e causas suspensivas analisadas", "Código Civil, arts. 1.521 a 1.524"),
        ], _regra_nubentes),
        Etapa("Habilitação e edital", "", [
            Campo("regime", "Regime de bens", "opcoes", opcoes=["Comunhão parcial", "Comunhão universal", "Separação convencional", "Separação obrigatória", "Participação final nos aquestos"]),
            Campo("pacto", "Escritura de pacto antenupcial (livro/folha/tabelionato)", quando=("regime", ("Comunhão universal", "Separação convencional", "Participação final nos aquestos"))),
            Campo("data_edital", "Data da publicação eletrônica do edital", "data"),
            Campo("data_habilitacao", "Data do certificado de habilitação", "data"),
        ], [
            Requisito("edital", "Edital publicado em meio eletrônico", f"{LRP}, art. 67, §1º (Lei 14.382/2022)"),
            Requisito("pacto_ok", "Pacto antenupcial por escritura pública", "Código Civil, art. 1.653",
                      quando=("regime", ("Comunhão universal", "Separação convencional", "Participação final nos aquestos"))),
            Requisito("sep_obrigatoria", "Hipótese de separação obrigatória verificada (CC art. 1.641, observado o STF Tema 1.236)", "Código Civil, art. 1.641",
                      obrigatorio=False),
        ], _regra_habilitacao),
        Etapa("Celebração", "", [
            Campo("data_celebracao", "Data da celebração", "data"),
            Campo("celebrante", "Celebrante (juiz de paz / autoridade religiosa)", largura="inteira"),
            Campo("testemunhas", "Testemunhas (duas, ou quatro se edifício particular/analfabeto)", largura="inteira", pessoal=True),
            Campo("religioso", "Casamento religioso com efeitos civis?", "sim_nao"),
        ], [
            Requisito("celebracao", "Celebração com as formalidades legais e manifestação de vontade", "Código Civil, arts. 1.533 a 1.535"),
            Requisito("religioso_prazo", "Religioso: registro requerido em até 90 dias da celebração", "Código Civil, art. 1.516, §1º", quando=("religioso", "Sim")),
        ], _regra_casamento),
    ],
    titulo_documento="Certidão de casamento",
    documento="Registro de casamento nº {numero_ato}, Livro B, folha {folha}. Contraíram casamento em {data_celebracao}: {n1_nome} ({n1}), filho(a) de {n1_pai} e de {n1_mae}, e {n2_nome} ({n2}), filho(a) de {n2_pai} e de {n2_mae}, sob o regime de {regime}. Celebrante: {celebrante}. Testemunhas: {testemunhas}. Nomes adotados: {nome_apos}.",
)

averbacao_rc = TipoAto(
    codigo="RCPN-AV", atribuicao="rcpn", nome="Averbação no registro civil",
    descricao="Divórcio, reconhecimento de paternidade, alteração de prenome/gênero, retificação etc.",
    fundamento=f"{LRP}, arts. 29, §1º, 56, 57, 97 a 105, 110; {CN_RN}, arts. 215 a 217 (retificações); {CNN} (alteração de nome e gênero, paternidade socioafetiva); Tabela TJRN 2300110",
    emolumento="2300110", centrais=[CRC, SIRC], partes=("requerente_doc",), gratuidades=[3],
    servicos=lambda d: [S("2300110", rotulo="Averbação (inclui certidão)")],
    objeto="Tipo de registro: averbação de {especie}; registrado: {registrado}",
    etapas=[
        Etapa("Averbação", "", [
            Campo("registrado", "Nome do registrado", largura="inteira"),
            Campo("requerente_doc", "CPF do requerente", "cpf", pessoal=True),
            Campo("livro_ref", "Livro"), Campo("folha_ref", "Folha"), Campo("termo_ref", "Termo / matrícula"),
            Campo("especie", "Espécie", "opcoes", opcoes=["Divórcio", "Reconhecimento de paternidade/maternidade", "Alteração de prenome (LRP art. 56)",
                                                         "Alteração de sobrenome (LRP art. 57)", "Alteração de gênero", "Retificação administrativa (LRP art. 110)", "Outra"]),
            Campo("titulo", "Título que embasa a averbação (sentença, escritura, requerimento)", largura="inteira"),
            Campo("texto", "Texto da averbação", "area", largura="inteira", quando=("especie", "Outra")),
        ], [
            Requisito("titulo_habil", "Título hábil apresentado (mandado, escritura, requerimento conforme o caso)", LRP),
            Requisito("certidoes_prenome", "Alteração de prenome/gênero: certidões e documentos exigidos pelo CNN e comunicação aos órgãos", CNN,
                      quando=("especie", ("Alteração de prenome (LRP art. 56)", "Alteração de gênero"))),
        ]),
    ],
    titulo_documento="Certidão com averbação",
    documento="AVERBAÇÃO ({especie}) à margem do termo {termo_ref}, Livro {livro_ref}, folha {folha_ref}: {texto}. Título: {titulo}.",
)

certidao_rc = TipoAto(
    codigo="RCPN-CERT", atribuicao="rcpn", nome="Certidão de registro civil (2ª via)",
    descricao="Certidão em breve relato ou inteiro teor.",
    fundamento=f"{LRP}, arts. 16 a 21 e 30, §1º; {CN_RN}, arts. 218 a 234 (CRC); {CNN}, arts. 229 e seguintes; Tabela TJRN 2300108, 2300109 e 2300113",
    emolumento="2300108", centrais=[Central("CRC", "Pedido de certidão via CRC (e-Protocolo)", "prazo do CNN", quando=("canal", "CRC"))],
    gratuidades=[3], partes=("requerente_doc",),
    servicos=lambda d: [S({"Inteiro teor": "2300109", "Negativa": "2300113"}.get(d.get("tipo", ""), "2300108"), status=9, rotulo=f"Certidão ({d.get('tipo') or 'breve relato'})",
                          extra={"casamento": 0} if d.get("tipo") not in ("Inteiro teor", "Negativa") else None)],
    objeto="Requerente: {requerente}; pedido nº {protocolo_numero}; tipo da certidão: {especie} – {tipo}",
    etapas=[
        Etapa("Pedido", "", [
            Campo("requerente", "Requerente (nome)", largura="inteira"),
            Campo("requerente_doc", "CPF do requerente", "cpf", pessoal=True),
            Campo("especie", "Espécie", "opcoes", opcoes=["Nascimento", "Casamento", "Óbito", "Livro E"]),
            Campo("matricula_rc", "Matrícula da certidão (32 dígitos) ou livro/folha/termo", largura="inteira"),
            Campo("tipo", "Tipo", "opcoes", opcoes=["Breve relato", "Inteiro teor", "Negativa"]),
            Campo("canal", "Canal", "opcoes", opcoes=["Balcão", "CRC"]),
            Campo("restricao", "Há informação sigilosa (adoção, alteração de gênero, legitimação)?", "sim_nao"),
            Campo("data_assento", "Data do assento", "data", obrigatorio=False),
            Campo("objeto_busca", "Negativa: nome pesquisado", largura="inteira", quando=("tipo", "Negativa")),
            Campo("periodo", "Negativa: período pesquisado", quando=("tipo", "Negativa")),
            Campo("anotacoes", "Averbações/anotações à margem a constar", "area", largura="inteira", obrigatorio=False),
            Campo("conteudo", "Conteúdo conferido para a certidão (transcrição, ônus, dados do assento)", "area", largura="inteira", obrigatorio=False),
        ], [
            Requisito("inteiro_teor_legitimo", "Inteiro teor com dado sigiloso: requerente é o registrado ou há autorização judicial", f"{LRP}, art. 45; {CNN}",
                      quando=("restricao", "Sim")),
        ]),
    ],
    titulo_documento="Certidão",
    documento="CERTIFICO, em {tipo}, o registro de {especie} – {matricula_rc}.",
)

TIPOS = [nascimento, obito, casamento, averbacao_rc, certidao_rc]


# ---- minutas padronizadas com cláusulas selecionáveis (cartorio/catalogo/clausulas.py)
from . import clausulas as CL  # noqa: E402
from .minutas import etapa_minuta  # noqa: E402

for _t, _cl, _titulo, _doc in [
    (nascimento, CL.RCPN_NASC, "Minuta do assento de nascimento", "Registro de nascimento nº {numero_ato}, Livro A, folha {folha}. {clausulas_minuta}"),
    (obito, CL.RCPN_OBITO, "Minuta do assento de óbito", "Registro de óbito nº {numero_ato}, Livro C, folha {folha}. {clausulas_minuta}"),
    (casamento, CL.RCPN_CAS, "Minuta do assento de casamento", "Registro de casamento nº {numero_ato}, Livro B, folha {folha}. {clausulas_minuta}"),
    (averbacao_rc, CL.RCPN_AV, "Minuta da averbação", "{clausulas_minuta}"),
]:
    _t.etapas.append(etapa_minuta(_titulo, "Marque as cláusulas aplicáveis e preencha os dados de cada uma; o texto é gerado automaticamente.", _cl))
    _t.clausulas, _t.documento = _cl, _doc
