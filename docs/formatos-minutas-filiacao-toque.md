# Formatos padrão, minutas sem redigitação, filiação em pai e mãe e uso por toque

Pedido de João em 2026-12-06. Este documento descreve o que mudou e onde está o código.

## 1. Campos que se ajustam ao formato padrão

Um só critério (`cartorio/validacao.py: normalizar`), aplicado em três lugares:

| Camada | O que faz |
|---|---|
| Navegador (`static/js/app.js`, `data-mascara`) | Ajusta enquanto digita: CPF, CNPJ, CPF/CNPJ, CEP, telefone, hora, data (texto), valor em reais (formata ao sair do campo) e números/matrícula (só dígitos). Campos de formulário avulso ganham a máscara pelo nome (`cep`, `telefone`, `cpf`, `valor`…). |
| Passo a passo do ato (`servicos.salvar_etapa`) | Normaliza cada campo pelo tipo declarado no catálogo e **grava normalizado**: CPF `000.000.000-00`, CNPJ `00.000.000/0000-00`, data em ISO (aceita `05/12/2026` e `05122026`), hora `HH:MM`, CEP `00000-000`, telefone `(84) 99999-0000`, valor `1.234,50`, matrícula só dígitos. |
| Demais formulários (`web.form_de` → `validacao.normalizar_formulario`) | Normaliza pelo nome do campo; texto livre em `documento` nunca é alterado. |

Tipos novos de `Campo`: `hora`, `cep`, `telefone`, `matricula`, `uf` (além dos que já existiam). A validação do servidor é a que vale: hora fora de 00:00–23:59, CEP sem 8 dígitos e telefone sem DDD são recusados. `"1.500"` é lido como mil e quinhentos reais, não R$ 1,50.

## 2. Minutas puxam o que já foi informado

`cartorio/preenchimento.py` preenche os campos **vazios** do passo a passo (e, por consequência, das minutas), nesta ordem:

1. dados de outros atos do mesmo protocolo (partes, matrícula, valores, título, credor/devedor…), por nome de campo;
2. o apresentante do protocolo, nas partes que são a própria pessoa que atende (declarante, requerente, signatário, depositante…);
3. cadastro de pessoas: com o CPF/CNPJ da parte informado, vêm nome, identidade, nacionalidade, estado civil, profissão, endereço, nascimento, pai e mãe;
4. cadastro de matrículas: com o nº da matrícula, vêm a descrição, a zona, a inscrição, CCIR, CAR e o cartório;
5. prenotação do mesmo protocolo (RI);
6. campos das cláusulas que repetiam outro campo ou um dado da serventia, declarados no catálogo com `Campo(de=(origem, modelo))`: hora do nascimento, CPF do falecido, CAR, CCIR e CAR da matrícula, titular da matrícula, endereço e horário da serventia.

Regras: nunca troca o que o escrevente digitou; cada campo é preenchido automaticamente **uma só vez** (`dados["_auto"]`), então apagar não faz voltar; o campo preenchido é marcado na tela (“Preenchido automaticamente… confira”). No navegador, digitar o CPF ou o nº da matrícula já preenche na hora (`/api/pessoas-por-documento`, `/api/matriculas`). A minuta do procedimento (`acervo.texto_do_modelo`) usa as partes qualificadas no próprio ato quando não há participantes lançados, e preenche protocolo, prenotação, objeto e serventia.

## 3. Filiação: sempre pai e mãe, nunca um campo só

- Cadastro de pessoas, cartão de autógrafo, ficha de firma, termo de comparecimento e cartão impresso: `filiacao_pai` e `filiacao_mae`. O pai pode ser “Não consta” (botão no cartão). Pai e mãe iguais são recusados.
- **Migração** (`db._migrar_filiacao`, idempotente): o campo único antigo `pessoas.filiacao` é dividido em pai e mãe (`validacao.dividir_filiacao`). Aceita “Pai: X; Mãe: Y”, “X e Y” (ordem pai e mãe, como na certidão) e “Mãe e Pai”. Com um só nome (ou mais de dois), tudo vai para a mãe e o pai fica em branco para ser completado na próxima edição. Fichas de firma em elaboração (`dep_filiacao`) seguem a mesma regra. A coluna antiga permanece no banco, sem uso.
- **Registro Civil**: nascimento tem mãe, pai e as qualificações de cada um, e quatro campos de avós (avô materno, avó materna, avô paterno, avó paterna; os paternos só quando o pai consta). Óbito traz mãe e pai do falecido; casamento traz mãe e pai de cada nubente; a averbação de reconhecimento acrescenta os avós paternos ou maternos conforme a espécie. Atos de nascimento já lavrados com o campo `avos` único ficam como estavam no banco; os novos usam os quatro campos.
- Teste de regressão (`test_nenhum_campo_unico_de_filiacao`) falha se algum campo do catálogo ou formulário voltar a ter filiação em campo único.

## 4. Uso por toque

Segue a direção dos mockups “telas em uma janela, com abas” (cores e tipografia mantidas):

- **Barra lateral**: de cerca de 30 entradas para até 15. Atender (novo atendimento, protocolos, pessoas), uma entrada por competência da serventia e três áreas (Acompanhar, Financeiro e fiscal, Gestão e conformidade). Só aparece o que a serventia tem (regra por competência, `competencias.py`) e o que o perfil pode abrir.
- **Áreas** (`/area/{chave}`): abas com cartões grandes no lugar de menus em cascata.
- **Painel**: atalhos grandes, indicadores que são links e abas (Competências, Conferir e selar, Em andamento). Cada competência tem botões “Novo ato” e os atalhos dela.
- **Competência** (`/modulo/{x}`): atalhos em cartões e abas (Novo ato, Atos recentes, Matrículas).
- **Novo atendimento**: competência e ato escolhidos por cartões (no lugar de duas listas encadeadas); os atos mostrados são os da competência marcada.
- Alvos de toque de pelo menos 44 px (menu, botões, campos, abas, opções de requisito).
