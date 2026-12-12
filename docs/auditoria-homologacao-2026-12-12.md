# Auditoria das mudanças do Antigravity e prontidão para homologação (12/12/2026)

## 1. O que foi mudado
As mudanças de João existem só na pasta local `versao-atual` (git local, branch `refactor/fluxo-unico`, 3 commits de 06/12 à noite; nada foi enviado ao GitHub). O commit "Baseline" é a v10 (= PR 15). Os 2 commits novos foram aplicados sobre o PR 15 nesta branch:

| Mudança | Status |
|---|---|
| Etapa 1 como porta de entrada (descrição, apresentante, título, matrículas, contraditório, orçamento consolidado do protocolo) | OK, testada |
| Ambiente `/entrada/{competência}` e `/ri/prenotacao` nas 6 competências; botão "Nova Prenotação/Protocolo" no módulo | OK, as 6 telas e todos os serviços abrem (200) |
| Etapas 2 e 3 inline (qualificação e exame/check-list na própria etapa) | OK, testes passam |
| Prenotação (2600103) como 1º lançamento e `seloReferencia` dos atos do protocolo | OK, testado |
| Adicionar serviços ao mesmo protocolo na etapa 1 | OK |
| **Defeito corrigido**: apresentante novo criado sem validar CPF/CNPJ, sem formatar (duplicava cadastro) e sem a permissão `pessoa.editar` | Corrigido + teste |

Verificação: 181 testes no PR 15; 183 com as mudanças do João; 184 com a correção. Fluxo em 7 etapas, numeração atômica, selos, formatos/filiação, NFS-e e livro caixa continuam passando.

## 2. Lacunas para implantação e homologação (por prioridade)
**Bloqueantes técnicos**
1. Os 15 PRs estão empilhados e abertos; `main` ainda é a v3. Mesclar a pilha em ordem (ou consolidar numa branch) e tornar `main` a fonte única. Hoje há 3 cópias divergentes (GitHub, `versao-atual`, zips).
2. Sem CI (`.github/workflows`): rodar os testes a cada PR.
3. Sem restauração de backup por comando (há backup, hash e "teste de restauração"); criar `python -m cartorio restaurar` e rotina agendada com cópia externa.
4. Produção: HTTPS (proxy reverso), `CARTORIO_COOKIE_SEGURO=1`, HSTS, uvicorn como serviço, dependências com hashes/lock.
5. MFA: existe, mas desligado na demo; ligar e testar em instalação real (Prov. CNJ 213).

**LGPD/segurança** — encarregado e política já no cadastro; falta: relatório de acessos por titular, rotina de anonimização/retenção documentada, criptografia do disco/anexos em repouso, teste de invasão básico e revisão de logs sem dados pessoais.

**Funcionais** — integrações reais (SIEX, CRC, CENSEC, ONR, CNIB, CENPROT, ON-RTDPJ) e NFS-e só simuladas; OCR do escâner; selo de protesto (N2); matrícula de 32 dígitos.

## 3. Depende do oficial / decisão de negócio
PEND-FL-01 (linhas/colunas por folha), PEND-FL-03 (selo definitivo na etapa 4), PEND-FL-04 (prioridade do contraditório), PEND-FL-06 (depósito prévio na prenotação, LRP 206-A), art. 188 §1º, virada de ano do Livro 1 e do protesto, uma prenotação por CV, baixa excepcional de selo, PEN-01 a PEN-36 do capítulo 12, credenciais/certificado/CNPJ/IBGE da serventia.
