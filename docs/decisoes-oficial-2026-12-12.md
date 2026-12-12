# Decisões do oficial (12/12/2026) e o que mudou

Origem: página temporária de pendências respondida por João (55 de 60 respondidas). Códigos entre colchetes são os da página e do capítulo 12.

## Implementado neste PR
| Código | Decisão | Onde |
|---|---|---|
| RI-UMA | Uma prenotação pode gerar **mais de um registro** (várias escrituras, herdeiros). Averbações continuam livres. | `vinculos._erros_ri` (bloqueio removido) |
| PEN-34 | A pesquisa nos indicadores real/pessoal **só alerta**, não bloqueia (RI, Notas, RC, Protesto, RTD, RCPJ). O oficial ainda pode voltar a "bloqueia" em Obrigações. A consulta ao RCTO/CENSEC em inventário e testamento (PEN-36) **continua bloqueando**. | `obrigacoes.py` |
| PEN-05 | Livro 1 com 300 folhas (já era o padrão). **Horário de expediente cadastrado na serventia**; o termo de encerramento do dia só sai depois do fim do expediente e **só o oficial/substituto assina** (a demonstração não aplica as duas regras). | `serventia.expediente_inicio/fim`, `ri_motor.encerrar_dia` |
| PEN-06b | Certidões do RI: o prazo corre **do pagamento** (LRP art. 19, §10). Antes do pagamento o painel usa a data do pedido e acerta quando o pagamento entra. | `motores._data_pagamento` |
| PEN-10 | Edital eletrônico com 15 dias (já era o padrão) e **site de publicação cadastrado** na serventia, citado no evento do edital. | `serventia.edital_site` |
| PEN-08 | Repasse ao credor em **5 dias úteis** (antes 1). Vale para instalações novas; em bancos antigos ajuste em Parâmetros. | `repasse_dias_uteis` |
| PEN-19 | O **ISS integra o valor do serviço** da NFS-e (emolumento + ISS). A base do ISS e do IBS/CBS segue sendo o emolumento. | `nfse.calcular_valores` |
| PEN-16 | IBS/CBS **desligado por padrão**; os campos de cadastro continuam em Fiscal. | `nfse_destacar_ibscbs` = 0 |
| SEG-02 | **MFA obrigatório para todos os perfis** em instalação real (a demonstração segue sem MFA). | `seguranca.PERFIS_MFA_OBRIGATORIO` |
| SEG-08 | Cadastro de usuários com **permissões individuais** (somar ou retirar sobre o perfil), em Administração › Usuários. | `usuarios.permissoes_mais/menos`, `seguranca.pode` |
| CEN-* | **Credenciais das centrais cadastradas na tela** (Administração › Centrais), cifradas com a chave local; as variáveis de ambiente continuam valendo primeiro. Campo de **observação da serventia** por central (ex.: IP fixo liberado ao ONR). CONECTA+RN passa a usar **usuário e senha**. O SIEX segue em Administração › Serventia. | `credenciais_centrais`, `adaptadores.armazenada` |
| RC-32 | Estrutura da matrícula de 32 dígitos (composição e conferência dos 30 primeiros). **O dígito verificador não foi implementado**: as normas lidas não publicam pesos nem módulo. | `matricula_rc.py` |

## Decisões que confirmam o comportamento atual (sem mudança de código)
PEND-FL-03 (selo reservado na etapa 4 e consumido no registro), PEN-04 (nota devolutiva sem selo), PEN-32 (1º traslado no selo do ato), PEN-31 (código 2601578), PEND-FL-06 (numerar a prenotação na etapa 1 e cobrar tudo na etapa 5), PEN-02 (5 dias úteis sem exigências), PEN-01 (20 dias úteis a partir do dia seguinte, parâmetro "lei"), VIRADA-L1 e VIRADA-PROT (numeração contínua), PEND-FL-04 (prioridade pelo número/data-hora da prenotação), PEN-29 (5 dias úteis nas certidões notariais), PEN-33, MIN-01 (textos atuais até a homologação), CAS-IMP (marcação manual), PEN-09 (MP só se houver impugnação ou dúvida), PEN-11, PEN-07 (intimação pessoal/postal antes do edital), PEN-13 (3 tentativas e depois edital), PEND-FL-01 (40 x 90 provisório), PEN-14 (físico e eletrônico em paralelo: o sistema imprime o trecho e guarda o digitalizado), PEND-FL-02 (sem OCR), PEN-18 (nota por serviço), SEG-06 (teste de invasão depois da homologação e antes da produção), ENT-02 (redesenho depois da homologação), ENT-03 (acervo importado só na homologação).

**SEL-02:** baixa excepcional de selo **não existe no sistema**; ato selado só se corrige por averbação/retificação ou junto à Corregedoria (já era assim).

## Ficou de fora e por quê
| Item | Situação |
|---|---|
| N2 selo/emolumentos da lavratura do protesto, PEN-12 prazos das comunicações pós-ato, PEN-20 livro diário eletrônico, SEG-01 segregação de funções | **Sem decisão** do oficial. Seguem como estão (segregação de funções: "conferência" em instalação real). |
| RC-32 dígito verificador | Falta um **exemplo conferido** (matrícula completa de uma certidão real, ou o resultado do calculador da Arpen-SP) para validar o algoritmo. |
| PEN-30 modelos nacionais da certidão do RCPN | A pesquisa não achou o provimento com o leiaute (vigência jan/2025). Falta o PDF dos modelos ou o número do provimento. |
| SEG-03 (nuvem), SEG-07 (retenção de 5 anos), HTTPS e serviço Windows | Estão no PR 18 (aberto, separado deste). Não duplicados aqui. |
| SEG-04 (BitLocker) e SEG-05 (cópia externa) | Deixados em aberto por João; a cópia será de outra empresa. O sistema já guarda a cópia em outra pasta, com hash (`agendar-backup.cmd`). |
| CEN-CRC | "Verificar o que é necessário e planejar módulo": o adaptador da CRC já existe; faltam o manual vigente e a credencial de homologação da Arpen-Brasil. |
| Credenciais reais (SIEX, CRC, ONR, SIRC, CONECTA, CNIB/DOI/COAF), CENSEC e CENPROT (em andamento) | João já tem várias; basta cadastrá-las na nova tela. As integrações reais seguem a ordem **estadual primeiro, depois as nacionais**. |
| NFS-e: dados fiscais e certificado | Serão cadastrados pela serventia (Fiscal). Sem certificado a emissão segue simulada. |
| ENT-01 | A `main` já reúne os 17 PRs. Este PR é o único novo. |
