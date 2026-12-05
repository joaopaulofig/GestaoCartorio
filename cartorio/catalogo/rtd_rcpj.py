"""Registro de Títulos e Documentos e Registro Civil de Pessoas Jurídicas."""
from __future__ import annotations

from .base import Campo, Central, Etapa, Requisito, S, TipoAto, centavos, medida

LRP = "Lei 6.015/1973 (LRP)"
CNN = "CNN (Prov. CNJ 149/2023)"
CN_RN = "CN Extrajudicial TJRN (Prov. CGJ 156/2016)"


def _servico_rtd(d: dict) -> dict:
    if d.get("livro_tipo") == "Por extrato (Livro C)":
        return S("2500133", rotulo="Inscrição por extração (Livro C)")
    valor = centavos(d, "valor_documento")
    if valor:
        return S("2500101-2500124", valor, rotulo="Registro integral (Livro B) sobre o valor declarado")
    return S("2500125-2500132", medida(d, "paginas"), rotulo="Registro integral (Livro B) sem valor declarado, por folhas")
ONRTDPJ = Central("ONRTDPJ", "Central RTDPJ / ONRTDPJ (indicador e pedidos eletrônicos)", "conforme regulamento do Operador Nacional")

# ------------------------------------------------------------------ RTD

registro_rtd = TipoAto(
    codigo="RTD-REG", atribuicao="rtd", nome="Registro de título ou documento",
    descricao="Registro integral (Livro B) ou por extrato (Livro C) para validade contra terceiros ou conservação.",
    fundamento=f"{LRP}, arts. 127 a 131, 142 a 152; Código Civil, art. 221; {CN_RN}, arts. 235 a 248; Tabela TJRN 2500101 a 2500133",
    emolumento="2500101-2500124", base_calculo="valor_documento", livro="RTD-LIVRO-B", centrais=[ONRTDPJ], partes=("partes_docs",),
    servicos=lambda d: [_servico_rtd(d)],
    objeto="Apresentante/registrados: {partes}; documento: {natureza} – {descricao}",
    etapas=[
        Etapa("Documento", "", [
            Campo("natureza", "Natureza do documento", "opcoes", opcoes=["Contrato", "Instrumento particular de garantia", "Documento estrangeiro traduzido",
                                                                         "Contrato de alienação fiduciária de veículo", "Conservação (art. 127, VII)", "Outro"]),
            Campo("descricao", "Descrição do documento", largura="inteira"),
            Campo("partes", "Partes (nomes)", "area", largura="inteira", pessoal=True),
            Campo("partes_docs", "CPF/CNPJ das partes, separados por vírgula", largura="inteira", pessoal=True),
            Campo("valor_documento", "Valor declarado (R$)", "dinheiro", obrigatorio=False),
            Campo("paginas", "Nº de páginas", "numero"),
            Campo("livro_tipo", "Forma", "opcoes", opcoes=["Integral (Livro B)", "Por extrato (Livro C)"]),
        ], [
            Requisito("competencia", "Competência: domicílio das partes (registro para efeitos contra terceiros)", f"{LRP}, art. 130; {CN_RN}, art. 237"),
            Requisito("estrangeiro", "Documento estrangeiro com tradução juramentada e apostila/legalização", f"{LRP}, arts. 129, 6º, e 148",
                      quando=("natureza", "Documento estrangeiro traduzido")),
            Requisito("assinaturas", "Assinaturas das partes (firma reconhecida ou assinatura eletrônica qualificada, quando exigida)", f"{LRP}, art. 158; {CNN}",
                      dispensavel=True),
        ]),
    ],
    titulo_documento="Certidão de registro em RTD",
    documento="Registrado sob o nº {numero_ato} no Livro {livro} ({livro_tipo}): {natureza} – {descricao}. Partes: {partes}. Páginas: {paginas}.",
)

notificacao = TipoAto(
    codigo="RTD-NOTIF", atribuicao="rtd", nome="Notificação extrajudicial",
    descricao="Registro e entrega de notificação com certidão do resultado.",
    fundamento=f"{LRP}, art. 160; {CN_RN}, arts. 249 a 252 (notificações); {CNN} (notificação eletrônica); Tabela TJRN 2500136 e 2500139",
    emolumento="2500136", livro="RTD-LIVRO-B", partes=("notificante_doc",),
    servicos=lambda d: [S("2500136", status=73, rotulo="Notificação (inclui certidão e averbação)",
                          extra={"conteudofinanceiro": 1 if d.get("conteudo_financeiro") == "Sim" else 0})]
                       + ([S("2500139", rotulo="Diligência além da condução")] if d.get("diligencia_extra") == "Sim" else []),
    objeto="Apresentante: {notificante}; notificado: {notificado}; resultado: {resultado}",
    etapas=[
        Etapa("Notificação", "", [
            Campo("notificante", "Notificante (nome)", largura="inteira"),
            Campo("notificante_doc", "CPF/CNPJ do notificante", "doc"),
            Campo("conteudo_financeiro", "O documento anexo tem conteúdo financeiro?", "sim_nao", ajuda="Tag <conteudofinanceiro> do SIEX"),
            Campo("diligencia_extra", "Houve diligência além da condução?", "sim_nao"),
            Campo("notificado", "Notificado (nome)", largura="inteira"),
            Campo("endereco", "Endereço do notificado", largura="inteira", pessoal=True),
            Campo("conteudo", "Resumo do conteúdo", "area", largura="inteira"),
            Campo("resultado", "Resultado da diligência", "opcoes", opcoes=["Notificado pessoalmente", "Recusou-se a receber", "Não encontrado", "Em diligência"]),
            Campo("data_diligencia", "Data da diligência", "data", obrigatorio=False),
        ], [
            Requisito("registro_previo", "Documento registrado antes da entrega", f"{LRP}, art. 160; {CN_RN}, art. 249"),
            Requisito("diligencia_certificada", "Resultado da diligência certificado pelo oficial/escrevente", f"{LRP}, art. 160; {CN_RN}, arts. 250 a 252"),
        ], lambda d: ["Conclua a diligência antes de selar a certidão"] if d.get("resultado") == "Em diligência" else []),
    ],
    titulo_documento="Certidão de notificação",
    documento="CERTIFICO que a notificação de {notificante} a {notificado}, registrada sob o nº {numero_ato}, teve o resultado: {resultado} ({data_diligencia}).",
)

certidao_rtd = TipoAto(
    codigo="RTD-CERT", atribuicao="rtd", nome="Certidão de RTD",
    descricao="Certidão de registro ou de inteiro teor.", fundamento=f"{LRP}, arts. 16 a 21 e 161; Tabela TJRN 2500137 e 2500138",
    emolumento="2500138", partes=("requerente_doc",),
    servicos=lambda d: [S("2500137" if d.get("tipo") == "Inteiro teor" else "2500138", rotulo=f"Certidão ({d.get('tipo') or ''})")],
    objeto="Requerente: {requerente}; pedido nº {protocolo_numero}; tipo da certidão: {tipo}",
    etapas=[Etapa("Pedido", "", [Campo("requerente", "Requerente (nome)", largura="inteira"), Campo("requerente_doc", "CPF/CNPJ do requerente", "doc", pessoal=True),
                                 Campo("registro_ref", "Nº do registro", obrigatorio=False),
                                 Campo("tipo", "Tipo", "opcoes", opcoes=["Inteiro teor", "Positiva (breve relato)", "Negativa"]),
                                 Campo("objeto_busca", "Negativa: nome/CPF pesquisado", largura="inteira", quando=("tipo", "Negativa")),
                                 Campo("periodo", "Negativa: período", quando=("tipo", "Negativa")),
                                 Campo("anotacoes", "Averbações/anotações à margem a constar", "area", largura="inteira", obrigatorio=False), Campo("conteudo", "Conteúdo conferido para a certidão (transcrição, ônus, dados do assento)", "area", largura="inteira", obrigatorio=False)],
                  [Requisito("localizado", "Registro localizado", LRP, quando=("tipo", ("Inteiro teor", "Positiva (breve relato)", "Positiva")))])],
    titulo_documento="Certidão", documento="CERTIFICO, em {tipo}, o registro nº {registro_ref} deste Registro de Títulos e Documentos.",
)

# ------------------------------------------------------------------ RCPJ

registro_pj = TipoAto(
    codigo="RCPJ-CONST", atribuicao="rcpj", nome="Registro de ato constitutivo de pessoa jurídica",
    descricao="Associação, fundação, organização religiosa, sociedade simples ou partido político.",
    fundamento=f"Código Civil, arts. 45, 46, 54, 62 e 997; {LRP}, arts. 114 a 121; Lei 8.906/1994, art. 1º, §2º; {CN_RN}, arts. 201 a 214; Tabela TJRN 2400101",
    emolumento="2400101", livro="RCPJ-LIVRO-A", partes=("docs_administradores",),
    servicos=lambda d: [S("2400101", rotulo="Registro de ato constitutivo (inclui certidão)")],
    objeto="Registrada: {denominacao} ({tipo_pj}); apresentantes: {administradores}",
    centrais=[ONRTDPJ, Central("Receita Federal", "Inscrição no CNPJ (REDESIM / convênio)", "após o registro")],
    etapas=[
        Etapa("Pessoa jurídica", "", [
            Campo("tipo_pj", "Tipo", "opcoes", opcoes=["Associação", "Fundação", "Organização religiosa", "Sociedade simples", "Partido político", "Outro"]),
            Campo("denominacao", "Denominação", largura="inteira"),
            Campo("sede", "Sede (endereço completo)", largura="inteira"),
            Campo("objeto", "Finalidade / objeto social", "area", largura="inteira"),
            Campo("prazo", "Prazo de duração"),
            Campo("administradores", "Administradores/diretoria (nome, CPF, cargo, mandato)", "area", largura="inteira", pessoal=True),
            Campo("docs_administradores", "CPF dos administradores, separados por vírgula", largura="inteira", pessoal=True),
        ], [
            Requisito("estatuto_requisitos", "Estatuto com requisitos legais (denominação, fins, sede, administração, responsabilidade, extinção)", "Código Civil, arts. 46 e 54"),
            Requisito("visto_advogado", "Visto de advogado no ato constitutivo (dispensado para ME/EPP)", "Lei 8.906/1994, art. 1º, §2º", dispensavel=True),
            Requisito("ata_fundacao", "Ata de fundação/assembleia com lista de presença", f"{LRP}, art. 121"),
            Requisito("fundacao_mp", "Fundação: estatuto aprovado pelo Ministério Público", "Código Civil, art. 65; CPC, art. 764", quando=("tipo_pj", "Fundação")),
            Requisito("homonimia", "Verificação de homonímia de denominação na serventia", f"{LRP}, art. 115, parágrafo único"),
            Requisito("licito", "Objeto lícito e não contrário à ordem pública", f"{LRP}, art. 115"),
        ]),
        Etapa("Documentos", "", [
            Campo("vias", "Nº de vias apresentadas", "numero"),
            Campo("paginas", "Nº de páginas", "numero"),
        ], [
            Requisito("requerimento", "Requerimento do representante legal com firma reconhecida", f"{LRP}, art. 121"),
            Requisito("docs_dirigentes", "Documentos de identificação dos dirigentes", CNN),
        ]),
    ],
    titulo_documento="Certidão de registro de pessoa jurídica",
    documento="Registrada sob o nº {numero_ato} no Livro A a pessoa jurídica {denominacao} ({tipo_pj}), com sede em {sede}. Objeto: {objeto}. Administração: {administradores}.",
)

averbacao_pj = TipoAto(
    codigo="RCPJ-AV", atribuicao="rcpj", nome="Averbação de alteração (ata, estatuto, diretoria)",
    descricao="Averbação à margem do registro da pessoa jurídica.",
    fundamento=f"Código Civil, arts. 45 e 59; {LRP}, arts. 120 e 121; {CN_RN}, arts. 201 a 214; Tabela TJRN 2400103 e 2400108",
    emolumento="2400103", centrais=[ONRTDPJ], partes=("cnpj",),
    servicos=lambda d: [S("2400108", rotulo="Arquivamento de ata de eleição de diretoria") if d.get("especie") == "Eleição/posse de diretoria"
                        else S("2400103", rotulo="Averbação (inclui arquivamento e certidão)")],
    objeto="Registrada: {denominacao}; averbação: {especie}",
    etapas=[
        Etapa("Alteração", "", [
            Campo("registro_ref", "Nº do registro da PJ", "numero"),
            Campo("denominacao", "Denominação", largura="inteira"),
            Campo("cnpj", "CNPJ", "cnpj"),
            Campo("especie", "Espécie", "opcoes", opcoes=["Eleição/posse de diretoria", "Alteração estatutária", "Mudança de sede", "Dissolução", "Outra"]),
            Campo("resumo", "Resumo da alteração", "area", largura="inteira"),
        ], [
            Requisito("quorum", "Ata com convocação e quórum conforme o estatuto", "Código Civil, art. 59"),
            Requisito("visto_alteracao", "Visto de advogado na alteração estatutária", "Lei 8.906/1994, art. 1º, §2º", quando=("especie", "Alteração estatutária"),
                      dispensavel=True),
        ]),
    ],
    titulo_documento="Certidão de averbação", documento="AVERBAÇÃO no registro nº {registro_ref} de {denominacao} (CNPJ {cnpj}): {especie} – {resumo}.",
)

certidao_pj = TipoAto(
    codigo="RCPJ-CERT", atribuicao="rcpj", nome="Certidão de pessoa jurídica",
    descricao="Certidão de inteiro teor ou breve relato.", fundamento=f"{LRP}, arts. 16 a 21; Tabela TJRN 2400111 a 2400114 (pelo período pesquisado)",
    emolumento="2400111-2400114", partes=("requerente_doc",),
    servicos=lambda d: [S("2400111-2400114", medida(d, "periodo_anos"), rotulo="Certidão (pelo período pesquisado)")],
    objeto="Requerente: {requerente}; pedido nº {protocolo_numero}; tipo da certidão: {tipo}",
    etapas=[Etapa("Pedido", "", [Campo("requerente", "Requerente (nome)", largura="inteira"), Campo("requerente_doc", "CPF/CNPJ do requerente", "doc", pessoal=True),
                                 Campo("registro_ref", "Nº do registro", obrigatorio=False),
                                 Campo("tipo", "Tipo", "opcoes", opcoes=["Inteiro teor", "Positiva", "Negativa"]),
                                 Campo("periodo_anos", "Período pesquisado (anos)", "numero"),
                                 Campo("objeto_busca", "Negativa: denominação/CNPJ pesquisado", largura="inteira", quando=("tipo", "Negativa")),
                                 Campo("anotacoes", "Averbações/anotações à margem a constar", "area", largura="inteira", obrigatorio=False), Campo("conteudo", "Conteúdo conferido para a certidão (transcrição, ônus, dados do assento)", "area", largura="inteira", obrigatorio=False)],
                  [Requisito("localizado", "Registro localizado", LRP, quando=("tipo", ("Inteiro teor", "Positiva (breve relato)", "Positiva")))])],
    titulo_documento="Certidão", documento="CERTIFICO, em {tipo}, o registro nº {registro_ref} deste Registro Civil de Pessoas Jurídicas.",
)

TIPOS_RTD = [registro_rtd, notificacao, certidao_rtd]
TIPOS_RCPJ = [registro_pj, averbacao_pj, certidao_pj]


# ---- minutas padronizadas com cláusulas selecionáveis (cartorio/catalogo/clausulas.py)
from . import clausulas as CL  # noqa: E402
from .minutas import etapa_minuta  # noqa: E402

for _t, _cl, _titulo in [
    (registro_rtd, CL.RTD_REG, "Minuta do registro"),
    (notificacao, CL.RTD_NOTIF, "Minuta da certidão de notificação"),
    (registro_pj, CL.RCPJ_CONST, "Minuta do registro da pessoa jurídica (LRP art. 120)"),
    (averbacao_pj, CL.RCPJ_AV, "Minuta da averbação"),
]:
    _t.etapas.append(etapa_minuta(_titulo, "Marque as cláusulas aplicáveis e preencha os dados de cada uma; o texto é gerado automaticamente.", _cl))
    _t.clausulas, _t.documento = _cl, "{clausulas_minuta}"
