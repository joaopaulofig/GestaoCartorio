# 13. Nota fiscal (NFS-e), CNPJ técnico, livro caixa e calendário (versão 4)

Implementado em 04/12/2026 em modo simulado/homologação. Testes: `tests/test_fiscal.py`.

## 1. O que foi pesquisado

| Tema | Achado | Fonte |
|---|---|---|
| Emissão pelo cartório | A ANOREG/BR (Recomendação 002/2026) orienta emitir NFS-e individualizada por operação já agora; a obrigatoriedade com destaque de IBS e CBS começa em 01/01/2027; usar o CNPJ existente da serventia (o CPF do titular é admitido em caráter transitório); se o município exigir nota única mensal do ISS, emitir as duas coisas | irtdpjbrasil.org.br (07/10/2026) |
| Padrão da NFS-e | Layout nacional atualizado pela NT 009 (LC 214/2025): grupo IBSCBS e campos de identificação de pessoa jurídica alfanuméricos | contabeis.com.br (10/06/2026); gov.br/nfse NT 007 |
| "CNPJ técnico" | **O termo não aparece** na NT 007 nem na parte lida do FAQ v1.4. Há apenas a pergunta 17.7 (certificado de integrador/software house) e a 12.4 (serviço notarial no CPF do titular ou no CNPJ da serventia), cujas respostas não foram lidas | gov.br/nfse |
| Livro caixa | Provimento CNJ 45/2015: Diário Auxiliar da Receita e da Despesa (arts. 1º "b", 2º, 5º a 12) | texto integral do provimento (IRIB) |

## 2. Interpretação do "CNPJ técnico"

Adotada: **CNPJ do desenvolvedor/integrador (software house) do sistema emissor**, distinto do CNPJ da serventia (emitente). É cadastrado em Administração → Fiscal e NFS-e, validado (aceita CNPJ alfanumérico, módulo 11) e gravado em cada nota (bloco `infTecnico` do XML e rodapé da visualização) para rastreio. Se a leitura correta for outra (por exemplo, o CNPJ do emitente como identificação técnica no Ambiente Nacional), basta mudar o campo usado no XML; a configuração do emitente já é separada.

## 3. NFS-e

- Uma nota por **ato concluído, oneroso e integralmente pago**; botão "Emitir NFS-e" no protocolo e lista em Notas fiscais.
- Valor do serviço = **emolumentos** (base do ISS). FDJ, FRMP, FCRCPN e FUNAF aparecem como repasses fora do valor do serviço. ISS destacado com a alíquota do cadastro da serventia.
- IBS e CBS: destaque informativo com alíquotas configuráveis (padrão de teste 0,1% e 0,9%).
- Emitente por CNPJ da serventia (recomendado) ou CPF do titular; inscrição municipal, código IBGE, série, cTribNac (padrão 210101, item 21.01 da LC 116/2003), NBS opcional.
- Ambientes: simulado e homologação. **Nada é transmitido**: o XML (DPS/NFS-e simplificada, não assinado), a chave de 50 posições (simulada) e o hash SHA-256 ficam guardados. Marca d'água "SEM VALOR FISCAL". Cancelamento com motivo; o ato pode receber nova nota.
- Permissões: `nfse.ver` e `nfse.emitir` (caixa, oficial e administrador; escrevente só consulta).

## 4. Livro Diário Auxiliar da Receita e da Despesa

- Receita por especialidade, no dia do ato, só emolumentos (repasses e depósitos prévios ficam fora, art. 6º, §3º). ISS entra como despesa automática (art. 8º).
- Despesas lançadas pelo usuário, por categoria do art. 8º, com fornecedor e comprovante (guardar 5 anos). Imutáveis: correção só por estorno.
- Soma mensal, saldo, saldo para o IR (despesas não dedutíveis, art. 12), balanço anual mês a mês, exportação CSV, impressão e termos de abertura e encerramento com registro da lavratura. O visto da autoridade judiciária (art. 11) é feito no papel.
- O provimento não traz anexo: o modelo é o "usual da forma contábil" (art. 5º). Modelos em `modelos-v4/`.

## 5. Calendário

Feriados municipais e pontos facultativos cadastráveis; os prazos de prenotação do RI passam a pular esses dias. O prazo do protesto ainda usa só os feriados fixos.

## 6. Pendências novas (somam-se ao capítulo 12)

| ID | Ponto a conferir |
|---|---|
| PEN-16 | Alíquotas e regime de IBS/CBS para serventias em 2026 e 2027, e campos exatos do grupo IBSCBS (anexo da NT 007/009) |
| PEN-17 | Resposta da FAQ da NFS-e (itens 12.4 e 17.7) sobre CPF do titular × CNPJ da serventia e uso de integrador; confirmar se existe campo de identificação do software emissor |
| PEN-18 | Adesão do município ao padrão nacional e exigência de nota mensal consolidada para o ISS |
| PEN-19 | Se o ISS destacado ao usuário deve integrar o valor do serviço na nota, ou ficar apenas como tributo informado |
| PEN-20 | Regras do CN RN/TJRN sobre escrituração eletrônica do Diário Auxiliar e visto anual |

## 7. O que continua fora (planos 10 e 11)

Ondas 1 a 7 do plano de implementação (motor de procedimento, exigências, prazos por especialidade, habilitação do Registro Civil, lote de protesto e demais) **não** foram feitas nesta versão; o plano continua válido.

## 8. Onda 1 (motor de procedimento) – primeira entrega

Implementado em 04/12/2026 (`cartorio/procedimentos.py`, testes em `tests/test_procedimentos.py`).

**Feito**
- Visão `pedidos` (o protocolo atual é o Pedido). Cada ato não-balcão ganha um **Procedimento** (migração automática e idempotente dos atos existentes, sem alterar nenhum ato selado), com número jurídico (prenotação no RI) e histórico somente inclusão.
- **Eixos de situação** lado a lado na tela do procedimento: fase, qualificação, escrituração, financeiro, selo, livro e entrega. São derivados do estado real do ato, da cobrança e dos selos, para nunca divergirem.
- **Prazos** (painel com vence hoje, em 3 dias, vencidos): RI (10 e 20 dias úteis, com o calendário da serventia), cumprimento de exigência (data informada) e retirada (configuração operacional de 30 dias, não é prazo legal). Prazo vencido gera **tarefa para o oficial** e nunca cancela nada.
- **Tarefas e Minhas tarefas** por papel (atendente, escrevente, oficial, caixa), por prazo e, no RI, pela ordem da prenotação. Criadas e encerradas automaticamente conforme a fase.
- **Exigências, rodadas e nota devolutiva**: exigência com fundamento; reingresso abre nova rodada preservando a anterior; exigência em rodada posterior exige justificativa (LRP art. 198); nota devolutiva imprimível.
- **Entrega**: retirada com nome e documento, só depois de formalizado e quitado.

**Ainda falta na onda 1**
- Cobrança no momento certo por especialidade (hoje continua a regra anterior: cobrança na conferência).
- Fases configuráveis por tipo de ato (as fases hoje são derivadas e iguais para todos) e distribuição manual de tarefas.
- Aviso ao cliente, "dúvida" como procedimento ligado, reunião de prenotação e registros num único procedimento, `minutas` e `participacoes`.
- Prazos legais por espécie além do RI, pendentes das conferências do capítulo 12.

## 9. Ondas 0 a 7 (implementação)

Telas novas: `/livros` (termos de volume), `/ri/encerramento`, `/ri/indicadores`, `/protesto/painel` e lote CSV, `/notas/agenda`, `/rcpn/anotacoes`, `/rcpj/entidades`, `/indices`, `/relatorios/mensal` (CSV), `/admin/centrais`, `/admin/fluxos` e a consulta pública `/andamento`. Na tela do procedimento: documentos com SHA-256 e conferência, participantes com qualificação congelada, minuta versionada com aprovação, e blocos por especialidade (RI: apto, dúvida, desistência com devolução; Protesto: intimação, sustação, repasse; Notas: verificações, PLD/COAF, traslado; RCPN: habilitação, edital, oposição, certidão; RTD: diligências).

Limites: centrais e assinatura continuam simuladas; valores normativos não confirmados são parâmetros da serventia (PEN-xx, capítulo 12); novas famílias de atos (doação, hipoteca, alienação fiduciária etc.) ainda não foram cadastradas no catálogo.
