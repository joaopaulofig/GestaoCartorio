# Relatório de testes para homologação — Sistema Cartorário RN

**Data:** 12/12/2026
**Versão testada:** pasta `versao-pr20` (sem git), servidor `http://127.0.0.1:8020`, modo demonstração
**Identificação dos arquivos (SHA-256, início):** `servicos.py` f8130c3d32de60c6 · `fluxo.py` c99298470a678dac
**Testes automáticos do projeto:** 197 de 197 passando

## Veredito

**Ainda não está pronto para homologação.** O caminho principal funciona: 27 dos 30 atos fecharam as 7 etapas na primeira passagem e o balcão passou inteiro. Das 3 recusas, a abertura de matrícula passou depois com dados completos; lavratura e cancelamento de protesto foram bloqueados pelo prazo legal (correto) e passaram depois numa cópia do banco com o apontamento retrodatado. Porém há defeitos que produzem documento com fé pública errado ou incompleto, e que quebram a auditoria, o backup e a remessa de selos.

| Gravidade | Qtde. |
|---|---|
| Bloqueante | 6 |
| Alta | 2 |
| Média | 3 |
| Baixa | 4 |

## Bloqueantes

### B1. Certidão sai selada, paga e entregue sem conteúdo
- **Onde:** Registro de Imóveis, certidão de matrícula (`RI-CERT`), documento em `/atos/36/documento`.
- **Passos:** abrir `RI-CERT` para a matrícula 1, deixar o campo "Conteúdo conferido" vazio (é opcional) e seguir até a entrega.
- **Obtido:** o documento declara "reprodução fiel e integral da MATRÍCULA nº 1" e, no lugar do conteúdo, imprime **"(transcrever/anexar o conteúdo conferido)"**. Também imprime "Títulos prenotados e pendentes de registro: **nenhuma**" **havendo título pendente**: a prenotação do procedimento 36 (ato 37, rascunho) sobre a matrícula 1.
- **Esperado:** o sistema transcrever a matrícula e os títulos pendentes, ou impedir a selagem.
- **Causa:** `cartorio/certidoes.py`, `preparar_dados()` preenche o texto de espera; o campo é `obrigatorio=False` em `catalogo/ri.py:230`.
- **Mesmo mecanismo (visto no código, não executado vazio):** certidões de Notas, RCPN, RTD e RCPJ.
- **Também executado:** certidões de Notas, RCPN e RTD e a averbação do registro civil saem seladas e entregues citando livro, folha, registro ou matrícula **que não existem no acervo** (digitados livremente). Liga-se à pendência já conhecida de selecionar livro/folha/termo no acervo.

### B2. Certidão negativa de protesto é selada para pessoa protestada
- **Onde:** `cartorio/catalogo/protesto.py`, `PROT-CERT`.
- **Passos (cópia do banco, apontamento retrodatado):** lavrar o protesto contra o CPF 111.444.777-35; em seguida pedir a certidão desse CPF e deixar o resultado "Negativa", que é o padrão.
- **Obtido:** certidão selada e entregue: "**NÃO CONSTA** protesto em nome de Maria Souza (111.444.777-35)".
- **Causa:** o resultado, a quantidade e a relação são digitados pelo operador. `PROT-CERT` não tem consulta nem obrigação de pesquisa em `obrigacoes.py`.
- **Esperado:** o sistema calcular o resultado a partir dos protestos lavrados e não cancelados.

### B3. Trilha de auditoria quebrada e teste de backup reprovado
- **Passos:** Administração → Backup → gerar → **Testar**. Ou `python -m cartorio verificar` com `CARTORIO_BANCO` apontando para o banco.
- **Obtido:** "Falha no teste: integridade do banco ou cadeia de auditoria inválida" / "CADEIA QUEBRADA no evento 6".
- **Já existia antes destes testes:** a cópia do banco feita antes deles já tem 5 bifurcações na cadeia. Um banco recém-criado está íntegro.
- **Causa provável:** `cartorio/auditoria.py`, `registrar()` lê o último hash e insere sem transação exclusiva. Os eventos 5 e 6 (duas imagens do cartão de autógrafo carregadas no mesmo segundo) têm o mesmo `hash_anterior`.
- **Correção sugerida:** ler e inserir dentro de `BEGIN IMMEDIATE`, e criar teste com acessos simultâneos.

### B4. Seis selos recusados na transmissão ao SIEX
- **Passos:** Selos → Transmitir pendentes. **Obtido:** "Transmitidos: 0; com erro: 6".
- **Falta o status do andamento (3 selos):** 2 dos 3 selos de `RCPN-CAS` (`catalogo/rcpn.py`, linhas 168 e 171: serviços 2300103 e 2300108 sem `status=`) e o de `RCPN-CERT`.
- **Falta a tag `<partes>` (3 selos):** `RTD-REG` (serviço 2500111), `RCPJ-CONST` (2400101) e `RI-MAT` (2600101).
- **Esperado:** todo selo sair com os campos obrigatórios, e a falta ser apontada antes da selagem.

### B5. Lançamento na matrícula fica com o número em branco
- **Onde:** `/ri/matriculas/1`, registros e averbações.
- **Obtido:** o texto gravado começa com **"R-________/1"** e **"AV-________/1"**. O título do bloco mostra "R-1/1", mas o corpo não.
- **Esperado:** o número atribuído no registro substituir o espaço no texto gravado.

### B6. Minutas de Notas incompletas (já conhecido: textos pendentes de revisão do tabelião)
- **Onde:** `NOT-INV`, `NOT-DIV`, `NOT-UE`, `NOT-ATA`, `NOT-TEST` (etapa 4).
- **Obtido:** o texto padrão é um único parágrafo. Na união estável: nomes, CPF, data de início, regime, "Livro ___, folha ___". Faltam abertura da escritura, qualificação completa, declarações legais, fecho "lida e achada conforme" e assinaturas das partes, testemunhas e advogado.
- **Comparação:** compra e venda e procuração têm texto completo.
- **Observação:** o texto é editável, mas não serve como modelo. Precisa de redação aprovada pelo tabelião.

## Altas

### A1. Exame aprovado com a qualificação recusada
- **Passos:** `RI-REG-CV` sobre a matrícula 1 com transmitente que não é mais o titular. A etapa 2 recusa (correto, quebra de continuidade). Em seguida, concluir a etapa 3.
- **Obtido:** "Exame aprovado (qualificação positiva)", 22 de 22 conforme, com a etapa 2 pendente (`/procedimentos/36/fluxo/3`).
- **Esperado:** etapa 3 bloqueada até a etapa 2 ser concluída. A etapa 4 já bloqueia, então o ato não chegou a ser selado.

### A2. Documento afirma assinatura ICP-Brasil e QR Code
- **Onde:** texto das certidões ("Certidão eletrônica assinada com certificado ICP-Brasil e QR Code de verificação").
- **Obtido:** o documento emitido traz uma linha para assinatura manual; não vi assinatura digital aplicada.
- **Esperado:** a frase aparecer só quando a assinatura eletrônica for de fato aplicada.

## Médias

- **M1. Atos sem cobrança aparecem como divergência.** Pagamento de título (`PROT-PAGO`) e desistência (`PROT-RET`) saem com R$ 0,00 e em `/caixa/relatorios` figuram como "selado sem pagamento integral (possível estorno posterior)". Se devem ou não cobrar depende da pendência N2 (emolumentos do protesto).
- **M2. Links que levam a "Acesso negado".** Escrevente, atendente e auditor veem link para o Caixa e recebem 403. O perfil encarregado (DPO) recebeu 403 em 19 links navegando a partir do próprio painel.
- **M3. NFS-e não emite na demonstração sem configuração manual** (CNPJ e código IBGE). Depois de configurar em Administração → Fiscal, emissão, XML e cancelamento funcionaram. Sugestão: a demonstração já vir configurada.

## Baixas

- **b1.** A porta de entrada mostra campos sem relação com o ato (ata notarial pede valor do negócio, área construída, zona e livro de origem).
- **b2.** Em Notas, a etapa 1 aparece como "Prenotação", termo do Registro de Imóveis.
- **b3.** Descrição da tabela de custas truncada no documento: "(gratuito – Lei 9.534/1997) registrador). Registro de nascimento…".
- **b4.** Cancelar um rascunho sem selo informa "Os selos foram cancelados e comunicados ao SIEX".

## Resultado por serviço

"OK" significa que o ato percorreu o ciclo até selo, entrega e documento. Não significa texto juridicamente revisado.

| Competência | Serviço | Resultado |
|---|---|---|
| Notas | Compra e venda, doação, procuração | OK |
| Notas | Inventário, divórcio, união estável, ata, testamento | Fluxo OK, texto incompleto (B6) |
| Notas | Certidão; traslado | OK no fluxo (ver B1) |
| Imóveis | Registro de compra e venda | Fluxo OK (B5, A1) |
| Imóveis | Averbação | Fluxo OK (B5) |
| Imóveis | Abertura de matrícula | OK com dados completos (B4) |
| Imóveis | Certidão | **Falha** (B1) |
| Imóveis | Encerramento diário, indicadores | OK |
| Registro Civil | Nascimento, óbito, averbação | OK |
| Registro Civil | Casamento, certidão | OK no fluxo (B4) |
| Protesto | Apontamento, pagamento, desistência | OK (M1) |
| Protesto | Lavratura, cancelamento | Bloqueio correto pelo prazo; ciclo completo OK na cópia retrodatada (lavratura sai sem selo, pendência N2) |
| Protesto | Certidão | **Falha** (B2) |
| Protesto | Lote por arquivo CSV | OK |
| RTD | Registro, notificação, certidão | OK (B4 no registro) |
| RCPJ | Constituição, averbação, certidão | OK (B4 na constituição) |
| Balcão | Cartão de autógrafo, firma por semelhança, autenticidade e veículo, autenticação, etiquetas, recebimento | OK |
| Financeiro | Caixa (abrir, receber, estornar, fechar), livro caixa (despesa, estorno, termos, CSV), NFS-e | OK (M1, M3) |
| Gestão | Selos (lote, cancelamento, validação pública), envio manual às centrais, LGPD, feriados, usuários | OK |
| Gestão | Transmissão ao SIEX | **Falha** (B4) |
| Gestão | Teste de backup | **Falha** (B3) |

## Controles que funcionaram

- Registro bloqueado antes de conferência e pagamento; selagem repetida recusada.
- Ato selado não pode ser cancelado.
- Quebra de continuidade no registro apontada; abertura de matrícula incompleta recusada.
- Lavratura antes dos 3 dias úteis e cancelamento de título não protestado recusados.
- CPF inválido recusado; atendente não confere; auditor não cria; escrevente não opera caixa; caixa não estorna.
- Devolução para correção e reenvio funcionaram.
- Varredura de telas e links com os 7 perfis: nenhum erro 500.
- Emolumentos conferidos por soma em escritura de compra e venda; ISS de 5% sobre os emolumentos.

## Comparação com os relatórios anteriores

| Item | Situação hoje |
|---|---|
| N1 (lavratura antes do prazo) | Corrigido, confirmado em execução |
| N4 (continuidade registral), N5 (matrícula incompleta) | Corrigidos, confirmados (ver A1) |
| C-1 (cancelar ato selado), CPF inválido | Corrigidos, confirmados |
| N2 (selo e emolumentos na lavratura do protesto) | **Aberto** |
| Livro/folha/termo digitados à mão | **Aberto** (ver B1) |
| MFA, integrações reais, NFS-e real | **Aberto** (simulado ou desligado na demonstração) |
| Restauração de backup por comando; fluxo de CI | Comando e `.github/workflows/testes.yml` existem; **não executei nenhum dos dois** |
| Três cópias divergentes do código | **Aberto** (bloqueante 1 da auditoria de 12/12) |

## Como os testes foram feitos e limites

- **Pela tela (Chrome):** login, porta de entrada de uma ata notarial até a etapa 2, e conferência visual de B1, B5 e A1.
- **Por HTTP contra o mesmo servidor:** os 30 atos, o balcão, financeiro, gestão e perfis, com um roteiro simulando os envios de formulário. Erros que só apareçam com o JavaScript da tela podem não ter sido vistos.
- **Dados fictícios e genéricos:** os campos de texto receberam conteúdo de teste e os anexos são PDFs fictícios mínimos, então não houve revisão jurídica das minutas com dados realistas.
- **Protesto lavrado:** testado em processo, sobre cópia do banco com o apontamento retrodatado; o servidor em uso não foi alterado nesse passo.
- **Fluxo pela tela:** não foi concluído um ato inteiro clicando; o envio de arquivo pelo navegador não foi testado.
- **Não testado:** nota devolutiva e dúvida registral, MFA (desligado na demonstração), integrações reais, impressão física, celular, troca de senha, edição da tabela de emolumentos, importação de selos e comparação dos valores com o PDF oficial do TJRN.
- **Configuração a revisar na homologação:** a demonstração permite que quem redige também confira (segregação desligada).

## Estado do banco de demonstração

Os testes gravaram atos, pagamentos, selos, um usuário (`teste.fic`), um feriado, um backup e uma configuração fiscal fictícia. O banco anterior aos testes está em `dados\treinamento.db.antes-testes-2026-12-12`.

## Ordem sugerida de correção

1. B1 e B2 (certidões).
2. B3 (auditoria e backup).
3. B4 e B5 (selos e matrícula).
4. A1 e A2.
5. B6 (redação das minutas, com o tabelião).
6. Médias e baixas; depois repetir o roteiro completo, incluindo o protesto após o prazo.
