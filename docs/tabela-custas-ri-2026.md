# Tabela de Custas do TJRN 2026 – Registro de Imóveis (Tabela VI)

Fonte: PDF "Tabela de Custas 2026, versão 1.0 FRMP" (Anexo II da Lei Estadual 11.038/2021, índice 1,0521, publicada em 19/03/2026), sem ISS.
O ISS é calculado pelo sistema **só sobre os emolumentos**, com a alíquota do cadastro da serventia (`serventia.iss_percentual`). Os fundos (FDJ, FRMP, FCRCPN, FUNAF) não levam ISS.

## Conferência da tabela instalada contra o PDF

- Os valores de todos os códigos já instalados coincidem com os do PDF (comparação por código e faixa).
- Faltavam dois códigos, já incluídos em `cartorio/dados/tabela_tjrn_2026.json`:
  - **2600811** (por lote ou gleba, até 100 unidades, condomínio horizontal): no PDF o código aparece com um dígito a mais (`26008111`), erro de publicação.
  - **260158404** (certidão de inteiro teor eletrônica de matrícula, Prov. CNJ 127): código de 9 dígitos, R$ 111,55 só de emolumentos.
- A instalação existente recebe os códigos novos na próxima partida (`emolumentos.semear_oficial` compara a quantidade de itens).
- **Erros de publicação no PDF** (o sistema soma as parcelas e não usa o total impresso): código 2600385 ("acima de R$ 5.000.000,00"), total impresso R$ 10.244,86 contra R$ 10.244,85 pela soma; código 2600486, faixas de R$ 1.250.000,01 em diante, total impresso R$ 3.671,19 contra R$ 3.553,01 pela soma das parcelas. Vale confirmar com o TJRN qual está certo, inclusive se as parcelas repetidas nessas faixas estão corretas.

## Serviços do RI e como cada caso é cobrado

| Tabela | Caso | Tipo de ato no sistema | Código(s) | Base |
|---|---|---|---|---|
| VI-A | Abertura de matrícula | RI-MAT | 2600101 | fixo |
| VI-A | Encerramento de matrícula | RI-ENC | 2600102 | por matrícula encerrada |
| VI-A | Fusão ou reunião | RI-ENC (fusão = Sim) | 2600102 por matrícula + 2600101 + 2600960 | nota 1 |
| VI-A | Prenotação/exame/qualificação/cálculo | RI-PREN (etapa 1 de cada serviço) | 2600103 | uma só por título (vários serviços do protocolo dividem a prenotação) |
| VI-B | Compra e venda e demais títulos constitutivos ou translativos (hipoteca, alienação fiduciária, inventário e partilha extrajudiciais, usucapião, locação, comodato) | RI-REG-CV (compra e venda) e RI-REG-OUT | 2600104–2600244 | maior entre preço e avaliação fiscal |
| VI-B | Cessão de direitos, promessa | RI-REG-OUT | 2600245–2600385 | valor |
| VI-B | Divórcio ou separação (escritura) | RI-REG-OUT | 2600386–2600526 | valor da avaliação ou dos bens declarados |
| VI-B | Sem valor (bem de família, servidão, usufruto, enfiteuse, dote, meação) | RI-REG-OUT | 2600527 | fixo |
| VI-B | Extinção amigável | RI-REG-OUT | 2600528 | fixo |
| VI-B | Títulos judiciais (formal de partilha, carta de adjudicação ou arrematação, penhora…) | RI-REG-OUT | 2600529–2600669 | valor da avaliação |
| VI-B | Incorporação ou condomínio, residencial e comercial | RI-REG-OUT | 2600670–2600810 (variante residencial ou comercial) | área de construção global (m²) |
| VI-B | Condomínio horizontal de lotes | RI-REG-OUT | 2600811 (até 100) + 2600812 (excedentes), limite 2600813 | quantidade de lotes |
| VI-B | Loteamento | RI-REG-OUT | 2600814 (até 100) + 2600815 (excedentes), limite 2600816 | quantidade de lotes |
| VI-C | Debênture, cédula, penhor e outros títulos | RI-L3 | 2600817–2600957 | valor declarado |
| VI-C | Cédula ou nota de crédito rural | RI-L3 | 2600817 (faixa mínima) | limite do Decreto-Lei 167/1967 |
| VI-C | Convenção de condomínio, pacto antenupcial | RI-L3 | 2600958 | fixo |
| VI-C | Certidão do Livro 3 | RI-CERT | 2600959 | fixo |
| VI-D | Averbação sem valor (cancelamentos sem direito real, CPF, CNPJ, estado civil, rua, habite-se de unidade, etc.) | RI-AV | 2600960 | fixo |
| VI-D | Modificação de incorporação, condomínio ou loteamento | RI-AV | 2600961 | fixo |
| VI-D | Construção residencial ou comercial | RI-AV | 2600962–2601102 (comercial = variante v2 no JSON) | área construída |
| VI-D | Desmembramento urbano | RI-AV | 2601103–2601243 | área de cada lote desmembrado, sem a remanescente |
| VI-D | Desmembramento rural | RI-AV | 2601244–2601268 + 2601269 (processo, se houver) | hectares de cada gleba |
| VI-D | Retificação de área com acréscimo, urbano e rural | RI-AV | 2601270–2601410 e 2601411–2601435 | área acrescida |
| VI-D | Retificação com decréscimo | RI-AV | 2601436 | fixo |
| VI-D | Averbação com valor (consolidação, extinção de dívida, cancelamento de ônus real, aditivo, portabilidade, fusão ou cisão) | RI-AV | 2601437–2601577 | valor declarado; aditivo sem acréscimo vai na faixa mínima |
| VI-E | Certidões: registro e ônus reais, negativa, averbação de construção, cancelamento de ônus, vintenária (+ itens excedentes), inteiro teor de escritura, inteiro teor eletrônico | RI-CERT | 2601578–2601584, 260158404 | fixo (vintenária: 5 itens + excedentes) |
| VI-F | Usucapião: autuação, notificações, edital, diligências | RI-PROC | 2601585–2601588 | por quantidade |
| VI-F | Intimação do devedor fiduciante: autuação, intimação, edital, diligência por endereço | RI-PROC | 2601589–2601592 (+ 2601595 se recebido pela central) | por quantidade |
| VI-F | Central eletrônica: visualização, buscas, recepções, comunicação ao DETRAN | RI-CENTRAL | 2601593–2601600 | por quantidade |

## O que os testes garantem

`tests/test_tabela_ri.py` percorre todas as faixas de cada serviço acima, monta os dados pela tela do ato e confere que o total calculado (sem ISS) é igual ao total publicado no PDF, linha a linha. Também confere o limite de "valor máximo" dos lotes, a prenotação única, o ISS só sobre emolumentos e as certidões. `tests/test_ri_novos_servicos.py` leva o loteamento, o título sem valor, a cessão e o desmembramento urbano pelo fluxo de 7 etapas até a cobrança.

## Pontos a decidir com o oficial

1. **Registro do usucapião e da consolidação fiduciária** (notas 1 e 2 da Tabela VI-F): o procedimento é cobrado no RI-PROC e o registro da aquisição no RI-REG-OUT (usucapião: valor atribuído pela parte ou venal; consolidação: título com valor declarado). O sistema não liga os dois atos sozinho.
2. **Hipoteca com mais de um imóvel** (notas 1 a 3 da Tabela VI-B): a base é o valor do imóvel registrado, se não superior ao do título. O campo "valor base" é digitado pelo escrevente; não há cálculo automático por imóvel.
3. **Monitor registral** (nota 13): 1/3 dos emolumentos da certidão digital 2601578. Não implementado como serviço; hoje não há tipo para ele.
4. **Recepção eletrônica cumulativa** (notas 8 e 12): os itens 2601595 a 2601599 são lançados como serviço próprio (RI-CENTRAL) ou, no caso da intimação fiduciária, pelo campo "recebido pela central". Não são acrescentados automaticamente aos serviços principais.
5. Os textos de registro dos tipos novos (minuta) são de praxe e precisam de revisão do oficial.
6. Notas, Protesto, RCPN, RTD e RCPJ: os itens sem tela própria são lançados pelo tipo "Outros serviços da tabela de custas" de cada especialidade (cobrança conferida item a item contra o PDF). Falta decidir quais deles merecem tela própria com checklist e minuta (por exemplo escritura de pacto antenupcial, ata notarial, apostilamento, conciliação e mediação, registro de nascimento tardio).
7. O item 2200556 (procuração simples, até 2 outorgantes) está classificado como faixa em R$ na leitura da tabela; o sistema trata como quantidade de outorgantes.
