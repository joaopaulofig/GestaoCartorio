# Correções do relatório de chefia (06/12/2026)

Base: PR 13 (`claude/minutas-notas`). Todos os testes (177) passam. Os textos jurídicos continuam sujeitos à revisão do oficial.

## Corrigido, por item do relatório

| Item | O que foi feito |
|---|---|
| **N1** protesto lavrado com dados diferentes e antes do prazo | A lavratura herda do apontamento (devedor, CPF/CNPJ, valor, título, data da protocolização) e ignora o que for digitado. O prazo de 3 dias úteis é conferido no passo, na conferência e na selagem (`cartorio/vinculos.py`). Intimação não pode ser anterior à protocolização nem futura. |
| **N3** apontamento continua no painel após o protesto | Lavratura, pagamento ou desistência selados baixam o prazo; o painel também filtra por título já baixado. |
| **N4** registro selado com prenotação 777 e transmitente que não é o titular | A prenotação precisa existir, estar selada e vigente (LRP art. 205); um registro de compra e venda por prenotação. A matrícula precisa existir. Transmitente diferente do titular inscrito é recusado (arts. 195 e 237). Valem no passo, na conferência e na selagem. |
| **N5** matrícula "Teste" | A abertura exige descrição com medidas/área (mín. 30 caracteres e algum número) e proprietário com CPF/CNPJ válido. |
| **N6/N7** referências validadas só na selagem; dados redigitados | Protocolo do título, prenotação e matrícula são validados na etapa. Pagamento, retirada e cancelamento herdam os dados do apontamento; cancelamento só de protesto lavrado. |
| **N8** minuta com cláusulas incompatíveis | "Fins falimentares" só para títulos que admitem; "CDA" só para CDA. A concatenação sem espaço foi eliminada ("Resposta do devedor" virou cláusula própria). |
| **N9** cabeçalho "Livro 1, folha 3, nº 3" para matrícula | Cada ato se identifica pela forma do seu livro: "Matrícula nº", "R-n/AV-n da matrícula nº", "Prenotação nº". |
| **N10** caixa com valores negativos | Abertura e fechamento recusam valor negativo. |
| **Seção 4**, data da protocolização | Gerada pelo sistema (data do registro) e não editável; tela mostra "Gerado pelo sistema". |
| **C-1** cancelamento de ato selado | Bloqueado. Corrige-se por averbação, retificação ou ato próprio. O balcão (retirada antes do encerramento) segue com seu fluxo. |
| **C-4** casamento | Nubentes com CPF/nome distintos; edital ≤ habilitação ≤ celebração, sem datas futuras. |
| Óbito | Prazo de 15 dias passa a 3 meses quando o local do óbito está a mais de 30 km (arts. 78 e 50). |
| RI, art. 188 §1º | Prazo de 5 dias úteis (título sem exigências) mostrado no recibo e como prazo do procedimento. **Conferir a redação com o oficial.** |
| Rel. 1 #5 segregação | Instalação real nasce com "quem redigiu não confere"; a demonstração segue desligada. |
| Rel. 1 #7 upload | Confere a assinatura do arquivo (PDF, JPG, PNG, TIFF), não só o nome. |
| Rel. 1 #8 nascimento futuro | Cadastro de pessoas recusa data futura ou anterior a 1880. |
| Rel. 1 #11 mensagem do balcão | "Selo cancelado" só aparece quando havia selo. |
| **D1** rótulos | Associação rótulo/campo em todas as telas (`app.js`). |
| **D2** mensagens forjadas | Avisos da URL só valem com assinatura gerada pelo servidor. |
| **D7** busca | CPF/CNPJ com ou sem máscara, inteiro ou parcial. |
| **D8** largura | Conteúdo centralizado em telas largas. |

## Numeração automática (pedido do João)

`cartorio/numeracao.py`. Nenhum número é digitado.

- **Atômica:** o número só sai dentro de transação `BEGIN IMMEDIATE`; duas conexões nunca recebem o mesmo número.
- **A partir dos atos realizados:** o próximo é o maior entre o contador e o maior número já usado nos atos (protocolos, prenotação/livros, matrículas, cartões, termos, NFS-e), mais um. Restauração de backup, acervo importado ou contador zerado não geram repetição.
- **Razão `numeros_emitidos` com `UNIQUE(chave, numero)`:** o banco recusa a repetição. Também há unicidade em R/AV por matrícula e em traslados.
- **Sem lacuna e sem reutilização:** o número nasce na transação do ato; se o ato falha, volta; ato cancelado mantém o seu.
- **Virada de ano:** protocolo geral recomeça em `aaaa/000001` a cada ano.
- **Conferência:** Administração › Numeração mostra séries, repetições, lacunas e contadores atrás dos atos.
- **Testes:** `tests/test_numeracao.py` (8 threads × 15 protocolos; 6 × 20 números de livro; rollback; contador zerado; virada de ano; 3 atos selados seguidos).

## Não corrigido ou dependente do oficial

| Item | Motivo |
|---|---|
| **N2** selo e emolumentos na lavratura do protesto ("0 serviço") | Depende da tabela de custas do TJRN e da regra de postergação (Prov. CNJ 86/2019). Não adivinhei valor nem selo. |
| CNIB: resultado, código e protocolo da consulta vindos da central | Exige integração real (hoje simulada). O texto digitado segue possível. |
| P3: integrações reais (SIEX, CRC, SIRC, CENSEC, ONR, CNIB, CENPROT, ON-RTDPJ) e NFS-e | Dependem de credenciais, certificado, CNPJ e código IBGE da serventia. |
| MFA | Obrigatório em instalação real; fica desligado na demonstração por decisão de uso. |
| Casamento: checagem automática de impedimentos (CC art. 1.521) | Hoje é requisito marcado pelo escrevente; exige base de parentesco/estado civil. |
| Matrícula de 32 dígitos da certidão (2ª via) gerada pelo sistema | Depende da regra exata do dígito verificador (Prov. CNJ). |
| Livro/folha/termo de averbações de RC, notas, RTD e PJ por seleção no acervo | Melhoria de interface, ainda digitada. |
| Virada de ano do Livro 1 (prenotação) e do protocolo do protesto | Mantidos em sequência contínua; confirmar com o oficial se recomeçam anualmente. |
| Prenotação já usada | Apenas um registro de compra e venda por prenotação; averbações múltiplas permitidas. Confirmar. |
| Baixa excepcional de selo de ato selado (falha técnica, CN art. 121-E) | Fica para decisão do oficial. |
| D3–D6, D9–D13 (abas, numeração de etapas, centrais, títulos) | Dependem da aprovação do redesenho de interface já proposto. |
| Relatório 1 #3 (títulos do lote sem prazo antes da selagem) e #12 ("nada consta") | Não reverificados no relatório; #12 melhora porque matrícula inexistente agora é barrada na etapa. |
