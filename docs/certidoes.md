# 17. Certidões: obrigações, conferência e emissão

Versão 1 (05/12/2026). Código: `cartorio/certidoes.py`, check-lists em `cartorio/qualificacao.py`, painel em `/certidoes`.

## 1. Fluxo único para todas as especialidades

Pedido → **conferência** (check-list) → cobrança/pagamento → selo → emissão (física ou eletrônica). O tipo de ato `*-CERT` de cada especialidade (RI, Notas, RCPN, Protesto, RTD, RCPJ) entra no guia de exame: sem todos os itens marcados a certidão não vai para a conferência final nem recebe selo. Item não conforme gera exigência (ex.: pedido sem número da matrícula, requerente sem legitimidade para inteiro teor sigiloso).

## 2. Obrigações: prazos legais por espécie

| Especialidade | Espécie | Prazo | Fundamento |
|---|---|---|---|
| RI | Inteiro teor da matrícula/Livro 3, eletrônica, no expediente, com nº informado | 4 horas do pagamento | LRP art. 19, §10, I |
| RI | Situação jurídica atualizada do imóvel | 1 dia | LRP art. 19, §§ 9º e 10, II |
| RI | Transcrições, negativa, vintenária e demais | 5 dias | LRP art. 19, §10, III |
| Notas | Inteiro teor/2º traslado, resumida, procuração, eletrônica | 5 dias úteis | LRP art. 19 por analogia (PEN-29) |
| RCPN | Breve relato, inteiro teor, negativa | 5 dias úteis | LRP art. 19; CNN |
| Protesto | Negativa/positiva (5 anos, sem cancelados) | 5 dias úteis | Lei 9.492/1997, arts. 27 a 31 |
| RTD / RCPJ | Inteiro teor, breve relato, negativa | 5 dias úteis | LRP art. 19 |

Regras transversais: certidão eletrônica com impressão pelo usuário e verificação de autenticidade (LRP art. 19, §§ 5º a 7º); pedido de certidão de outra serventia via SERP/centrais (§ 6º); a certidão de inteiro teor da matrícula basta para provar propriedade e ônus (§ 11); a CGJ pode ampliar prazos em localidades com dificuldade de comunicação (§ 12). O prazo aparece no painel de prazos e no painel de certidões.

## 3. Conferência (check-list antes da emissão)

Itens comuns (todas): C-01 pedido identificado; C-02 emolumentos pagos ou gratuidade fundamentada; C-03 buscas obrigatórias da espécie; C-04 texto conferido com o assento, incluindo averbações posteriores (LRP art. 21); C-05 selo e assinatura (eletrônica: ICP-Brasil e QR Code).

| Especialidade | Itens próprios |
|---|---|
| RI | RC-1 matrícula ativa ou destino indicado; RC-2 títulos prenotados pendentes mencionados; RC-3 CNIB/ordens judiciais; RC-4 conteúdo da situação jurídica (§ 9º); RC-5 cadeia vintenária |
| Notas | NC-1 ato lavrado e não sem efeito; NC-2 revogação/renúncia/substabelecimento da procuração (livro e CENSEC); NC-3 sigilo do testamento |
| RCPN | CR-1 modelo nacional com matrícula e data do assento; CR-2 breve relato sem dados sigilosos; CR-3 inteiro teor sigiloso só com legitimidade ou ordem judicial |
| Protesto | PC-C1 busca 5 anos por CPF/CNPJ sem cancelados; PC-C2 positiva com dados de cada título, conferida com a CENPROT |
| RTD | TC-1 indicador pessoal (Livro D) e averbações |
| RCPJ | JC-1 período igual ao cobrado; diretoria vigente |

## 4. Emissão: modelos por espécie

Cada espécie tem modelo próprio (minuta na revisão e documento definitivo após o selo): RI inteiro teor (com menção ao § 11 e prenotações), situação jurídica (descrição, contribuinte, proprietários, ônus), negativa (indicadores real e pessoal), vintenária, Livro 3, averbação; Notas inteiro teor/2º traslado, resumida, procuração (com declaração de não revogação), eletrônica; RCPN breve relato padronizado, inteiro teor, negativa; Protesto negativa e positiva; RTD e RCPJ inteiro teor, breve relato e negativa. Todos terminam com o fecho "O referido é verdade e dou fé" e a nota de validade da certidão eletrônica.

Centrais de pedido/entrega eletrônica: ONR/SAEC (RI), CENSEC e e-Notariado (Notas), CRC (RCPN), CENPROT (Protesto), ONRTDPJ (RTD/RCPJ). Continuam simuladas até as credenciais (cap. 14).

## 5. Pendências

- PEN-06 (resolvida): prazos do RI seguem o art. 19, §10, da LRP, contados do pagamento. O sistema conta da data do pedido, que coincide quando o pagamento é no balcão.
- PEN-29: prazo próprio das certidões notariais no CN RN (hoje 5 dias úteis por analogia).
- PEN-30: modelos nacionais de certidão do RCPN atualizados pelo CNJ (vigência jan/2025). Confirmar o provimento e o layout exato.
- PEN-31: o código da Tabela TJRN para a certidão de situação jurídica. Hoje usa o 2601578 (inteiro teor/ônus).

## PEN-32 – traslados de escrituras e procurações

1º traslado incluído no ato lavrado (mesmo selo, sem cobrança, indicado pela própria Tabela TJRN, item 2200556 "com traslado"). 2º traslado e certidões abrem um ato NOT-CERT no mesmo protocolo, cobrado pelos itens 2200553, 2200554 ou 2200563 e com selo próprio. Pendente: confirmar com a CGJ/RN se o 1º traslado exige selo próprio. Parâmetro `par_traslado` em Administração › Parâmetros.
