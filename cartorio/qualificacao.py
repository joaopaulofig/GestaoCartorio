"""Guia de exame e qualificação: check-lists por tipo de ato (documentação, capítulo 16).

Todo serviço que passa por qualificação abre, no procedimento, a guia de exame com o check-list do seu tipo.
Cada item precisa ser marcado. O ato só segue para a conferência quando o exame da rodada atual foi concluído com
todos os itens confirmados. Itens não conformes viram exigências fundamentadas, que compõem a nota devolutiva
(exigência única, LRP art. 198). No reingresso, a nova rodada herda os itens conformes e reabre os demais.

Estados de um item:
- conforme: verificado e atendido;
- nao_conforme: ausente ou irregular (exige descrição do que falta, que vai para a nota devolutiva);
- nao_se_aplica: só para itens situacionais (ex.: imóvel rural, pessoa jurídica);
- dispensado: só para itens de alerta (tipo A) que admitem dispensa, com justificativa.

Os pontos em que o Código de Normas do RN diverge da lei são parâmetros da serventia (PARAMETROS), até decisão do oficial.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Callable

from . import auditoria
from .db import agora, todos, transacao, um

CN = "CN CGJ/RN (Prov. 156/2016)"
CNN = "CNN (Prov. CNJ 149/2023)"

ESTADOS = {"": "Não marcado", "conforme": "Conforme", "nao_conforme": "Não conforme",
           "nao_se_aplica": "Não se aplica", "dispensado": "Dispensado (justificado)"}

# Parâmetros dos conflitos entre o CN RN e a lei (capítulo 16, seção 9). Valor padrão = recomendação do relatório.
PARAMETROS = {
    "par_itbi_escritura": ("ITBI na lavratura da escritura", {
        "exigir": "Exigir a prova do recolhimento na escritura (CN RN art. 531) – recomendado",
        "facultativo": "Facultativo na lavratura, exigido só no registro (CN RN art. 524, parágrafo único)"}, "exigir"),
    "par_prazos_ri": ("Prazos do Registro de Imóveis", {
        "lei": "LRP arts. 188 e 205: 10 dias úteis para qualificar e 20 dias úteis de eficácia – recomendado",
        "cn_rn": "CN RN arts. 281 e 286: 15 dias para qualificar e 30 dias para o ato e a eficácia"}, "lei"),
    "par_mp_habilitacao": ("Ministério Público na habilitação de casamento", {
        "lei": "LRP art. 67: MP só quando houver impugnação – recomendado",
        "cn_rn": "CN RN arts. 160 e 183: manifestação do MP nos autos em toda habilitação"}, "lei"),
    "par_intimacao_eletronica": ("Intimação eletrônica no protesto", {
        "permitir": "Permitir quando autorizada pelo devedor e declarada pelo apresentante (CN RN art. 616, IV; Lei 14.711/2023) – recomendado",
        "vedar": "Vedar intimação por correio eletrônico (CN RN art. 619)"}, "permitir"),
    "par_segregacao_funcoes": ("Segregação de funções (quem redige, confere e sela)", {
        "desligada": "Desligada: o mesmo usuário pode redigir, conferir e selar (só para demonstração ou serventia de uma pessoa)",
        "conferencia": "Quem redigiu o ato não pode conferi-lo – padrão de instalação real",
        "total": "Quem redigiu não confere, e quem conferiu não sela"}, "conferencia"),
    "par_traslado": ("Traslados e certidões de escrituras e procurações", {
        "tabela": "1º traslado incluído no ato (mesmo selo, sem cobrança); 2º traslado e certidões viram ato próprio, "
                  "cobrado pela Tabela TJRN (2200553, 2200554, 2200563) e com selo próprio – recomendado (PEN-32)",
        "livre": "Emitir 2º traslado e certidões sem cobrança nem selo próprio (só registro interno)"}, "tabela"),
    "par_fluxo_sete_etapas": ("Fluxo único em 7 etapas", {
        "obrigatorio": "Obrigatório: o ato só avança na ordem prenotação, qualificação, exame, minuta, pagamento e registro, digitalização e entrega – recomendado",
        "orientado": "Orientado: a tela mostra as 7 etapas, mas as telas antigas do ato continuam podendo selar e entregar fora da ordem (só demonstração e testes)"}, "obrigatorio"),
    "par_linhas_folha": ("Linhas por folha da matrícula e dos livros", {
        "30": "30 linhas", "36": "36 linhas", "40": "40 linhas (padrão provisório – confirmar com o oficial)", "45": "45 linhas"}, "40"),
    "par_colunas_linha": ("Caracteres por linha impressa", {
        "80": "80 caracteres", "90": "90 caracteres (padrão provisório – confirmar com o oficial)", "100": "100 caracteres", "110": "110 caracteres"}, "90"),
}


def parametro(con, chave: str) -> str:
    r = um(con, "SELECT * FROM serventia WHERE id = 1")
    padrao = PARAMETROS[chave][2]
    return (r[chave] if r and chave in r.keys() and r[chave] else padrao)


@dataclass
class Item:
    id: str
    texto: str
    fundamento: str
    tipo: str = "B"  # B = bloqueia; A = alerta (admite dispensa justificada)
    situacional: bool = False  # admite "não se aplica"
    exigencia: str = ""  # texto padrão da exigência na nota devolutiva
    incluir: Callable | None = None  # (con) -> bool, para itens que dependem de parâmetro

    def texto_exigencia(self) -> str:
        return self.exigencia or f"Apresentar ou regularizar: {self.texto[0].lower()}{self.texto[1:]}"


def I(id, texto, fundamento, tipo="B", sit=False, exig="", incluir=None):
    return Item(id, texto, fundamento, tipo, sit, exig, incluir)


# ------------------------------------------------------------------ itens transversais

PARTES = [
    I("T-01", "Identificação civil de todas as partes por documento oficial com foto, original e válido", f"CC art. 215 §1º; {CN} art. 521"),
    I("T-02", "CPF/CNPJ de todas as partes válido e regular", f"{CNN}; IN RFB"),
    I("T-03", "Capacidade civil verificada (maioridade, emancipação, curatela); menor/incapaz assistido ou representado, com alvará se dispõe de bens",
      "CC arts. 3º a 5º, 1.691 e 1.748; Lei 13.146/2015"),
    I("T-04", "Estado civil comprovado por certidão atualizada; regime de bens e pacto antenupcial referidos", f"CC arts. 1.647 e 1.657; {CN} art. 524 X"),
    I("T-06", "Representação: procuração pública com poderes especiais; com mais de 90 dias, certidão de não revogação", f"CC arts. 657 e 661 §1º; {CN} art. 165 §§1º-2º", sit=True),
    I("T-07", "Pessoa jurídica: ato constitutivo consolidado, ata de eleição vigente, certidão recente e poderes do representante", "CC arts. 47 e 1.015", sit=True),
    I("T-08", "Estrangeiro: passaporte/RNM, documentos estrangeiros traduzidos e apostilados", "Lei 14.195/2021; Convenção da Apostila", sit=True),
    I("T-09", "Parte que não sabe ou não pode assinar: assinatura a rogo com testemunhas", "CC art. 215 §2º", sit=True),
]
PLD = [I("T-10", "PLD/FT: cadastro, beneficiário final, PEP e análise de operação suspeita; comunicação ao COAF quando cabível",
         f"Lei 9.613/1998; {CNN} arts. 137 e seguintes")]

# ------------------------------------------------------------------ Registro de Imóveis

RI_GERAL = [
    I("RI-G01", "Título admitido a registro e na forma exigida (pública acima de 30 salários mínimos)", "LRP art. 221; CC art. 108"),
    I("RI-G02", "Prioridade: não há título contraditório prenotado antes", "LRP arts. 182 a 190"),
    I("RI-G03", "Continuidade: transmitente é o titular inscrito; cadeia de estado civil coerente", "LRP arts. 195 e 237"),
    I("RI-G04", "Especialidade objetiva: descrição do imóvel coincide com a matrícula", "LRP arts. 176 e 225"),
    I("RI-G05", "Especialidade subjetiva: qualificação completa das partes", "LRP art. 176 §1º III"),
    I("RI-G06", "Disponibilidade: ônus, cláusulas restritivas e penhoras examinados", "LRP; " + CN + " arts. 486 a 499"),
    I("RI-G07", "Consulta à CNIB feita para todos os alienantes, sem indisponibilidade", f"{CNN}; {CN} arts. 486 a 499",
      exig="Ordem de indisponibilidade ativa na CNIB em nome do alienante impede o registro voluntário"),
    I("RI-G08", "ITBI ou ITCMD recolhido, ou reconhecida a imunidade/isenção", "CTN art. 134 VI; LRP art. 289"),
    I("RI-G09", "Imóvel rural: CCIR, ITR dos 5 últimos exercícios (ou declaração abaixo de 200 ha), CAR e georreferenciamento quando exigível",
      f"Lei 4.947/1966 art. 22; Lei 9.393/1996 art. 21; Lei 10.267/2001; {CN} arts. 402 a 418", sit=True),
    I("RI-G10", "Terreno de marinha / imóvel da União: CAT e laudêmio", "Dec.-lei 2.398/1987 art. 3º", sit=True),
    I("RI-G12a", "Título judicial: qualificação formal; exigências comunicadas ao juízo", f"{CN} arts. 282 e 284", sit=True),
]
RI_REG_CV = PARTES + RI_GERAL + [
    I("RI-CV1", "Outorga conjugal ou anuência exigida (inclusive venda a descendente)", "CC arts. 496 e 1.647", sit=True),
    I("RI-CV2", "Escritura com certidão do RI de no máximo 30 dias citada e declarações do alienante", f"{CN} art. 524 II e III"),
    I("RI-CV3", "Alienação fiduciária: requisitos do contrato e prazo de carência", "Lei 9.514/1997 arts. 24 e 38", sit=True),
]
RI_AV = [
    I("RI-AV1", "Requerimento do interessado com firma e legitimidade", "LRP arts. 13 e 217"),
    I("RI-AV2", "Documento hábil para o fato averbado (certidão, quitação, ordem judicial, habite-se)", "LRP arts. 167 II e 246"),
    I("RI-AV3", "Construção: habite-se, ART/RRT e CND do INSS (CNO)", f"Lei 8.212/1991 art. 47 II; {CN} art. 323", sit=True),
    I("RI-AV4", "Cancelamento de ônus: quitação do credor ou ordem judicial", "LRP arts. 250 e 251", sit=True),
] + RI_GERAL[3:6]
RI_MAT = [
    I("RI-MAT1", "Origem: registro anterior (transcrição/matrícula) identificado", "LRP arts. 176 §1º I e 228"),
    I("RI-MAT2", "Elementos da especialidade objetiva completos", "LRP art. 176 §1º II"),
    I("RI-MAT3", "Imóvel urbano que era rural há menos de 5 anos: CND do INCRA", f"{CN} art. 370", sit=True),
]

# ------------------------------------------------------------------ Notas

def _itbi_exigido(con):
    return parametro(con, "par_itbi_escritura") == "exigir"


NOT_ESC_CV = PARTES + PLD + [
    I("TN-01", "Certidão de propriedade e ônus da matrícula, com validade de 30 dias e data citada na escritura", f"Lei 7.433/1985; {CN} arts. 334 e 524 II"),
    I("TN-02", "Prova do recolhimento do ITBI (ou certidão de imunidade/isenção arquivada)", f"{CN} art. 531 e §1º", incluir=_itbi_exigido),
    I("TN-02f", "ITBI: recolhido na lavratura ou advertida a parte de que será exigido no registro", f"{CN} art. 524, parágrafo único",
      tipo="A", incluir=lambda con: not _itbi_exigido(con)),
    I("TN-03", "Consulta à CNIB dos alienantes, com o resultado consignado", CNN),
    I("TN-04", "Declaração do alienante sobre ônus, ações reais e pessoais reipersecutórias", f"{CN} art. 524 III; Lei 7.433/1985"),
    I("TN-05", "Quitação condominial do síndico com firma reconhecida, ou dispensa expressa do adquirente", f"{CN} art. 524 VII; CC art. 1.345", tipo="A", sit=True),
    I("TN-05a", "Certidões de tributos estaduais e municipais do imóvel, ou dispensa com advertência", f"{CN} arts. 524 IV e 529", tipo="A"),
    I("TN-05b", "Ações/penhoras na matrícula consignadas com alerta; penhora do INSS ou cédula do Dec.-lei 167/67 impede o ato", f"{CN} art. 530"),
    I("TN-05c", "Declaração de inexistência de união estável da parte solteira", f"{CN} art. 179", sit=True),
    I("TN-05d", "Territorialidade observada (imóvel e partes; coleta física de assinaturas)", f"{CN} art. 518 (Prov. 08/2025)"),
    I("TN-05e", "Alvará descrito; poderes em causa própria explicitados", f"{CN} art. 524 IX e XI", sit=True),
    I("TN-06", "Imóvel rural: CCIR, NIRF, ITR de 5 exercícios ou declaração (< 200 ha), fração mínima e autorização do INCRA",
      f"{CN} arts. 532, 534 e 536", sit=True),
    I("TN-07", "Terreno de marinha: CAT e laudêmio", f"{CN} art. 524 VI", sit=True),
    I("TN-09", "Valor declarado x valor de referência e meios de pagamento descritos", f"{CNN} art. 165-A"),
]
NOT_PROC = PARTES + [
    I("NP-1", "Poderes especiais e expressos para alienar, gravar ou transigir, quando for o caso", "CC art. 661 §1º"),
    I("NP-2", "Em causa própria: coisa, preço e consentimento", f"{CN} art. 526", sit=True),
]
NOT_INV = PARTES + PLD + [
    I("NI-1", "Partes capazes e concordes, ou manifestação do MP havendo menor/incapaz", "Res. CNJ 35/2007 e 571/2024 (CNN)"),
    I("NI-2", "Advogado constituído", "CPC art. 610 §2º"),
    I("NI-3", "Certidão de óbito e inexistência de testamento (consulta ao RCTO/CENSEC) ou autorização judicial", CNN),
    I("NI-4", "Certidões e documentos dos bens; CNIB do espólio e herdeiros", CNN),
    I("NI-5", "ITCMD recolhido ou reconhecida a isenção", f"{CN} art. 531"),
]
NOT_DIV = PARTES + [
    I("ND-1", "Consenso, advogado e certidão de casamento atualizada", "CPC art. 733; CNN"),
    I("ND-2", "Filhos menores/incapazes e nascituro: questões resolvidas judicialmente ou regra do CNN observada", CNN),
    I("ND-3", "Partilha de bens com tributos de transmissão, se houver excesso de meação", f"{CN} art. 531", sit=True),
]
NOT_ATA = PARTES[:3] + [
    I("NA-1", "Objeto lícito e fato verificável pelo tabelião", "Lei 8.935/1994 art. 7º III; CPC art. 384"),
    I("NA-2", "Diligência registrada (data, hora, local) e anexos com integridade", f"{CN} arts. 559 e 560"),
]
NOT_TEST = PARTES[:3] + [
    I("NT-1", "Capacidade testamentária e livre manifestação", "CC art. 1.860"),
    I("NT-2", "Duas testemunhas e leitura em voz alta", "CC art. 1.864"),
    I("NT-3", "Legítima dos herdeiros necessários respeitada (alerta)", "CC art. 1.846", tipo="A"),
]
NOT_UE = PARTES + [
    I("NU-1", "Inexistência de impedimentos e regime de bens escolhido", f"CC arts. 1.723 a 1.727; {CN} arts. 164 a 166"),
]

# ------------------------------------------------------------------ Registro Civil

def _mp_cn(con):
    return parametro(con, "par_mp_habilitacao") == "cn_rn"


RCPN_NASC = [
    I("RN-1", "DNV apresentada (ou procedimento de registro tardio)", "LRP arts. 50 a 54; CNN"),
    I("RN-2", "Declarante legitimado e identificado", "LRP art. 52"),
    I("RN-3", "Filiação: certidão de casamento ou reconhecimento/anuência do pai", "LRP art. 54; CC art. 1.597"),
    I("RN-4", "Prazo legal observado (15 dias, ampliável a 3 meses)", f"LRP art. 50; {CN} arts. 127 e seguintes"),
    I("RN-5", "Prenome que não exponha ao ridículo", "LRP art. 55 §1º"),
]
RCPN_OBITO = [
    I("RO-1", "Declaração de óbito (DO) ou ordem judicial", "LRP arts. 77 a 88"),
    I("RO-2", "Declarante legitimado e documento do falecido", "LRP art. 79"),
    I("RO-3", "Prazo observado (24h, ampliável a 15 dias)", f"LRP art. 78; {CN} arts. 188 a 195"),
]
RCPN_CAS = [
    I("RC-1", "Certidões de nascimento/casamento atualizadas e documentos dos nubentes", "CC art. 1.525"),
    I("RC-2", "Duas testemunhas e declaração de residência", "CC art. 1.525 III e IV"),
    I("RC-3", "Impedimentos e causas suspensivas examinados (regime obrigatório quando houver)", "CC arts. 1.521, 1.523 e 1.641"),
    I("RC-4", "Autorização dos pais para nubente de 16 ou 17 anos", "CC art. 1.517", sit=True),
    I("RC-5", "Edital de proclamas publicado e prazo decorrido", f"LRP art. 67; {CN} arts. 152 a 163"),
    I("RC-6", "Impugnação, se houver, remetida ao juiz e ao MP", "LRP art. 67 §5º (Lei 14.382/2022)", sit=True, incluir=lambda con: not _mp_cn(con)),
    I("RC-6m", "Manifestação do Ministério Público nos autos da habilitação", f"{CN} arts. 160 e 183", incluir=_mp_cn),
]
RCPN_AV = [
    I("RA-1", "Mandado, sentença ou documento hábil para a averbação", "LRP arts. 97 a 107"),
    I("RA-2", "Alteração de prenome/sobrenome/gênero: requisitos e certidões exigidas", "LRP arts. 56 e 57; CNN", sit=True),
    I("RA-3", "Retificação administrativa: erro demonstrado", "LRP art. 110", sit=True),
]

# ------------------------------------------------------------------ Protesto

def _intim_eletronica(con):
    return parametro(con, "par_intimacao_eletronica") == "permitir"


PROT_APONT = [
    I("PR-1", "Título ou documento de dívida admitido a protesto, com requisitos formais", f"Lei 9.492/1997 arts. 1º e 9º"),
    I("PR-2", "Devedor identificado com CPF/CNPJ e endereço", "Lei 9.492/1997 arts. 8º e 22"),
    I("PR-3", "Competência territorial (praça de pagamento ou domicílio do devedor)", f"Lei 9.492/1997 art. 6º; {CN} art. 609"),
    I("PR-4", "Cheque: prova de apresentação e motivo; vedados motivos 20, 25, 28, 30 e 35 salvo endosso/aval", f"{CN} arts. 612 a 614", sit=True),
    I("PR-5", "Duplicata por indicação: declaração do apresentante sobre a origem", "Lei 9.492/1997 art. 8º parágrafo único", sit=True),
    I("PR-6", "Intimação eletrônica: autorização do devedor declarada pelo apresentante", f"{CN} art. 616 IV; Lei 14.711/2023", sit=True,
      incluir=_intim_eletronica),
]
PROT_CANC = [
    I("PC-1", "Carta de anuência com firma reconhecida ou eletrônica, título original ou ordem judicial", "Lei 9.492/1997 art. 26"),
    I("PC-2", "Legitimidade do requerente", "Lei 9.492/1997 art. 26"),
]

# ------------------------------------------------------------------ RTD e RCPJ

RTD_REG = [
    I("TD-1", "Documento legível, em português ou com tradução", "LRP art. 148"),
    I("TD-2", "Competência territorial (domicílio das partes)", "LRP art. 130"),
    I("TD-3", "Documento estrangeiro: tradução e apostila", "LRP art. 129 6º", sit=True),
]
RTD_NOTIF = [
    I("TN-N1", "Documento registrado antes da notificação; sem anexação de objetos", f"{CN} arts. 249 e 250"),
    I("TN-N2", "Endereço do notificando completo", "LRP art. 160"),
    I("TN-N3", "Depósito prévio de emolumentos e despesas", f"{CN} art. 250 §3º", tipo="A"),
]
RCPJ_CONST = [
    I("PJ-1", "Ato constitutivo com os requisitos do CC art. 54 / art. 997", "CC arts. 46, 54 e 997; LRP art. 120"),
    I("PJ-2", "Ata de fundação e eleição, lista de presença, assinaturas", "LRP art. 121"),
    I("PJ-3", "Visto de advogado com nome e OAB (dispensado ME/EPP)", f"Lei 8.906/1994 art. 1º §2º; {CN} art. 209"),
    I("PJ-4", "Não há denominação idêntica na comarca; objeto lícito e não empresarial", f"{CN} art. 207; LRP art. 115"),
    I("PJ-5", "Fundação: aprovação do Ministério Público", "CC art. 66", sit=True),
]
RCPJ_AV = [
    I("PA-1", "PJ registrada nesta serventia", f"{CN} art. 207 §1º"),
    I("PA-2", "Convocação, quorum e mandato conforme o estatuto", "CC art. 59; estatuto"),
    I("PA-3", "Visto de advogado nas reformas do ato constitutivo", f"{CN} art. 209 §2º", sit=True),
]

# ------------------------------------------------------------------ Certidões (conferência antes da emissão – cap. 17)

CERT_GERAL = [
    I("C-01", "Pedido identificado: requerente, CPF/CNPJ e dados suficientes para a busca (nº do ato, nome ou documento)", "LRP art. 17"),
    I("C-02", "Emolumentos pagos antes da expedição ou gratuidade fundamentada", "LRP art. 19, §10 (prazo corre do pagamento); Lei 10.169/2000"),
    I("C-03", "Buscas obrigatórias da espécie feitas e registradas (índices, livros, protocolo)", "LRP arts. 19 e 21"),
    I("C-04", "Texto conferido com o assento original, incluindo averbações e anotações posteriores", "LRP art. 21"),
    I("C-05", "Selo aplicado e certidão assinada (eletrônica: ICP-Brasil e QR Code de verificação)", f"LRP art. 19, §§ 5º e 7º; {CN} (selo digital)"),
]
CERT_RI = CERT_GERAL + [
    I("RC-1", "Matrícula ativa; se encerrada ou transportada, indicada a matrícula/transcrição de destino", "LRP arts. 21 e 233", sit=True),
    I("RC-2", "Títulos prenotados e pendentes no Livro 1 mencionados na certidão", "LRP arts. 21 e 186"),
    I("RC-3", "Indisponibilidades (CNIB) e ordens judiciais recebidas conferidas", "Prov. CNJ 39/2014; CNN (CNIB)"),
    I("RC-4", "Situação jurídica: descrição, contribuinte, proprietários, direitos, ônus e restrições vigentes", "LRP art. 19, § 9º", sit=True),
    I("RC-5", "Vintenária: cadeia completa de 20 anos, com transcrições de origem", "Tabela TJRN 2601582", sit=True),
]
CERT_NOTAS = CERT_GERAL + [
    I("NC-1", "Ato lavrado, assinado e não declarado sem efeito (incompleto só por certidão do ocorrido)", f"{CN} art. 543"),
    I("NC-2", "Procuração: conferidas revogação, renúncia e substabelecimento (livro e CENSEC)", "CC arts. 682 a 688; CNN (CENSEC)", sit=True),
    I("NC-3", "Testamento: requerente é o testador, ou certidão de óbito apresentada, ou ordem judicial", f"{CNN} (sigilo do testamento)", sit=True),
]
CERT_RCPN = CERT_GERAL + [
    I("CR-1", "Modelo nacional padronizado, com matrícula de 32 dígitos e data do assento", f"LRP art. 19 §§ 2º e 4º; {CNN}"),
    I("CR-2", "Breve relato sem menção à natureza da filiação, adoção, alteração de prenome/gênero ou legitimação", "LRP arts. 19 § 3º e 45; CNN"),
    I("CR-3", "Inteiro teor com dado sigiloso: legitimidade do requerente ou autorização judicial", "LRP art. 45; CNN", sit=True),
]
CERT_PROT = CERT_GERAL + [
    I("PC-C1", "Busca por CPF/CNPJ nos últimos 5 anos, excluídos os protestos cancelados", f"Lei 9.492/1997 arts. 27 e 29"),
    I("PC-C2", "Positiva: cada título com espécie, valor, apresentante e data do protesto; base conferida com a CENPROT", "Lei 9.492/1997 art. 27; Prov. CNJ 225/2026", sit=True),
]
CERT_RTD = CERT_GERAL + [I("TC-1", "Indicador pessoal (Livro D) e averbações/cancelamentos do registro conferidos", "LRP arts. 132 e 161")]
CERT_RCPJ = CERT_GERAL + [I("JC-1", "Período pesquisado igual ao cobrado; última composição da diretoria averbada", "LRP arts. 19 e 120; Tabela TJRN 2400111-2400114")]

CHECKLISTS: dict[str, list[Item]] = {
    "RI-REG-CV": RI_REG_CV, "RI-AV": RI_AV, "RI-MAT": RI_MAT,
    "NOT-ESC-CV": NOT_ESC_CV, "NOT-ESC-DOA": NOT_ESC_CV, "NOT-PROC": NOT_PROC, "NOT-INV": NOT_INV, "NOT-DIV": NOT_DIV,
    "NOT-ATA": NOT_ATA, "NOT-TEST": NOT_TEST, "NOT-UE": NOT_UE,
    "RCPN-NASC": RCPN_NASC, "RCPN-OBITO": RCPN_OBITO, "RCPN-CAS": RCPN_CAS, "RCPN-AV": RCPN_AV,
    "PROT-APONT": PROT_APONT, "PROT-CANC": PROT_CANC,
    "RTD-REG": RTD_REG, "RTD-NOTIF": RTD_NOTIF, "RCPJ-CONST": RCPJ_CONST, "RCPJ-AV": RCPJ_AV,
    "RI-CERT": CERT_RI, "NOT-CERT": CERT_NOTAS, "RCPN-CERT": CERT_RCPN, "PROT-CERT": CERT_PROT,
    "RTD-CERT": CERT_RTD, "RCPJ-CERT": CERT_RCPJ,
}


class ErroQualif(ValueError):
    pass


def exige_qualificacao(tipo: str) -> bool:
    return tipo in CHECKLISTS


def itens(con, tipo: str) -> list[Item]:
    return [i for i in CHECKLISTS.get(tipo, []) if i.incluir is None or i.incluir(con)]


def respostas(con, proc_id: int, rodada: int) -> dict:
    return {r["item_id"]: r for r in todos(con, "SELECT * FROM qualificacao_itens WHERE procedimento_id = ? AND rodada = ?", proc_id, rodada)}


def _herdar(con, proc) -> None:
    """Na nova rodada, copia os itens já resolvidos da anterior (menos os não conformes, que voltam a ser examinados)."""
    if proc["rodada"] <= 1 or um(con, "SELECT 1 FROM qualificacao_itens WHERE procedimento_id = ? AND rodada = ?", proc["id"], proc["rodada"]):
        return
    for r in todos(con, "SELECT * FROM qualificacao_itens WHERE procedimento_id = ? AND rodada = ? AND estado != 'nao_conforme'",
                   proc["id"], proc["rodada"] - 1):
        con.execute("INSERT INTO qualificacao_itens(procedimento_id, rodada, item_id, estado, observacao, marcado_por, marcado_em) VALUES (?,?,?,?,?,?,?)",
                    (proc["id"], proc["rodada"], r["item_id"], r["estado"], r["observacao"], r["marcado_por"], r["marcado_em"]))


def situacao(con, proc) -> dict:
    """Resumo do exame da rodada atual: itens, marcados, não conformes e se está concluído positivo."""
    lst = itens(con, proc["tipo"])
    resp = respostas(con, proc["id"], proc["rodada"])
    marcados = [i for i in lst if resp.get(i.id) and resp[i.id]["estado"]]
    nc = [i for i in lst if resp.get(i.id) and resp[i.id]["estado"] == "nao_conforme"]
    return {"itens": lst, "respostas": resp, "total": len(lst), "marcados": len(marcados), "nao_conformes": len(nc),
            "positivo": bool(lst) and proc["qualificacao_ok_rodada"] == proc["rodada"]}


def marcar(con, usuario, proc_id: int, marcacoes: dict[str, tuple[str, str]], ip: str = "") -> list[str]:
    """Grava as marcações {item_id: (estado, observacao)}. Devolve a lista de erros de itens rejeitados (os válidos são gravados)."""
    proc = um(con, "SELECT * FROM procedimentos WHERE id = ?", proc_id)
    if not proc or not exige_qualificacao(proc["tipo"]):
        raise ErroQualif("Este procedimento não tem guia de qualificação.")
    ato = um(con, "SELECT situacao FROM atos WHERE id = ?", proc["ato_id"])
    if ato["situacao"] != "rascunho" or proc["encerramento"]:
        raise ErroQualif("O exame só pode ser alterado enquanto o ato está em qualificação.")
    if proc["qualificacao_ok_rodada"] == proc["rodada"]:
        raise ErroQualif("O exame desta rodada já foi concluído com qualificação positiva.")
    por_id = {i.id: i for i in itens(con, proc["tipo"])}
    erros = []
    with transacao(con):
        _herdar(con, proc)
        for iid, (estado, obs) in marcacoes.items():
            it = por_id.get(iid)
            obs = (obs or "").strip()
            if not it or estado not in ESTADOS:
                continue
            if estado == "nao_se_aplica" and not it.situacional:
                erros.append(f"{iid}: este item não admite \"não se aplica\".")
                continue
            if estado == "dispensado" and it.tipo != "A":
                erros.append(f"{iid}: só itens de alerta admitem dispensa; marque conforme ou não conforme.")
                continue
            if estado in ("dispensado", "nao_conforme") and len(obs) < 5:
                erros.append(f"{iid}: descreva {'a justificativa da dispensa' if estado == 'dispensado' else 'o que está ausente ou irregular'}.")
                continue
            con.execute("INSERT INTO qualificacao_itens(procedimento_id, rodada, item_id, estado, observacao, marcado_por, marcado_em) VALUES (?,?,?,?,?,?,?)"
                        " ON CONFLICT(procedimento_id, rodada, item_id) DO UPDATE SET estado = excluded.estado, observacao = excluded.observacao,"
                        " marcado_por = excluded.marcado_por, marcado_em = excluded.marcado_em",
                        (proc_id, proc["rodada"], iid, estado, obs[:500], usuario["id"], agora()))
        auditoria.registrar(con, "qualificacao.marcar", usuario, "procedimento", proc_id, {"rodada": proc["rodada"], "itens": len(marcacoes)}, ip)
    return erros


def concluir(con, usuario, proc_id: int, ip: str = "") -> dict:
    """Conclui o exame da rodada. Todos marcados: positivo libera o ato; havendo não conformes, gera as exigências (nota devolutiva)."""
    from . import procedimentos as pr
    proc = um(con, "SELECT * FROM procedimentos WHERE id = ?", proc_id)
    if not proc or not exige_qualificacao(proc["tipo"]):
        raise ErroQualif("Este procedimento não tem guia de qualificação.")
    with transacao(con):
        _herdar(con, proc)
    s = situacao(con, proc)
    if s["positivo"]:
        raise ErroQualif("O exame desta rodada já foi concluído.")
    faltam = [i.id for i in s["itens"] if not (s["respostas"].get(i.id) and s["respostas"][i.id]["estado"])]
    if faltam:
        raise ErroQualif(f"Marque todos os itens do check-list antes de concluir. Faltam {len(faltam)}: {', '.join(faltam[:8])}.")
    if um(con, "SELECT 1 FROM exigencias WHERE procedimento_id = ? AND rodada = ?", proc_id, proc["rodada"]):
        raise ErroQualif("Esta rodada já tem exigências: resolva-as e registre o reingresso para um novo exame.")
    nc = [i for i in s["itens"] if s["respostas"][i.id]["estado"] == "nao_conforme"]
    if not nc:
        from . import fluxo
        try:
            fluxo.exigir_ate(con, proc, 3)
        except fluxo.ErroEtapa as e:
            raise ErroQualif(str(e)) from e
        with transacao(con):
            con.execute("UPDATE procedimentos SET qualificacao_ok_rodada = ? WHERE id = ?", (proc["rodada"], proc_id))
            pr.evento(con, proc_id, usuario, "qualificacao_positiva", f"Rodada {proc['rodada']}: {s['total']} itens conferidos")
            auditoria.registrar(con, "qualificacao.positiva", usuario, "procedimento", proc_id, {"rodada": proc["rodada"]}, ip)
        return {"resultado": "positiva", "exigencias": 0}
    for i in nc:
        obs = s["respostas"][i.id]["observacao"]
        pr.formular_exigencia(con, usuario, proc_id, f"[{i.id}] {i.texto_exigencia()}. Constatado: {obs}", i.fundamento,
                              justificativa=obs if proc["rodada"] > 1 else "", ip=ip)
    with transacao(con):
        pr.evento(con, proc_id, usuario, "qualificacao_negativa", f"Rodada {proc['rodada']}: {len(nc)} item(ns) não conforme(s) – nota devolutiva")
    return {"resultado": "negativa", "exigencias": len(nc)}


def pendencias(con, ato) -> list[str]:
    """Motivos que impedem o ato de seguir para a conferência por causa do exame de qualificação."""
    if not exige_qualificacao(ato["tipo"]):
        return []
    from . import procedimentos as pr
    proc = um(con, "SELECT * FROM procedimentos WHERE ato_id = ?", ato["id"])
    if not proc:
        pid = pr.garantir(con, ato)
        proc = um(con, "SELECT * FROM procedimentos WHERE id = ?", pid)
    if um(con, "SELECT 1 FROM exigencias WHERE procedimento_id = ? AND situacao = 'aberta'", proc["id"]):
        return ["Há exigências abertas na nota devolutiva: cumpra-as e registre o reingresso."]
    if proc["qualificacao_ok_rodada"] != proc["rodada"]:
        s = situacao(con, proc)
        return [f"Exame de qualificação não concluído (rodada {proc['rodada']}: {s['marcados']} de {s['total']} itens marcados). "
                "Conclua a guia de qualificação no procedimento."]
    return []


def resumo_json(con, proc) -> str:
    s = situacao(con, proc)
    return json.dumps({i.id: (s["respostas"][i.id]["estado"] if s["respostas"].get(i.id) else "") for i in s["itens"]})
