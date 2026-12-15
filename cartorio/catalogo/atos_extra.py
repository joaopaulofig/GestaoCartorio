"""Atos com tela própria acrescentados depois da conferência com a Tabela de Custas do TJRN 2026 (versão 1.0).

Notas: instituição de condomínio, pacto antenupcial e emancipação, revogação ou renúncia de procuração, conciliação e mediação.
Registro Civil: pedido de retificação e edital para casamento em outro cartório. As minutas são de praxe e precisam de revisão do oficial.
"""
from __future__ import annotations

from .base import Campo, Central, Etapa, Requisito, S, TipoAto, campos_pf, inteiro, medida, requisitos_identificacao
from .notas import ASSINATURA, CN_RN, CNN, pf_com_genero
from .ri_outros import por_unidade

LRP = "Lei 6.015/1973 (LRP)"

# ---------------------------------------------------------------- Notas

COND_VERTICAL = "Condomínio residencial ou comercial (por área de construção real)"
COND_HORIZONTAL = "Condomínio horizontal de lotes (por lote ou gleba)"


def _servicos_condominio(d: dict) -> list[dict]:
    if d.get("tipo_condominio") == COND_HORIZONTAL:
        return por_unidade(d, "qtd_lotes", "2200524", "2200525", "2200526", 100, "Escritura de condomínio horizontal de lotes", status=None)
    return [S("2200383-2200523", medida(d, "area_construcao"), rotulo="Escritura de destinação para instituição de condomínio (por área)")]


condominio = TipoAto(
    codigo="NOT-COND", atribuicao="notas", nome="Escritura de instituição de condomínio",
    descricao="Destinação do imóvel para instituição de condomínio edilício ou horizontal de lotes.",
    fundamento=f"Código Civil, arts. 1.331 a 1.358-A; Lei 4.591/1964; {CN_RN}; Tabela TJRN 2200383 a 2200526 (Tabela II-B)",
    emolumento="2200383-2200526", livro="NOT-LIVRO-NOTAS", partes=("prop_cpf",), servicos=_servicos_condominio,
    objeto="ESCRITURA de instituição de condomínio – Proprietário: {prop_nome}",
    etapas=[
        Etapa("Proprietário", "", campos_pf("prop", "proprietário"), requisitos_identificacao("prop", "proprietário")),
        Etapa("Empreendimento", "", [
            Campo("tipo_condominio", "Espécie", "opcoes", opcoes=[COND_VERTICAL, COND_HORIZONTAL], largura="inteira"),
            Campo("area_construcao", "Área de construção real (m²)", quando=("tipo_condominio", COND_VERTICAL)),
            Campo("qtd_lotes", "Quantidade de lotes ou glebas", "numero", quando=("tipo_condominio", COND_HORIZONTAL)),
            Campo("matricula", "Matrícula do imóvel", "matricula"),
            Campo("descricao_empreendimento", "Descrição do empreendimento e das unidades autônomas", "area", largura="inteira"),
        ], [
            Requisito("projeto", "Projeto aprovado, habite-se ou licenças do empreendimento conferidos", "Lei 4.591/1964, art. 32"),
            Requisito("matricula_conferida", "Matrícula atualizada e ônus conferidos", "LRP, art. 176"),
        ]),
        Etapa("Leitura e assinatura", "", [], ASSINATURA),
    ],
    titulo_documento="Escritura de instituição de condomínio",
    documento=("Por esta escritura, {prop_nome}, CPF {prop_cpf}, proprietário(a) do imóvel da matrícula nº {matricula}, destina-o à instituição de "
               "{tipo_condominio}: {descricao_empreendimento}. Livro {livro}, folha {folha}."),
)

PACTO = "Pacto antenupcial"
EMANCIPACAO = "Emancipação"
OUTROS_SEM_VALOR = "Outro ato sem conteúdo financeiro (separação ou divórcio sem bens, inventário negativo, reconhecimento de paternidade, declaração)"

pacto = TipoAto(
    codigo="NOT-PACTO", atribuicao="notas", nome="Pacto antenupcial, emancipação e outras escrituras sem valor",
    descricao="Escritura de valor fixo da tabela (item 2200544): pacto antenupcial, emancipação e atos sem conteúdo financeiro.",
    fundamento=f"Código Civil, arts. 5º, parágrafo único, I, e 1.653 a 1.657; {CN_RN}; Tabela TJRN 2200544",
    emolumento="2200544", livro="NOT-LIVRO-NOTAS", partes=("p1_cpf",), servicos=lambda d: [S("2200544", rotulo=d.get("especie_ato") or "Escritura sem valor")],
    objeto="ESCRITURA de {especie_ato} – Partes: {p1_nome}",
    centrais=[Central("CENSEC", "Comunicação à CENSEC", "prazo do CNN")],
    etapas=[
        Etapa("Partes", "", pf_com_genero("p1", "outorgante 1") + campos_pf("p2", "outorgante 2", completo=False, obrigatorio=False),
              requisitos_identificacao("p1", "outorgante 1")),
        Etapa("Ato", "", [
            Campo("especie_ato", "Ato", "opcoes", opcoes=[PACTO, EMANCIPACAO, OUTROS_SEM_VALOR], largura="inteira"),
            Campo("conteudo_ato", "Disposições (regime e cláusulas do pacto; emancipado e responsáveis; ou o ato declarado)", "area", largura="inteira"),
        ], [
            Requisito("capacidade_ato", "Capacidade e legitimação conferidas (pacto: nubentes; emancipação: pais, ambos presentes ou com poderes, e idade mínima de 16 anos)",
                      "Código Civil, arts. 5º, parágrafo único, I, e 1.653"),
        ]),
        Etapa("Leitura e assinatura", "", [], ASSINATURA),
    ],
    titulo_documento="Escritura",
    documento="ESCRITURA de {especie_ato}. Outorgante: {p1_nome}, CPF {p1_cpf}. {conteudo_ato}. Livro {livro}, folha {folha}.",
)

revogacao = TipoAto(
    codigo="NOT-REVOG", atribuicao="notas", nome="Revogação, cancelamento ou renúncia de procuração",
    descricao="Ato que revoga ou cancela procuração lavrada, ou em que o procurador renuncia ao mandato, com certidão.",
    fundamento=f"Código Civil, arts. 682, I e II, e 686; {CN_RN}; {CNN} (anotação nos índices e no CENSEC); Tabela TJRN 2200562",
    emolumento="2200562", livro="NOT-LIVRO-NOTAS", partes=("out_cpf",), servicos=lambda d: [S("2200562", rotulo=d.get("forma") or "Revogação de procuração")],
    objeto="{forma} – Outorgante: {out_nome}",
    centrais=[Central("CENSEC", "Comunicação da revogação à CENSEC (CEP)", "imediato")],
    etapas=[
        Etapa("Outorgante", "", campos_pf("out", "outorgante (ou procurador, na renúncia)", completo=False), requisitos_identificacao("out", "outorgante")),
        Etapa("Procuração", "", [
            Campo("forma", "Ato", "opcoes", opcoes=["Revogação de procuração", "Cancelamento de procuração", "Renúncia ao mandato"], largura="inteira"),
            Campo("livro_proc", "Livro da procuração"), Campo("folha_proc", "Folha da procuração"),
            Campo("tabeliao_proc", "Tabelionato que lavrou, se outro", obrigatorio=False, largura="inteira"),
            Campo("procurador", "Procurador (nome)", largura="inteira"),
            Campo("notificacao", "Procurador cientificado? (revogação)", "opcoes", opcoes=["Sim", "Não", "Não se aplica (renúncia)"]),
        ], [
            Requisito("procuracao_localizada", "Procuração localizada e identificada (livro, folha e partes)", CN_RN),
            Requisito("anotacao", "Anotação feita à margem do ato e no índice", CNN),
        ]),
        Etapa("Leitura e assinatura", "", [], ASSINATURA),
    ],
    titulo_documento="Ato de revogação",
    documento=("{forma} da procuração lavrada no Livro {livro_proc}, folha {folha_proc}, em favor de {procurador}, a pedido de {out_nome}, CPF {out_cpf}. "
               "Ciência ao procurador: {notificacao}. Livro {livro}, folha {folha}."),
)


def _servicos_mediacao(d: dict) -> list[dict]:
    extra = inteiro(d, "sessoes_extras", 0)
    lista = [S("2200555", rotulo="Conciliação ou mediação extrajudicial (sessão até 60 minutos)")]
    if extra:  # nota da tabela: cobra-se o mesmo valor por cada sessão extraordinária
        lista.append(S("2200555", quantidade=extra, rotulo="Sessões extraordinárias"))
    return lista


mediacao = TipoAto(
    codigo="NOT-MED", atribuicao="notas", nome="Conciliação e mediação extrajudiciais",
    descricao="Escritura de conciliação ou mediação, com termo para cada parte; sessões extraordinárias cobradas à parte.",
    fundamento=f"Lei 13.140/2015; Prov. CNJ 67/2018; {CN_RN}; Tabela TJRN 2200555",
    emolumento="2200555", livro="NOT-LIVRO-NOTAS", partes=("p1_cpf",), servicos=_servicos_mediacao,
    objeto="ESCRITURA de {tipo_sessao} – Partes: {p1_nome}; {p2_nome}",
    etapas=[
        Etapa("Partes", "", campos_pf("p1", "parte 1", completo=False) + campos_pf("p2", "parte 2", completo=False),
              requisitos_identificacao("p1", "parte 1") + requisitos_identificacao("p2", "parte 2")),
        Etapa("Sessão", "", [
            Campo("tipo_sessao", "Procedimento", "opcoes", opcoes=["Conciliação", "Mediação"]),
            Campo("sessoes_extras", "Sessões extraordinárias além da primeira", "numero", obrigatorio=False),
            Campo("objeto_conflito", "Objeto do conflito e acordo alcançado", "area", largura="inteira"),
            Campo("mediador", "Conciliador ou mediador (nome e registro)", largura="inteira"),
        ], [
            Requisito("voluntariedade", "Participação voluntária e confidencialidade explicadas às partes", "Lei 13.140/2015, arts. 2º e 30"),
            Requisito("termo_partes", "Termo entregue a cada parte", "Tabela TJRN 2200555 (termo para cada uma das partes)"),
        ]),
        Etapa("Leitura e assinatura", "", [], ASSINATURA),
    ],
    titulo_documento="Escritura de conciliação ou mediação",
    documento="{tipo_sessao} entre {p1_nome} e {p2_nome}, conduzida por {mediador}. {objeto_conflito}. Livro {livro}, folha {folha}.",
)

# ---------------------------------------------------------------- Registro Civil das Pessoas Naturais

retificacao_rc = TipoAto(
    codigo="RCPN-RET", atribuicao="rcpn", nome="Pedido de retificação de registro civil",
    descricao="Retificação administrativa de assento (erro de grafia, data, filiação etc.), a requerimento, com a averbação à parte.",
    fundamento=f"{LRP}, arts. 109 e 110; {CN_RN}, arts. 215 a 217; Tabela TJRN 2300107 (a averbação resultante é cobrada pelo item 2300110)",
    emolumento="2300107", partes=("requerente_doc",), servicos=lambda d: [S("2300107", rotulo="Pedido de retificação no registro civil")],
    objeto="Retificação – Requerente: {requerente}",
    etapas=[
        Etapa("Pedido", "", [
            Campo("requerente", "Requerente", largura="inteira"),
            Campo("requerente_doc", "CPF do requerente", "cpf", pessoal=True),
            Campo("registro_ref", "Registro a retificar (livro, folha, termo ou matrícula)", largura="inteira"),
            Campo("erro_apontado", "Erro apontado e como deve ficar", "area", largura="inteira"),
            Campo("prova", "Documentos que provam o erro", "area", largura="inteira"),
        ], [
            Requisito("prova_conferida", "Prova do erro conferida; erro evidente ou fundamento legal do pedido", f"{LRP}, arts. 109 e 110"),
            Requisito("ministerio_publico", "Manifestação do Ministério Público, quando exigida", f"{LRP}, art. 110, §§ 4º e 5º", obrigatorio=False),
        ]),
    ],
    titulo_documento="Decisão e certidão da retificação",
    documento="Pedido de retificação de {requerente}, CPF {requerente_doc}, do registro {registro_ref}: {erro_apontado}. Provas: {prova}.",
)

edital_outro_cartorio = TipoAto(
    codigo="RCPN-EDITAL", atribuicao="rcpn", nome="Edital e certidão de proclamas para casamento em outro cartório",
    descricao="Publicação do edital e certidão para casamento a realizar em outro cartório.",
    fundamento=f"Código Civil, arts. 1.527 e 1.531; {LRP}, arts. 67 a 69; {CN_RN}; Tabela TJRN 2300105",
    emolumento="2300105", partes=("requerente_doc",), servicos=lambda d: [S("2300105", rotulo="Edital e certidão para casamento em outro cartório")],
    objeto="Edital de proclamas – Nubentes: {nubente1}; {nubente2}",
    etapas=[
        Etapa("Nubentes", "", [
            Campo("nubente1", "Nubente 1", largura="inteira"), Campo("nubente2", "Nubente 2", largura="inteira"),
            Campo("requerente", "Requerente", largura="inteira"),
            Campo("requerente_doc", "CPF do requerente", "cpf", pessoal=True),
            Campo("cartorio_destino", "Cartório onde será o casamento", largura="inteira"),
            Campo("domicilio", "Domicílio dos nubentes neste ofício", "area", largura="inteira"),
        ], [
            Requisito("documentos", "Documentos da habilitação conferidos e edital afixado pelo prazo legal", f"{LRP}, arts. 67 a 69"),
        ]),
    ],
    titulo_documento="Certidão de edital de proclamas",
    documento="Certifico que foi afixado edital de proclamas de {nubente1} e {nubente2}, para casamento em {cartorio_destino}.",
)

TIPOS = [condominio, pacto, revogacao, mediacao, retificacao_rc, edital_outro_cartorio]
