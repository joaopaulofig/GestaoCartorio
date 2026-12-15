# Resultado da homologação — 14/12/2026

Roteiro: `roteiro-homologacao.md` v1. Base: `91a7d84` mais as correções abaixo (não commitadas). Demonstração, porta 8021, Chrome via chrome-devtools. Testes automáticos ao final: 221 passam (com `PYTHONUTF8=1` e o `.venv` da pasta pai, diferente do `iniciar-demonstracao.cmd`).

**Como foi testado.** Parte na tela, parte por um motor que preenche e clica numa janela separada, parte por requisição, parte só por teste automatizado. Legenda: OK, Parcial, NT (não testado na tela), Dep. (depende de B-xx).

## Corrigido nesta rodada

1. Apresentante com CPF novo derrubava a entrada (erro 500), em `fluxo_rotas.py`.
2. `/ri/encerramento` e `/livros` davam erro 500 (filtro `data_br` ausente).
3. Minuta aprovada não acompanhava mudança nos dados. Agora: texto não editado é regerado sem aprovação; texto editado perde a aprovação.
4. Matrícula podia ser registrada com "________". A etapa 4 agora recusa (só RI Livro 2).
5. Ato pago ficava sem saída quando a matrícula mudava depois da aprovação. Agora dá para revalidar, o número R-/AV- avança e não se registra versão sem aprovação.
6. "Devolver" recusado apagava a marca da etapa 4 e prendia o ato.
7. Digitalização ignorava o nº de folhas em imagens; TIFF agora exige informar.
8. Etapa 3 passou a mostrar o que falta, com link.
9. Formulário de entrada devolve o que foi digitado após erro (não conferido na tela); aviso quando o CPF já tem outro nome cadastrado.
10. Erro 500 no cancelamento de selo com motivo não numérico.
11. IBS/CBS agora nasce desligado em instalação nova (o banco atual mantém ligado).
12. Teste de filiação lia arquivo sem UTF-8.

13. Usuário restrito a uma competência via, em `/protocolos`, os protocolos e nomes das outras (AD-03).

Com teste automatizado novo: 2, 3, 4, 6 e 13 (1 também). As demais correções não têm teste próprio. A 9 foi conferida na tela; a 5 só em parte.

Como reproduzir os principais (antes da correção): 1) averbação no RI com apresentante de CPF novo; 3) aprovar a minuta e trocar o código CNIB; 5) registrar outro ato na mesma matrícula antes do registro; 6) devolver ato com motivo de menos de 5 letras; 13) entrar com usuário só de Notas e abrir `/protocolos`.

## Falta decidir (não alterado)

- **Compra e venda não aceita vendedor pessoa jurídica** (só CPF na etapa 2).
- **Exigência gerada pelo exame fica sem prazo.** Definir o prazo.
- **F-14:** o roteiro diz que a pesquisa nos indicadores só alerta; o sistema bloqueia (PEN-34, proposta interna).
- ITBI e CNIB só são cobrados ao concluir a etapa 4.
- **AD-01: permissões individuais (somar/retirar sobre o perfil) não existem**; só perfil e competências.
- **RI-03:** a compra e venda foi registrada na matrícula 1 com título anterior ainda pendente; o sistema só avisou (LRP arts. 186 e 190-191).
- As 7 prenotações embutidas contam como atos **gratuitos** no relatório mensal e como "concluídos sem selo".
- **F-08:** o roteiro espera devolução do selo ao estoque ao refazer a minuta; o sistema mantém a reserva se quantidade e tipo não mudam.
- Atualizações do `app.js` podem demorar a chegar ao navegador (sem controle de cache): usar Ctrl+F5.
- Selo de ano anterior aparece como "Disponível" (há aviso no painel; o código não o sorteia).

## 0. Preparação

0.1 Parcial (PR 19 não conferido pelo número) · 0.2 OK após a correção 12 · 0.3 OK (1023 eventos íntegros) · 0.4 OK (tela aberta) · 0.5 OK (tela aberta) · 0.6 OK (backup gerado)

## 1. Fluxo de 7 etapas

| Caso | Resultado | Obs. |
|---|---|---|
| F-01, F-02, F-03, F-05, F-07, F-09, F-10, F-13 | OK | |
| F-04 | Parcial | soma prenotação + registro + ISS; segundo ato não adicionado |
| F-06 | Parcial | exigência sem prazo |
| F-08 | Diverge | ver decisões |
| F-11 | OK após correções 3 e 4 | numeração sem buracos não conferida item a item |
| F-12 | OK após correção 7 | divergência de linha recusada (teste automatizado) |
| F-14 | Diverge | ver decisões |

## 2. RI

RI-01 OK · RI-02 NT · RI-03 OK · RI-04 NT · RI-05 Parcial (compra e venda, averbação, abertura de matrícula e certidão concluídas; na segunda rodada a abertura parou por dados de teste incompletos) · RI-06 NT · RI-07 Parcial · RI-08 OK · RI-09 Dep. B-05 (a tela abre após a correção 2) · RI-10 NT · RI-11 ver seção 9

## 3. Notas

NT-01 OK (até a entrega; exige documentos e certidão) · NT-02 OK · NT-03 OK (bloqueia sem RCTO/CENSEC; inventário e testamento não foram além) · NT-04 OK (teste automatizado) · NT-05 OK · NT-06 OK (traslado com o mesmo selo) · NT-07 Parcial (abre o ato cobrado; não concluído) · NT-08 Parcial (agenda abre) · NT-09 revisão do oficial

## 4. Protesto

PT-01 Parcial (faixas não variadas) · PT-02 NT · PT-03 OK (lavratura barrada antes de 3 dias úteis) · PT-04 Parcial (entrega barrada por saldo do repasse) · PT-05 NT (prazo impede lavrar hoje; Dep. B-03) · PT-06 Parcial (só as recusas) · PT-07, PT-08 NT · PT-09 Parcial (certidão concluída; busca de 5 anos não conferida)

## 5. RCPN

RC-01 Parcial (até a entrega; autopreenchimento não conferido) · RC-02 Parcial (casamento e óbito até a entrega; DNV/DO não conferidos) · RC-03 NT · RC-04 OK · RC-05, RC-06 Dep. B-01/B-02

## 6. RTD e RCPJ

TD-01 OK · TD-02 OK · TD-03 NT · TD-04 OK · TD-05 Parcial (certidão de RTD concluída; a de RCPJ recusou dado inválido do teste)

## 7. Balcão

Executado na tela: BA-01, BA-02, BA-03, BA-04, BA-05, BA-06, BA-11, BA-12 (troco R$ 2,32 em R$ 20,00) OK · BA-09 OK (recusou acima da prévia) · BA-13 Parcial (lista mostra; filtro não testado). Só por teste automatizado: BA-07, BA-08, BA-10.

## 8. Selos, NFS-e, livro caixa

SE-01 Parcial (os sem selo são as 7 prenotações embutidas e um PROT-PAGO) · SE-02 OK · SE-03 Parcial · SE-04 NT (teste passa) · SE-05 OK (selo usado não tem cancelamento) · SE-06 NT · SE-07 Dep. B-06
NF-01 OK (recusa CNPJ inválido) · NF-02 Parcial (1 nota por ato pago; emolumento e ISS conferem) · NF-03 corrigido · NF-04 OK (XML bem formado; nota cancelada) · NF-06 NT · NF-05 OK (simulado) · Dep. B-07
LC-01 OK (abrir, receber, estornar, fechar) · LC-02 OK · LC-03 Parcial (termos e CSV abrem; não comparados com o modelo) · LC-04 Parcial (feriado salvo; prazos já criados não mudam, novos consideram pelo código) · LC-05 OK (emolumentos batem com o livro: R$ 5.369,60) · LC-06 Dep. B-08

## 9. Certidões

CE-01 Parcial (pelo fluxo de RI, Notas, Protesto, RCPN, RTD) · CE-02 a CE-08 NT na tela (`tests/test_certidoes.py` passa)

## 10. Centrais

CN-01, CN-02, CN-04, CN-05 NT (a tela da fila abre) · CN-03 Dep. B-06 · CN-06 Dep.

## 11. Administração, segurança e LGPD

AD-01 FALHA (sem permissões individuais) · AD-02 OK (11 telas; caixa, atendente e auditor só leem selos/encerramento, POST dá 403) · AD-03 OK após correção 13 · AD-07 OK · AD-09 Parcial (backup pela tela) · AD-11, AD-13 Parcial · AD-05, AD-06, AD-10, AD-12, AD-14 NT · AD-04, AD-08 Dep. B-05 · AD-15 em aberto

## Segunda passada (após o commit 66054a8)

Estes vereditos substituem os das seções acima.

| Casos | Resultado | Como |
|---|---|---|
| RI-02, SE-04, PT-08 | OK | testes de concorrência e virada de ano |
| RC-03 | OK | teste de nascimento gratuito |
| CE-02, CE-03, CE-05, CE-06 | OK | testes de prazo; código 2601578 e check-lists conferidos no código |
| CE-04 | Parcial | QR Code no bloco do selo (no código); texto de validade não encontrado |
| AD-05, AD-10 | OK | linha de comando em banco de cópia (os `.cmd` não foram executados): senha redefinida, backup adulterado recusado, válido restaurado |
| AD-06 | OK | a sessão expirou sozinha após a inatividade |
| AD-09 | Parcial | `agendar-backup.cmd` não executado (criaria tarefa no Windows) |
| AD-11 | OK | consulta do item 2200569 |
| AD-12 | Diverge | instalação nova: IBS/CBS desligado e fluxo obrigatório OK; **repasse do protesto = 1 dia útil**, roteiro pede 5 (Lei 9.492/1997, art. 19: 1º dia útil). Decidir |
| AD-13 | OK | relatório do titular, solicitação, incidente, eliminação de contatos |
| AD-14 | Parcial | HSTS por teste; proxy real não testado |
| PT-07 | OK | painel confere com os 3 títulos em curso |
| PT-02 | Diverge | a tela só **importa** CSV; não há "gerar" lote CENPROT |
| TD-03 | OK | entidade e diretoria vigente |
| SE-06 | OK | aparece como TREINAMENTO |
| CN-01, CN-02 | Diverge | a tela só tem ambiente e a caixa "credencial"; segredos vêm de variáveis de ambiente e não há campo de observação |
| CN-04 | OK | reprocessar e registro manual, simulado |
| CN-05 | Parcial | DOI lista pendências por ato; CNIB e COAF não testados |
| CN-03, CN-06, NF-06 | Dep. | credenciais ou município |
| RI-06 | Parcial | trecho por teste; matrícula impressa não conferida |

Continuam sem teste: RI-04, RI-10, PT-05 (prazo), CE-07, CE-08, AD-15 e, só na tela, BA-07, BA-08, BA-10.

## 13. Rodada com dados reais

Não executada: depende dos bloqueios B-01 a B-05.

## Situação

**Não homologado.** Há decisões em aberto, casos NT e bloqueios B-01 a B-05.

## Terceira passada (RI-04, RI-10, BA-07, BA-08, BA-10)

| # | Resultado | Como foi verificado |
|---|---|---|
| RI-04 | **FALHA corrigida** | O vínculo recusava qualquer segundo registro de compra e venda sob a mesma prenotação. Agora só recusa o mesmo título na mesma matrícula (`cartorio/vinculos.py`). Teste `test_ri04_...` em `tests/test_vinculos.py`. Falta conferir na tela com o fluxo de várias matrículas. |
| RI-10 | OK | Teste `test_ri10_livro1_virada_de_folha_300`: com o contador em 298, as prenotações saem 299 (1/299), 300 (1/300), 301 (2/1) e 302 (2/2). |
| BA-07 | OK (teste automático) | `test_balcao_completo`: termo de comparecimento aguardando assinatura, e o atendimento só encerra depois da digitalização. |
| BA-08 | OK (teste automático) | O mesmo teste agora confere que placa, RENAVAM e nº do CRLV/ATPV-e ficam gravados no ato; sem o CRLV a tela recusa. |
| BA-10 | OK (teste automático) | Encerrar sem digitalizar é recusado ("Digitalize os documentos reconhecidos antes de encerrar"); com o PDF, encerra. |

Estes cinco não foram refeitos clicando no navegador.

**Prenotação única com vários serviços (teste pedido após a terceira passada): FALHA corrigida.** Num protocolo com registro de compra e venda, averbação e certidão, cada serviço que exige prenotação gerava a sua (nº 1 e nº 2 no Livro 1, mesmo título). Agora os serviços do mesmo protocolo compartilham a prenotação já gerada (`fluxo.prenotar`); a taxa 2600103 entra só no primeiro serviço; a certidão não prenota. Teste `test_varios_servicos_do_mesmo_protocolo_compartilham_uma_prenotacao`. O servidor de demonstração precisa ser reiniciado para ter a correção.

## Quarta passada: Tabela de Custas do TJRN 2026 (PDF) e serviços do RI

Detalhe em `docs/tabela-custas-ri-2026.md`.

- A tabela instalada coincide com o PDF em todos os códigos. Faltavam o 2600811 e o 260158404 (incluídos).
- O catálogo do RI tinha 4 serviços (compra e venda, averbação, matrícula e certidão); a Tabela VI cobra 17 grupos. Foram acrescentados: registro de outros títulos (cessão, divórcio, judicial, sem valor, extinção, incorporação, condomínio horizontal, loteamento), Livro 3, encerramento e fusão de matrículas, procedimentos (usucapião e intimação fiduciária) e central eletrônica; a averbação ganhou desmembramento, retificação, modificação de incorporação e averbação com valor; a certidão ganhou a eletrônica (Prov. CNJ 127) e a do Livro 3.
- Corrigido o motor: a "variante" pedida agora vence o item sem variante da mesma faixa (construção comercial cobrava o valor da residencial).
- Teste: `tests/test_tabela_ri.py` confere cada faixa contra o total do PDF; o ISS incide só nos emolumentos.
- Divergências do próprio PDF: totais dos códigos 2600385 e 2600486 não fecham com as parcelas.
- Notas (484 itens), Protesto (120), RCPN (14), RTD (43) e RCPJ (16): cada especialidade ganhou o tipo "Outros serviços da tabela de custas" (NOT-TAB, PROT-TAB, RCPN-TAB, RTD-TAB, RCPJ-TAB). Ele lista todo grupo da tabela, pede a base quando o item é por faixa (valor, área, folhas, outorgantes) e a quantidade, e cobra pelo item certo. O teste `test_avulsos_cobram_cada_item_da_tabela_pelo_total_publicado` confere os 677 itens contra o total do PDF. É uma tela única e genérica: não tem passo a passo, checklist nem minuta próprios de cada serviço; os atos que já tinham tela própria (escritura de compra e venda, procuração, nascimento, casamento etc.) continuam como estavam.

## Quinta passada: atos com tela própria de Notas e Registro Civil

Seis atos novos, com passo a passo, checklist, fluxo de 7 etapas e cobrança conferida contra o PDF: instituição de condomínio (NOT-COND, por área ou por lote, com valor máximo), pacto antenupcial, emancipação e escrituras sem valor (NOT-PACTO), revogação, cancelamento ou renúncia de procuração (NOT-REVOG), conciliação e mediação com sessões extraordinárias (NOT-MED), pedido de retificação do registro civil (RCPN-RET) e edital de proclamas para casamento em outro cartório (RCPN-EDITAL).

Já estavam cobertos e não foram refeitos: divórcio com partilha (NOT-DIV, faixa 2200527 a 2200543), habilitação, edital e dispensas (RCPN-CAS) e certidão verbo ad verbum e negativa (RCPN-CERT).

Não construídos (prioridade média): aprovação de testamento cerrado, constituição de fundação, apostilamento, certidão resumida e de procuração, traslado, Livro E, pública-forma. Continuam pelo tipo avulso. Os textos de minuta são de praxe e precisam de revisão do oficial.

## Sexta passada: instalação real (B-05) e decisões de 12/12

Instalação nova e vazia (banco separado, sem `--demo`), porta 8022.

| Item | Resultado |
|---|---|
| AD-04 | **Falhou e foi corrigido.** O MFA só era exigido de admin e oficial; agora vale para todos os perfis (SEG-02). Escrevente é levado a `/mfa/configurar` após trocar a senha. Admin e oficial confirmados. |
| RI-09 | **OK.** Escrevente é recusado ("somente pelo oficial ou pelo substituto"). Oficial antes das 17:00 é recusado ("depois do fim do expediente"). Com o expediente vencido, o oficial lavra o termo. |
| AD-08 | **OK.** Instalação nova nasce com segregação "conferência" (conferido na configuração); quem redigiu não confere (teste `test_selar_escritura_exige_leitura_e_segregacao`). |

As decisões de 12/12 estavam só em `versao-pr19`. Foram portadas por mesclagem manual, sem reverter as correções desta branch: expediente e assinatura do oficial, indicadores só alertam, repasse em 5 dias, uma prenotação com vários registros, permissões individuais, credenciais das centrais, ISS no valor do serviço da NFS-e, prazo das certidões do RI contado do pagamento. Suíte: 270 passaram.

### B-03 (lavratura do protesto "0 serviço"): sem cobrança nova

A Tabela TJRN tem um único item para o título (2100101 a 2100211, faixa pelo valor): "apresentado para protesto, sustação ou desistência". Ele já é cobrado no apontamento (ou postergado, quando o apresentante não adianta). Não existe item separado de lavratura; cobrar a faixa de novo na lavratura seria cobrança em dobro. O comportamento atual, sem serviço e sem selo próprio na lavratura (o selo do apontamento vai ao status 23), está de acordo com a tabela. Decisão pendente do oficial apenas se quiser outra interpretação.

## Sétima passada: itens refeitos contra o servidor em execução

| Item | Resultado |
|---|---|
| RI-04 | **OK.** Dois registros sob a mesma prenotação nº 8, na mesma matrícula, foram conferidos; R-5 e R-6 registrados (o segundo só depois de o transmitente ser o novo titular, por causa da continuidade, LRP arts. 195 e 237). |
| RI-10 | **OK.** Em cópia do banco, contador em 298: prenotações 299 (L1/f.299), 300 (L1/f.300), 301 (L2/f.1) e 302 (L2/f.2). |
| BA-07 | **OK.** Termo de comparecimento impresso, assinado e digitalizado antes de concluir a autenticidade. |
| BA-08 | **OK.** Placa, RENAVAM e CRLV/ATPV-e gravados no ato do veículo. |
| BA-10 | **OK.** O atendimento não encerra sem a digitalização dos documentos reconhecidos. |

As chamadas foram feitas por script contra as rotas das telas; o resultado foi aberto no navegador. RI-10 e balcão rodaram numa cópia do `treinamento.db`.
