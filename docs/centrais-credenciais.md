# 14. Centrais: especificações técnicas e credenciais

Pesquisa feita em 04/12/2026. Para cada central há uma ficha com o protocolo, a autenticação, os ambientes, onde está o manual e o passo a passo para obter a credencial. Quando a especificação não é pública, a ficha diz o que pedir e a quem.

## 1. Resumo

| Central | Protocolo | Autenticação | Especificação | Pronto no código |
|---|---|---|---|---|
| SIEX (TJRN) | SOAP/XML | Login e senha do webservice | Pública (manual 2.7) | Cliente completo; falta credencial |
| ON-RTDPJ (índices) | REST/JSON | Bearer token do Autenticador ONRTDPJ | Pública (nov/2026) | Rotas do manual; falta token |
| CRC Nacional | SOAP/XML, mensagem assinada em Base64 | Usuário CRC + certificado ICP-Brasil | Pública (2017, pedir versão atual) | Rotas e envelope; falta credencial |
| ONR / SAEC | SOAP/XML (WS Ofício) | Chave + token de login, SHA-1, IP liberado | Parcial (e-book da Certidão Automática) | Login, token e hash; falta chave e URL |
| CENPROT | REST/JSON em lotes | "Autenticação forte" (definida pela central) | Parcial (Prov. CNJ 225/2026, Anexo VIII) | Normalização do leiaute; rotas provisórias |
| CENSEC | Webservice | Credencial de integrador + ICP-Brasil | Restrita (CNB-CF) | Interface pronta; falta manual |
| e-Notariado | API | Credencial de integrador | Restrita (CNB-CF) | Interface pronta; falta manual |
| CONECTA+RN | Não publicado | Não publicada | Restrita (CGJ/TJRN) | Interface pronta; falta manual |
| SIRC | Portal e webservice | Certificado ICP-Brasil | Restrita (Dataprev) | Envio manual ou via CRC |
| Receita (CPF) | Via CRC | Mesma da CRC | Convênio RFB × Arpen | Depende da CRC |
| CNIB 2.0 | Portal web | Certificado A3 ou em nuvem | Só portal | Checklist e recibo |
| DOI | Arquivo JSON no DOI-Web | gov.br + certificado/procuração e-CAC | Leiaute público | Gera o arquivo do mês com pendências por ato |
| COAF (Siscoaf) | Portal web | gov.br com certificado | Só portal | Checklist e recibo |

## 2. Como o sistema trata as credenciais

- Cada central tem ambiente próprio em Administração → Centrais: **simulado**, **homologação** ou **produção**. Produção só depois do teste em homologação registrado.
- As credenciais ficam em variáveis de ambiente do servidor, nunca no banco: `CARTORIO_<PREFIXO>_<CAMPO>` para produção e `CARTORIO_<PREFIXO>_HML_<CAMPO>` para homologação. `CARTORIO_<PREFIXO>_URL` troca o endereço quando a central muda o host.
- Certificado A1 é informado como caminho do `.pfx` e senha (`..._CERTIFICADO`, `..._CERTIFICADO_SENHA`). Certificado A3 não é usado pelo servidor; nessas centrais o envio é no portal.
- A tela de centrais mostra, por central, o protocolo, o tipo de especificação, as variáveis que faltam e o passo a passo para obter a credencial.
- Centrais só de portal geram a pendência com conteúdo e prazo; quem enviou registra o número do recibo.

## 3. Fichas

### SIEX – Selo Digital do TJRN
- **Protocolo:** SOAP, serviço LoteDeSelos (gerarLote, transmitirLote, consultarSelos, cancelarLote).
- **Ambientes:** homologação `siex.homologacao.tjrn.jus.br/webservice/LoteDeSelos`; produção `selodigital.tjrn.jus.br/webservice/LoteDeSelos`.
- **Autenticação:** login e senha do SIEX na header SOAP, senha em Base64.
- **Manual:** Manual de Integração SIEX v2.7 (enviado pelo TJRN).
- **Como obter:** chamado no Agile da CGJ/TJRN pedindo login e senha de webservice, primeiro de homologação.
- **Variáveis:** `CARTORIO_SIEX_LOGIN`, `CARTORIO_SIEX_SENHA` (ou cadastro em Administração → Serventia).

### ON-RTDPJ – API de Índices de RTD e RCPJ
- **Protocolo:** REST/JSON, UTF-8, datas ISO 8601, erros RFC 9457. `Idempotency-Key` obrigatório no POST, `If-Match` no PUT.
- **Rotas:** `POST /indices/api/v1/rtd/atos`, `POST /rcpj/atos`, `GET /atos/{protocoloEnvio}`, `PUT /atos/{protocoloEnvio}`, `GET /dominios/{tabela}`.
- **Ambientes:** homologação `https://indices.fpsti.com.br`; produção `https://indices.rtdbrasil.org.br`.
- **Autenticação:** `Authorization: Bearer` com token do Autenticador API ONRTDPJ; o CNS vem do token. 401 sem token, 403 sem habilitação.
- **Manual:** "API de Índices de Atos de RTD e RCPJ", nov/2026, irtdpjbrasil.org.br.
- **Como obter:** a serventia, habilitada na central ON-RTDPJ, gera o token no Autenticador. Pedir também a API de pedidos eletrônicos.
- **Variáveis:** `CARTORIO_ONRTDPJ_TOKEN` (e `_HML_TOKEN`).

### CRC Nacional / ON-RCPN
- **Protocolo:** SOAP. Cada mensagem é um XML assinado, codificado em Base64. Serviços `enviarCertidao.cfc`, `obter2aViaCertidaoPendente.cfc`, `obterRegistrosCarregados.cfc` e cargas.
- **Ambientes:** homologação `wsh.registrocivil.org.br`; produção `ws.registrocivil.org.br`.
- **Autenticação:** usuário da CRC e certificado ICP-Brasil do oficial.
- **Manual:** Manuais de Webservices e de cargas da CRC (Arpen-Brasil). Os públicos são de 2017; pedir a versão vigente.
- **Como obter:** cadastro da serventia na CRC com o certificado do oficial e pedido à Arpen-Brasil de acesso ao webservice de homologação.
- **Variáveis:** `CARTORIO_CRC_USUARIO`, `_SENHA`, `_CERTIFICADO`, `_CERTIFICADO_SENHA`.

### ONR – SAEC (WS Ofício, certidões e títulos)
- **Protocolo:** SOAP (namespace WSOficio). Métodos ObterXMLSolicitacoes_v4, DevolverCertidao, EnviarAnexoCertidao_DocID, FinalizarRespostaCertidao, InformarCustasCertidao.
- **Autenticação:** o Login devolve um token de 6 caracteres, de uso único e válido por 8 horas; cada chamada leva SHA-1(chave + token). Acesso restrito por IP. Anexos em PDF ou P7S assinados com ICP-Brasil.
- **Manual:** e-book "Integração da Certidão Automática" (onr.org.br).
- **No sistema:** antes de cada chamada o adaptador faz o Login, lê o token da resposta e envia o hash SHA-1(chave + token).
- **Como obter:** pedir a chave e a liberação do IP fixo do servidor a oficioeletronico@onr.org.br.
- **Pedir ao ONR:** WSDL e URLs de homologação e produção, manual do e-Protocolo (títulos) e do SREI.
- **Variáveis:** `CARTORIO_ONR_CHAVE`, `CARTORIO_ONR_URL`.

### CENPROT – Central Nacional de Protesto
- **Base normativa:** Provimento CNJ 225/2026 (arts. 263-A a 263-J). Anexo VIII: envio preferencialmente por "API padronizada e homologada", lotes em JSON (XML subsidiário), UTF-8, datas ISO 8601, valores com 2 casas.
- **Autenticação:** "autenticação forte e controle de credenciais"; mecanismo definido pela central.
- **Relatórios:** bimestrais à Corregedoria estadual quando houver ocorrências; quadrimestrais à Corregedoria Nacional.
- **Como obter:** credenciamento do tabelionato no IEPTB-Brasil e pedido de acesso à API homologada.
- **Pedir ao IEPTB:** rotas da API, endereço de homologação, emissão do token. As rotas do adaptador são provisórias.
- **Variáveis:** `CARTORIO_CENPROT_TOKEN`, `CARTORIO_CENPROT_URL`.

### CENSEC (CEP, RCTO, CESDI)
- **Protocolo:** webservice com manual restrito a integradores.
- **Como obter:** a empresa de software preenche o formulário "Integração Empresas de Software" do CNB-CF (CNPJ, CPF do representante, Acordo de Cooperação Técnica assinado em PDF/A com certificado) e recebe o ambiente de homologação. O tabelião pede acesso no formulário de Tabelião/Oficial. Base de soluções: suporte.notariado.org.br.
- **Pedir ao CNB-CF:** manual de integração CENSEC, URLs e credenciais de homologação.
- **Variáveis:** `CARTORIO_CENSEC_TOKEN`, `CARTORIO_CENSEC_URL`.

### e-Notariado
- **Protocolo:** API com manual restrito. Integração com o RI Digital usa "Chave de Acesso" e "ID do parceiro" gerados no RI Digital.
- **Como obter:** mesmo formulário de integração do CNB-CF.
- **Pedir ao CNB-CF:** especificação da API e ambiente de homologação.
- **Variáveis:** `CARTORIO_ENOTARIADO_TOKEN`, `CARTORIO_ENOTARIADO_URL`.

### CONECTA+RN
- **Situação:** especificação não publicada.
- **Pedir à CGJ/TJRN (ofício):** manual da API, URLs, forma de autenticação e quais pedidos chegam por ela (PEN-15).
- **Variáveis:** `CARTORIO_CONECTA_TOKEN`, `CARTORIO_CONECTA_URL`.

### SIRC
- **Protocolo:** portal e webservice da Dataprev com certificado ICP-Brasil. Prazo de envio: 1 dia útil.
- **Como obter:** cadastro da serventia no SIRC com o certificado do oficial.
- **Pedir à Dataprev:** manual do webservice de lote e endereço de homologação. Alternativa: enviar pela CRC, que repassa ao SIRC.
- **Variáveis:** `CARTORIO_SIRC_CERTIFICADO`, `_CERTIFICADO_SENHA`.

### Receita Federal – CPF no registro civil
- **Situação:** não há credencial direta. O CPF é emitido pela CRC no ato do registro (convênio RFB × Arpen-Brasil). CNPJ do RCPJ segue pela REDESIM.
- **Pedir à Arpen-Brasil:** a operação de CPF no webservice da CRC.

### CNIB 2.0
- **Protocolo:** portal `https://indisponibilidade.onr.org.br`, sem API publicada para serventias.
- **Autenticação:** certificado ICP-Brasil A3 ou em nuvem.
- **Como obter:** primeiro acesso no portal com o certificado do oficial; cadastrar prepostos. Suporte: suporte@indisponibilidade.org.br.
- **Pedir ao ONR:** se há API de consulta para serventias.

### DOI
- **Protocolo:** DOI-Web (`https://doi.rfb.gov.br/`) com importação de arquivo JSON (JSON Schema 2020-12; leiaute em `doi.rfb.gov.br/api/layout-doiweb.json`). Sem webservice nem homologação.
- **Autenticação:** gov.br prata ou ouro e certificado do titular ou de procurador com procuração digital no e-CAC.
- **Prazo:** último dia útil do mês seguinte ao ato.
- **No sistema:** Centrais → "DOI do mês" lista os atos com DOI, mostra o que falta em cada um (CIB, código IBGE, endereço, CPF/CNPJ válido etc.) e baixa o arquivo `doi-AAAA-MM.json` só com as declarações completas. Estrutura conferida com as "Orientações DOI Importação" (RFB, abr/2025): declaração plana com as listas `alienantes` e `adquirentes`; CIB só quando o imóvel tem, validado pelo dígito verificador do tópico 4. Faça uma importação de teste no DOI-Web antes do primeiro uso real.

### COAF – Siscoaf
- **Protocolo:** portal web, sem webservice para notários e registradores.
- **Autenticação:** gov.br com certificado digital, obrigatório desde 18/09/2023 (Comunicado Siscoaf 88).
- **Como obter:** habilitar a serventia no Siscoaf com o certificado do oficial e cadastrar o responsável por PLD.

## 4. Ordem sugerida

1. SIEX (só falta o chamado no Agile).
2. ON-RTDPJ e CRC (manual público; pedir token e usuário).
3. ONR (e-mail para a chave e liberação do IP).
4. CENSEC e e-Notariado (formulário do CNB-CF, um para os dois).
5. CENPROT, CONECTA+RN e SIRC (pedir a especificação).
6. CNIB, DOI e COAF ficam no portal; o sistema controla prazo e recibo.

## 5. Fontes
- Manual SIEX v2.7 (TJRN, cópia do projeto).
- API de Índices de Atos de RTD e RCPJ, nov/2026: irtdpjbrasil.org.br/app/webroot/files/editor/files/API_Indices.pdf
- Manual de Webservices da CRC (Arpen-Brasil, 2017): portaldori.com.br, 11/12/2017.
- ONR, Integração da Certidão Automática: onr.org.br/wp-content/uploads/2024/09/ebook-final-3_compressed.pdf
- ONR/CNB-CF, Manual e-Not × RI Digital: onr.org.br/wp-content/uploads/2025/10/CNBCF-Manual-projeto-e-Not-RI-Digital-2.pdf
- Provimento CNJ 225/2026: atos.cnj.jus.br/files/original123126202605216a0efb1e4f593.pdf
- Manual CNIB 2.0 (TJBA): tjba.jus.br/portal/wp-content/uploads/2025/04/Manual-CNIB-Poder-Judiciario.pdf
- DOI: gov.br/pt-br/servicos/declarar-operacoes-imobiliarias e Orientações DOI Importação (RFB, abr/2025, enviado pelo João).
- Comunicado Siscoaf 88: gov.br/coaf/pt-br/sistemas/comunicado-siscoaf-88.pdf
- Formulário CNB-CF de integração: form.jotform.com/201767628522661
