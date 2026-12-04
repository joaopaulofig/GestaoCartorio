# 15 · Cadastro da serventia e Justiça Aberta (CNJ)

**04/12/2026 · tela Administração › Cadastro CNJ (Justiça Aberta) · código `cartorio/integracoes/justica_aberta.py`**

## O que é o Justiça Aberta hoje

- Sistema do CNJ que reúne estrutura, responsáveis, arrecadação e produtividade das serventias extrajudiciais. Desde março/2026 roda em nova plataforma, feita com o ONSERP (Acordo de Cooperação Técnica 05/2026).
- **Prov. CNJ 218/2026** (13/03/2026), que alterou o Código Nacional de Normas:
  - informações gerais atualizadas **todo mês, até o dia 15** do mês seguinte;
  - produtividade e arrecadação **todo semestre, até o 10º dia útil de janeiro e de julho**;
  - Unidades Interligadas mantidas sempre atualizadas.
- Consulta pública em https://justicaaberta.cnj.jus.br/ ("Produtividades e localização de Serventias Extrajudiciais"): busca pelo **CNS** ou por UF e município. O resultado mostra CNS, denominação e localização, e a situação jurídica da delegação.
- **Não existe API documentada para sistemas de terceiros.** O portal usa internamente `https://justicaabertaapi.cnj.jus.br/api`. A leitura pública pelo CNS é `GET /serventias/extrajudiciais/procura/{cns}`. Todas as gravações (dados cadastrais, responsável, substitutos, horários, dados complementares, arrecadações praticadas e declaradas, arrecadação do interino, inspeções, alvarás, vistorias) exigem o login do delegatário ou interino no portal.

## O que o sistema faz

| Item | Como funciona |
|---|---|
| Cadastro | Campos no padrão do Justiça Aberta: CNS, denominação, denominação padrão, CNPJ, situação jurídica da serventia, data de instalação, CEP, endereço, bairro, município, UF, comarca, distrito, telefone, e-mail, site, horário de funcionamento, responsável (nome, CPF, titular/interino/interventor, ato, início), tipos de atribuição e Unidade Interligada. Valida CNS, CNPJ, CPF e CEP. |
| Substitutos | Lista com nome, CPF, função (substituto, escrevente, oficial de cumprimento), ato e datas. Desligar guarda o histórico, como no portal. |
| Buscar pelo CNS | Botão que consulta a ficha pública. Só funciona com integrações fora do modo simulado e se a rede permitir. Os dados vêm como **proposta**: o usuário escolhe campo a campo o que aplicar. |
| Importar JSON | Alternativa quando a rede bloqueia: cola-se o JSON da ficha e o sistema compara do mesmo jeito. |
| Conferência | Botão "Marcar como conferido" (só com os obrigatórios completos). Qualquer alteração depois desfaz a marca. |
| Envios periódicos | Mostra a pendência mensal e a semestral com o prazo calculado (dias úteis com os feriados cadastrados), os números do semestre por atribuição (atos selados, gratuitos, emolumentos brutos), CSV para baixar e o registro de quem lançou no portal e quando. |

A aba "Serventia" ficou só com os dados operacionais (ISS, SIEX, controles). Endereço, responsável e substitutos foram para a nova aba.

## O que ainda depende de fora

- A consulta automática não foi testada contra a API real: o ambiente de desenvolvimento não alcança o CNJ. O formato da resposta foi inferido do portal e o mapeamento aceita variações de nome. Fazer o primeiro teste com o CNS real no notebook do cartório (`CARTORIO_INTEGRACOES=homologacao`).
- Envio automático: só se o CNJ/ONSERP abrir API com credencial para sistemas. Até lá, o lançamento é no portal.
- Custeio, despesas, classe/subclasse da arrecadação e a arrecadação do interino são informados direto no portal; o sistema ainda não tem esses números.

## Fontes

- Portal: https://justicaaberta.cnj.jus.br/
- Prov. CNJ 218/2026, resumo da Arpen/SP: https://arpensp.org.br/noticia/provimento-n-2182026-atualiza-regras-do-justica-aberta-e-marca-nova-fase-do-sistema
- Manual do usuário (CNJ, 07/2026): https://www.cnj.jus.br/wp-content/uploads/2026/07/manual-justica-aberta-versao-06-07-2026.pdf
