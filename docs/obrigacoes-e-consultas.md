# Obrigações do serviço e consultas por especialidade

**Aviso:** os textos, os momentos e os modos padrão abaixo são propostas de organização do serviço. O fundamento normativo precisa ser revisado e aprovado pelo oficial (PEN-33 a PEN-36).

## 1. Obrigações do serviço (`cartorio/obrigacoes.py`)

Complementam o check-list de qualificação: o check-list examina o título; as obrigações garantem que o acervo fique organizado. Cada obrigação tem espécie, momento e modo.

- **Espécies:** documento digitalizado (anexo com SHA-256, guardado com o protocolo); pesquisa no indicador real (por matrícula citada); pesquisa no indicador pessoal (por CPF/CNPJ ou nome de cada parte); declaração de consulta externa (RCTO/CENSEC) com resultado e referência.
- **Momentos:** *antes da conferência* (bloqueia "Enviar para conferência") e *antes de registrar/selar* (bloqueia a selagem; vale também o que é exigido na conferência).
- **Modos (Administração → Obrigações):** bloqueia, só alerta ou desligada. Há também a validade de uma pesquisa (padrão 5 dias; 0 = sem validade); pesquisa vencida deve ser refeita.
- **As pesquisas são executadas pelo sistema** e o resultado (consta/nada consta, resumo, usuário, data e hora) é gravado em `obrigacoes_registro`, que não admite alteração nem exclusão. A cada alteração das partes ou matrículas do ato, o alvo novo fica pendente.
- A tela do procedimento tem o painel "Obrigações do serviço" com situação, resultado e botões para pesquisar, anexar ou declarar.

| Competência | Obrigação | Momento | Padrão |
|---|---|---|---|
| RI (registro, averbação) | OB-RI-01 matrícula digitalizada guardada com o protocolo | registrar | bloqueia |
| RI (abertura de matrícula) | OB-RI-01b matrícula/transcrição de origem digitalizada | registrar | bloqueia |
| RI | OB-RI-02 indicador real de cada matrícula citada | conferência | bloqueia |
| RI | OB-RI-03 indicador pessoal de cada parte | conferência | bloqueia |
| RI | OB-RI-04 título digitalizado | registrar | alerta |
| Notas | OB-NT-01 índice pessoal de Notas das partes | conferência | alerta |
| Notas (inventário, testamento) | OB-NT-02 consulta RCTO/CENSEC declarada | registrar | bloqueia |
| Registro Civil | OB-RC-01a/b/c DNV, DO ou documentos dos nubentes digitalizados | registrar | bloqueia |
| Registro Civil | OB-RC-02 índice do RC (evitar assento em duplicidade) | conferência | bloqueia |
| Protesto | OB-PT-01 título digitalizado; OB-PT-02 índice de protestos do devedor | conferência | bloqueia |
| RTD | OB-TD-01a documento digitalizado; OB-TD-02 índice pessoal | registrar / conferência | bloqueia / alerta |
| RCPJ | OB-TD-01b ato constitutivo digitalizado; OB-PJ-02 denominação já registrada | registrar / conferência | bloqueia |

Notas: a escritura e a procuração já exigem, desde o PR 6, os documentos das partes e a certidão da matrícula digitalizados (verificação da minuta); isso não foi duplicado aqui.

## 2. Consultas por especialidade (`cartorio/consultas.py`, tela `/consultas/{especialidade}`)

- **RI:** matrícula, proprietário, CPF/CNPJ, endereço/descrição/inscrição, protocolo; mostra o indicador real (matrículas), o indicador pessoal e os atos.
- **Notas:** livro, folha, nº do ato, parte, CPF/CNPJ, período.
- **Registro Civil:** nome, data, livro, nº do termo, CPF.
- **Protesto:** devedor, CPF/CNPJ, nº do título, apresentante/credor, protocolo.
- **RTD:** parte, CPF/CNPJ, título/natureza, protocolo. **RCPJ:** entidade, CNPJ ou CPF de diretor, parte, título, protocolo.
- Todas aceitam filtrar pelo tipo de ato. A trilha de auditoria guarda só os campos usados e as contagens (LGPD), nunca o conteúdo pesquisado. O índice pessoal só contém atos já selados.

## 3. Pendências normativas

- **PEN-33:** fundamento da guarda da digitalização da matrícula/título/documento-base com o protocolo (hoje regra de organização; conferir Prov. CNJ sobre digitalização e o CN RN).
- **PEN-34:** exigir o registro da pesquisa nos indicadores real e pessoal antes do ato (LRP arts. 173, 179 e 180 tratam dos livros 4 e 5; a obrigação de registrar a pesquisa é proposta interna).
- **PEN-35:** índices a pesquisar em cada competência e a validade de uma pesquisa (5 dias é sugestão).
- **PEN-36:** consulta ao RCTO/CENSEC como obrigação bloqueante em inventário e testamento (CNN).
