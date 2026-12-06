# Fluxo único em 7 etapas (todas as competências)

Pedido de João em 2026-12-06. Código: `cartorio/fluxo.py`, telas em `procedimentos/fluxo.html`, rotas em `cartorio/rotas/fluxo_rotas.py`.
Abra pelo procedimento (aba "Fluxo em 7 etapas") ou por `/procedimentos/{id}/fluxo`. Serviços que esperam retirada aparecem em `/prontos`.

| Etapa | O que acontece | Reaproveita |
|---|---|---|
| 1 Prenotação | Tipo de serviço, apresentante, descrição do que foi entregue e **precota** (orçamento) pela tabela TJRN | protocolo, `servicos.calcular` |
| 2 Qualificação | Partes e imóvel/objeto; ao concluir, o título entra no **cadastro de contraditório** (RI) e, se já houver título para a mesma matrícula, o aviso informa a prioridade posterior | passo a passo do ato, `acervo.matriculas_citadas` |
| 3 Exame | Check-lists de qualificação, nota devolutiva e exigências | `qualificacao.py` |
| 4 Minuta | Texto do ato com campo de edição e, ao lado, a prévia na matrícula impressa; escolha de quem assina (escreventes e tabelião); **selos emitidos para cada serviço e inseridos na minuta**; aprovação; envio à conferência | `acervo` (versões e aprovação), `selos` |
| 5 Pagamento e registro | Conferência gera a cobrança; só registra com o pagamento confirmado; imprime **apenas o trecho** do ato, na linha da folha em que ele cai | `servicos.conferir/selar`, caixa |
| 6 Digitalização | O serviço trava: só conclui quando a folha é escaneada e o sistema **compara o espaço devido** (linhas e folhas) com o escaneado | `acervo.guardar_documento` |
| 7 Entrega | Aviso de serviço pronto ao balcão; registro de **quem retirou ou para quem foi enviado, com data e hora** | `procedimentos.registrar_entrega` |

Parâmetro **Fluxo único em 7 etapas** (Administração → Parâmetros): *obrigatório* (padrão) trava a passagem fora de ordem (envio à conferência só pela etapa 4, selo só depois da etapa 4, entrega só depois da digitalização e do aviso, protocolo só conclui depois da digitalização); *orientado* mostra as etapas mas mantém as telas antigas livres (demonstração e testes antigos).

## Adaptações por competência
- **RI**: contraditório (LRP art. 190); prévia e trecho usam a descrição e os lançamentos da matrícula; espaço = linhas da matrícula.
- **Notas**: sem contraditório; a etapa 5 pede a confirmação de leitura e assinatura (CC art. 215); trecho = texto lavrado.
- **Registro Civil**: ato sem emolumento (Lei 9.534/1997) passa pela etapa 5 sem pagamento; certidões continuam cobradas; sem contraditório.
- **Protesto**: emolumentos postergados (CN TJRN art. 615-B) não impedem o registro; prazos continuam no painel de prazos; sem contraditório.
- **RTD e RCPJ**: sem contraditório; ordem de apresentação pelo protocolo.
- **Certidões e serviços sem livro**: a etapa 6 só arquiva a cópia digitalizada (sem espaço a comparar).
- **Balcão (firmas, autenticações)**: mantém o atendimento próprio e fica fora das 7 etapas.

## Decisões e pendências (dependem do oficial ou de norma)
- **Selo na etapa 4**: os selos são *reservados* do estoque, aparecem na minuta e ficam presos ao ato; o consumo e a transmissão ao SIEX ocorrem no registro, depois do pagamento (um selo emitido antes do pagamento e do registro seria irreversível em caso de desistência). Se o oficial quiser a emissão definitiva na etapa 4, é troca de um ponto (PEND-FL-03).
- **Linhas por folha e caracteres por linha** (padrão provisório 40 e 90) são parâmetros; a regra de paginação dos livros fora do RI também (PEND-FL-01).
- **Comparação do escaneado**: confere o número de folhas do PDF e a última linha lida; leitura automática da imagem depende de integração com o escâner (PEND-FL-02).
- **Prioridade do contraditório** pela ordem de cadastro no sistema (PEND-FL-04).
- Texto das minutas continua pendente de revisão do oficial (ver `cartorio/catalogo/clausulas.py`).

## Unificação (v10): um único procedimento por serviço
- **Prenotação é a etapa 1.** No RI, ao concluir a etapa 1 o sistema gera o nº da prenotação (numeração atômica do Livro 1, PR 14), grava a prenotação com data e hora e a vincula ao serviço. O número não se digita em lugar nenhum (o campo aparece como "Gerado pelo sistema"). O título é preenchido com a descrição do que foi entregue.
- **Prenotação e nota devolutiva deixam de ser itens do menu do RI.** Continuam existindo no Livro 1 e nos prazos, mas o serviço é um só (compra e venda, averbação, abertura de matrícula, certidão...). A nota devolutiva sai do exame (etapa 3).
- **O passo a passo antigo deixou de ser um caminho à parte.** As telas de partes, imóvel e declarações continuam, mas abrem de dentro das etapas 2, 3 e 4 do fluxo, com a mesma linha 1 a 7 no topo; ao terminar voltam à etapa. Novo atendimento já abre na etapa 1.
- **Cobrança única:** o emolumento da prenotação (Tabela TJRN 2600103) entra na cobrança do serviço e é pago na etapa 5.
- **Pendência para o oficial (PEND-FL-06):** a prenotação passa a ter número e data na etapa 1, antes do pagamento. A LRP art. 206-A admite prenotar com pagamento posterior do saldo, mas o oficial deve confirmar se quer exigir depósito prévio.
- **Protesto:** apontamento, lavratura, pagamento, retirada e cancelamento continuam sendo atos encadeados do mesmo título (cada um com as 7 etapas), porque a lei os trata como atos distintos no tempo.
