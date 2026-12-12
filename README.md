# Sistema Cartorário RN (versão web)

Sistema web para serventias extrajudiciais do Rio Grande do Norte, com login e senha, cobrindo
**Notas, Registro de Imóveis, Registro Civil das Pessoas Naturais, Protesto, Títulos e Documentos e
Pessoas Jurídicas**. O foco é a rotina administrativa: cada ato é feito em um passo a passo que só
libera a cobrança, o pagamento e o selo depois que todos os requisitos legais foram cumpridos.

Ele roda em um único computador (servidor do cartório) e é acessado pelo navegador nas demais máquinas.
Não precisa de banco de dados externo: usa SQLite com gravação segura (WAL) e backup com verificação.

## Instalação

Requisitos: **Python 3.11 ou superior** (Windows, Linux ou macOS).

### Windows

1. Instale o Python em <https://www.python.org/downloads/> marcando **“Add python.exe to PATH”**.
2. Baixe esta pasta e dê dois cliques em **`iniciar.cmd`** (na primeira vez ele instala as dependências).
   O navegador abre sozinho em <http://127.0.0.1:8000>. **Deixe a janela preta aberta** enquanto usa o sistema.
3. Para treinar com dados fictícios, use **`iniciar-demonstracao.cmd`** (banco separado, senha `Demo@Cartorio2026`).

### Linux / macOS

```bash
cd .  # a pasta do sistema
./iniciar.sh            # cria .venv, instala dependências e inicia
```

Instalação manual, se preferir:

```bash
python3 -m venv .venv
. .venv/bin/activate      # no Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m cartorio
```

### Primeiro acesso

Na primeira execução o terminal mostra a senha inicial do usuário **`admin`**. No primeiro login o
sistema exige a troca da senha e a configuração da verificação em duas etapas (MFA, com Google
Authenticator, Microsoft Authenticator ou similar). Em seguida, em **Administração**, cadastre os dados
da serventia, as atribuições e os usuários. Depois:

1. **ISS do município** (obrigatório): em **Administração → Serventia**, informe a alíquota do ISS da
   sua cidade (de 2% a 5%, ou 0 se não houver). A tabela do TJRN traz o ISS de 5% embutido no total;
   o sistema **não usa esse valor**: calcula o ISS sobre os emolumentos de cada serviço com a alíquota
   do cadastro. Enquanto ela não for informada, nenhuma cobrança é gerada.
2. **SIEX**: na mesma tela, informe o login e a senha do webservice do SIEX (fornecidos pelo TJRN,
   suporte Agile), escolha o ambiente (simulado, homologação ou produção) e clique em **Testar conexão**.
3. **Selos**: em **Selos (SIEX)**, solicite um lote (gerarLote, múltiplos de 500) ou cadastre os
   selos retirados no portal do SIEX.

Esqueceu a senha ou perdeu o celular do MFA? Com o sistema fechado, rode **`redefinir-senha.cmd`**
(ou `python -m cartorio redefinir-senha admin`, com `--zerar-mfa` se precisar). Uma nova senha
provisória aparece na tela e a troca é exigida no próximo login. A ação fica na auditoria.

### Modo demonstração (treinamento)

```bash
python -m cartorio --demo        # ou: iniciar-demonstracao.cmd  /  ./iniciar.sh --demo
```

Cria dados fictícios, lotes de selos simulados e estes usuários, todos com a senha `Demo@Cartorio2026`:

| Usuário | Perfil |
|---|---|
| `admin` | Administrador |
| `oficial` | Oficial / Tabelião (titular) |
| `escrevente` | Escrevente |
| `atendente` | Atendente |
| `caixa` | Caixa |
| `auditor` | Auditor (somente leitura) |
| `dpo` | Encarregado de dados (LGPD) |

Use um banco separado para treinar, por exemplo `CARTORIO_BANCO=dados/treino.db python -m cartorio --demo`.

## Uso em rede e em produção

- Para acesso pelas outras máquinas: `python -m cartorio --host 0.0.0.0 --porta 8000`.
- **Use HTTPS.** Publique atrás de um proxy reverso (Caddy, Nginx ou IIS) com certificado e defina
  `CARTORIO_COOKIE_SEGURO=1`. Exemplo mínimo com Caddy: `cartorio.seudominio.com.br { reverse_proxy 127.0.0.1:8000 }`.
- Não exponha o sistema na internet sem HTTPS, firewall e MFA para todos os perfis com acesso a dados.
- Rode como serviço (NSSM no Windows, systemd no Linux) para iniciar com o computador.

### Variáveis de ambiente

| Variável | Padrão | Para que serve |
|---|---|---|
| `CARTORIO_BANCO` | `web/dados/cartorio.db` | Arquivo do banco de dados |
| `CARTORIO_BACKUP` | `web/dados/backups` | Pasta dos backups (aponte para outro disco) |
| `CARTORIO_COOKIE_SEGURO` | `0` | `1` quando estiver atrás de HTTPS |
| `CARTORIO_SESSAO_MINUTOS` | `30` | Tempo de inatividade até encerrar a sessão |
| `CARTORIO_INTEGRACOES` | `simulado` | `producao` só depois de configurar as credenciais das centrais |
| `CARTORIO_CHAVE` | gerada em `dados/.chave` | Chave dos códigos de verificação locais dos selos |

### Backup

- Pela tela **Administração → Backup** (gera cópia consistente com SHA-256 e testa a restauração).
- Pela linha de comando, para agendar (Agendador de Tarefas do Windows ou cron):
  `python -m cartorio backup`. Guarde uma cópia fora do servidor (Prov. CNJ 213/2026).
- `python -m cartorio verificar` confere se a trilha de auditoria foi adulterada.

## Como o sistema funciona

1. **Atendimento:** abre o protocolo (com prazo calculado em dias úteis, considerando feriados do RN) e
   cadastra as partes.
2. **Passo a passo do ato:** cada tipo de ato (33 no catálogo) tem etapas, campos obrigatórios e
   requisitos com o fundamento legal ao lado. Requisito não cumprido bloqueia o avanço; dispensa exige
   justificativa e fica registrada.
3. **Conferência:** o oficial ou um segundo escrevente confere (dupla conferência configurável) ou devolve
   com motivo.
4. **Cobrança:** cada ato é lançado pelos **códigos de serviço da Tabela de Custas do TJRN 2026**
   (Lei 11.038/2021, Anexo II, já instalada, 2.432 itens), escolhendo a faixa pelo valor, área, folhas
   ou período. A memória de cálculo discrimina emolumentos, FDJ, FRMP, FCRCPN, FUNAF e ISS por serviço
   (CN TJRN, art. 108). Na conferência é possível aplicar isenção (motivos do SIEX), redutores legais
   (PMCMV, REURB etc.), cortesia e despesas adicionais. No protesto, os emolumentos podem ser
   postergados (CN TJRN, art. 615-B) e são cobrados no pagamento, na desistência ou no cancelamento.
5. **Caixa:** o pagamento é feito em sessão de caixa aberta e fica alocado ao protocolo e ao ato.
6. **Selagem:** só com tudo pago e conferido. Cada serviço da tabela recebe o seu selo (Selo Normal ou
   Selo Isento, CN TJRN, arts. 121-G e 121-K), com selo de referência quando há atos ligados
   (prenotação → registro, apontamento → protesto/cancelamento). O sistema numera livro e folha, lança
   na matrícula e transmite o consumo ao SIEX (transmitirLote, CN TJRN, art. 118), automaticamente ou
   pelo botão **Transmitir agora**. O documento traz o bloco do selo com QR Code (art. 121-G).
7. **Rastreio:** em **Selos** qualquer selo leva ao ato, ao protocolo, ao pagamento, ao usuário e ao
   histórico no SIEX (transmissão, consulta, cancelamento com motivo). A página pública `/validar`
   confere um selo sem mostrar dados pessoais e aponta para a consulta oficial do TJRN.

### Firmas e autenticações (balcão)

O menu **Firmas e autenticações** concentra o atendimento de balcão:

1. **Cliente:** busca por nome ou CPF/CNPJ. Quem já tem cadastro tem os dados puxados; cliente novo precisa
   dos dados mínimos da nota fiscal (nome, CPF/CNPJ e endereço completo).
2. **Serviços e prévia:** escolha dos serviços e quantidades, com a prévia pela tabela do TJRN e o ISS do
   município. O cliente confirma antes de seguir.
3. **Realização:** no reconhecimento de firma abre-se a consulta do cartão de autógrafo; sem cartão, o sistema
   propõe a abertura com os requisitos do art. 566 do CN TJRN (cobrada como registro de firma, 2200568).
   - Semelhança: nome e CPF do solicitante vinculados.
   - Autenticidade e ATPV-e: termo de comparecimento de cada parte (livro de firma autêntica), assinatura
     confirmada e digitalização obrigatória do documento reconhecido. O ATPV-e usa os selos 2200577 e 2200576
     (CN TJRN, art. 571, §3º).
   - Até 2 firmas por selo: o sistema pergunta se há outra parte e, na autenticidade, exige o termo dela.
   - Autenticações: informa-se a quantidade e o sistema emite todas, sem o nome do requerente.
4. **Selo na hora:** cada reconhecimento, autenticação ou abertura de cartão recebe o selo assim que é
   concluído, com a etiqueta pronta para imprimir (uma por selo). Retirar um serviço já selado exige motivo
   e cancela o selo no SIEX.
5. **Encerramento:** o atendimento fica aberto até o usuário encerrar. Ao encerrar, a cobrança vai ao caixa
   (ou é recebida no próprio balcão por quem tem caixa aberto); o que ficar sem pagar aparece como pendente
   no caixa e na conciliação.

### Nova tabela de custas

Quando o TJRN publicar a tabela do ano seguinte, instale-a pela linha de comando (a anterior é
encerrada na véspera da vigência):

```bash
python -m cartorio importar-tabela Tabela-de-Custas-2027.pdf --versao TJRN-2027 --vigencia 2027-01-01
```

O PDF é lido com o `pdftotext` (poppler). Sem ele, gere o texto com `pdftotext -layout` e passe o `.txt`.

## LGPD e segurança

- Senhas com scrypt, bloqueio após 5 tentativas, MFA (TOTP) obrigatório para administrador e oficial,
  sessões no servidor com expiração, proteção CSRF e cabeçalhos de segurança.
- Perfis de acesso com permissões mínimas e restrição por atribuição.
- CPF, telefone e e-mail aparecem mascarados; ver o dado completo exige informar a finalidade, e isso
  fica registrado.
- Trilha de auditoria encadeada por hash, que o próprio banco impede de alterar ou apagar.
- Painel do encarregado: registro de operações (ROPA), consentimentos, pedidos dos titulares com prazo
  de 15 dias, exportação dos dados do titular, eliminação de contatos opcionais e registro de incidentes
  com comunicação à ANPD e à Corregedoria. Dados de registro não são apagados, por obrigação legal de
  conservação (Lei 8.935/94 e Prov. CNJ 149/2023).

## Integrações com as centrais

As integrações ficam numa fila com chave de idempotência, reenvio e registro manual de envio. **Todas
estão em modo simulado, exceto o SIEX**, porque cada central exige credenciais, certificado ICP-Brasil e convênio da
própria serventia, que não podem vir no sistema:

| Central | O que o sistema já prepara | O que falta para produção |
|---|---|---|
| SIEX (TJRN) | **Implementado conforme o manual 2.7**: gerarLote, transmitirLote (tags e status de cada atribuição), consultarSelos e cancelarLote | Login e senha do webservice (TJRN/Agile). Teste primeiro em homologação |
| ONR / SAEC / SREI | Títulos e certidões eletrônicas do RI, extratos (Prov. 228/2026) | Credenciamento no ONR |
| CNIB | Consulta obrigatória antes de alienação/oneração | Certificado e acesso à CNIB |
| CENSEC / e-Notariado | Comunicação de escrituras, procurações, testamentos, inventários | Acesso do tabelionato |
| DOI (Receita Federal) | Dados da operação imobiliária | Certificado digital da serventia |
| CRC / SIRC | Comunicações de nascimentos, casamentos e óbitos | Acesso à CRC e ao SIRC |
| CENPROT | Protestos, cancelamentos e ordens judiciais (Prov. 225/2026) | Convênio IEPTB |
| ONRTDPJ | Registros e pedidos eletrônicos de RTD/RCPJ | Credenciamento |
| COAF (SISCOAF) | Comunicações de PLD/FTP | Cadastro no SISCOAF |

Enquanto isso, a tela **Integrações** mostra o que precisa ser enviado e permite registrar o envio feito
diretamente no portal de cada central, com o número do recibo.

## Avisos importantes

- A tabela de custas instalada é a oficial do TJRN 2026 (vigente desde 19/03/2026). Confira os valores
  em **Administração → Emolumentos** antes de começar.
- Antes da produção, faça uma rodada no **ambiente de homologação do SIEX** e confirme com o TJRN
  dois pontos de interpretação: os valores transmitidos no apontamento com emolumentos postergados
  (status 20) e as tags exigidas para os atos que você mais pratica.
- Os textos legais e fundamentos do catálogo seguem o Código de Normas Extrajudicial da CGJ/RN e os
  provimentos do CNJ até a data do desenvolvimento (incluindo 149/2023, 195/2025, 213/2026, 225/2026,
  227/2026 e 228/2026). Revise-os com o oficial responsável e atualize o catálogo quando sair norma nova.
- Os selos do modo simulado e da demonstração (CNS 999999) não têm validade e aparecem como
  TREINAMENTO na validação.

## Testes

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

## Ajustes: troco no caixa e cartão de autógrafo impresso

- **Troco:** ao receber em dinheiro (no caixa ou no balcão), informe o dinheiro entregue pelo cliente. O sistema mostra o troco na hora, avisa na confirmação e grava recebido/troco no pagamento; só o valor líquido entra como receita e no dinheiro esperado da gaveta.
- **Cartão de autógrafo:** após o cadastro, o botão **Gerar cartão para imprimir** abre o modelo já preenchido (qualificação, documento, duas assinaturas, digital facultativa e preposto). A **digitalização do cartão assinado é obrigatória**: só ao anexá-la o cartão fica ativo e o selo do registro de firma é emitido. Cartão sem digitalizado não vincula firma e impede o encerramento do atendimento.


## Versão 4: fiscal

- **Administração → Fiscal e NFS-e**: emitente (CNPJ da serventia ou CPF do titular), código IBGE, série, IBS/CBS e o **CNPJ técnico** (CNPJ do desenvolvedor do sistema emissor).
- **Notas fiscais (NFS-e)**: emissão por ato pago, em modo simulado ou homologação (nada é transmitido sem certificado e adesão do município). XML e visualização com marca de "sem valor fiscal".
- **Livro caixa**: Livro Diário Auxiliar da Receita e da Despesa (Prov. CNJ 45/2015), com despesas, balanço anual, CSV e termos.
- **Administração → Calendário**: feriados municipais que alteram os prazos do RI.
Detalhes e pendências em `docs/fiscal-nfse-livro-caixa.md`.

## Onda 1: procedimento

- **Minhas tarefas** e **Prazos** no menu; cada ato tem a tela do **procedimento** (link "procedimento" no protocolo) com eixos de situação, exigências, rodadas, nota devolutiva e entrega.
- A migração dos atos existentes é automática na inicialização e não altera atos selados.
