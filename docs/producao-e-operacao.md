# Produção e operação (12/12/2026)

## Windows: rodar o sistema
1. Instale o Python 3.11+ (python.org), marcando **Add python.exe to PATH**.
2. Dê dois cliques em `iniciar.cmd`. Na primeira vez ele instala as bibliotecas; a senha inicial do `admin` aparece na janela (troca e MFA obrigatórios no primeiro login).
3. Treinamento: `iniciar-demonstracao.cmd` (banco separado, senha `Demo@Cartorio2026`).
4. Backup diário: `agendar-backup.cmd D:\CopiaCartorio` (agenda às 19h, guarda os 60 mais recentes e copia para o outro disco, conferindo o hash).
5. Restaurar: feche o sistema e rode `restaurar-backup.cmd dados\backups\cartorio-AAAAMMDD-HHMMSS.db`. O backup é verificado (integridade do banco e cadeia de auditoria) antes de entrar; o banco anterior fica guardado ao lado, nunca é apagado.

## Rede da serventia / HTTPS
- Acesso por outras máquinas: `python -m cartorio --host 0.0.0.0`, sempre atrás de um proxy reverso com HTTPS (Caddy, nginx ou IIS).
- Com HTTPS defina `CARTORIO_COOKIE_SEGURO=1`: o cookie passa a ser `Secure` e o sistema envia `Strict-Transport-Security` (HSTS).
- `CARTORIO_CHAVE` fixa a chave de assinatura; sem ela o sistema gera uma ao lado do banco. **Inclua `dados\.chave` na cópia de segurança.**
- **HTTPS direto, sem proxy** (13/12): `python -m cartorio gerar-certificado nome-do-servidor` cria `dados\tls\cartorio.crt/.key` (autoassinado; instale o `.crt` como autoridade raiz confiável nos computadores, ou use certificado de uma autoridade). Inicie com `--tls-cert ... --tls-chave ... --host 0.0.0.0`: o cookie `Secure` e o HSTS ligam sozinhos. Testado (HTTPS 200 + `Strict-Transport-Security`).
- **Como serviço (Windows)**: `instalar-servico.cmd [porta] [certificado.crt chave.key]` como Administrador cria a tarefa "SistemaCartorioRN" (sobe com o Windows, como SYSTEM, log em `dados\servico.log`); `instalar-servico.cmd remover` desfaz. Rode `iniciar.cmd` uma vez antes.

## Selos (revisão de 12/12)
- Selos de anos anteriores nunca são sorteados (CN TJRN, art. 121-E, parágrafo único). Antes, na virada do ano, um selo antigo no início do estoque bloqueava todas as emissões mesmo com lote novo. Agora o sorteio usa só o ano corrente, o painel mostra os vencidos e eles saem do estoque ao reiniciar.
- Reserva (etapa 4) e consumo (após o pagamento) usam a mesma função de escolha; o consumo confere se a linha foi realmente atualizada (sem selo duplicado sob concorrência; testado com 4 processos).
- Selo reservado não pode ser cancelado à mão: volta ao estoque quando a minuta muda ou o ato é cancelado. Painel de selos mostra os reservados.

## MFA (Prov. CNJ 213)
Obrigatório para admin, oficial e substituto fora da demonstração (configuração no primeiro login). Reforçado: o código TOTP só vale **uma vez** (reutilizar o mesmo código em outra sessão é recusado) e **5 erros encerram a sessão** e a conta volta ao login (registrado na auditoria). Celular perdido: `python -m cartorio redefinir-senha LOGIN --zerar-mfa`.

## LGPD
- **Anexos cifrados em repouso**: documentos, anexos dos atos e digitalizações do balcão são gravados cifrados (Fernet/AES + HMAC); o hash SHA-256 e o download continuam funcionando. A chave fica em `dados\.chave-anexos` (ou `CARTORIO_CHAVE_ANEXOS`). **Sem a chave os arquivos não abrem: guarde-a numa cópia separada.** O backup do banco (`backup`) **não inclui** a pasta de arquivos: copie também `dados\documentos`, `dados\anexos`, `dados\digitalizacoes` e a chave. Para cifrar os anexos antigos: `python -m cartorio criptografar-anexos`. Não substitui o BitLocker.
- **Retenção**: `python -m cartorio retencao` informa e `--aplicar` elimina sessões expiradas e e-mail/telefone de quem revogou todos os consentimentos há mais de 30 dias (`--dias`). Nunca toca em atos, livros, selos nem na auditoria.
- Novo: **relatório de acessos por titular** (LGPD → "Relatório de acessos por titular"): quem consultou, alterou ou exportou os dados, com data. A própria consulta fica na auditoria.
- Retenção: atos e livros são permanentes (Lei 8.935/94, art. 46); contatos por consentimento são eliminados pela tela da pessoa; PLD 5 anos.
- Disco criptografado (BitLocker) é requisito da instalação, não do programa; ver lista abaixo.

## Continua dependendo de terceiros (parâmetros já existem)
Credenciais SIEX/TJRN reais, certificado e CNPJ da NFS-e, integrações reais com CRC, CENSEC, ONR, CNIB, CENPROT, ON-RTDPJ (hoje simuladas), BitLocker/criptografia de anexos, teste de invasão independente, e as decisões do oficial listadas em `docs/auditoria-homologacao-2026-12-12.md` (§3).

## Leitura automática do escaneado (OCR) — opcional
Se o `tesseract` (idioma português) e o `pdftoppm` estiverem instalados, a etapa 6 lê sozinha a última linha numerada quando o operador deixa o campo em branco, e registra "(última linha lida por OCR)". Sem eles nada muda: o operador informa a linha. Tudo local, nenhum dado sai da máquina.

## Checklist: o que João/oficial precisa fornecer ou decidir (não dá para fazer por código)
**Fornecer**
- [ ] Credenciais SIEX/TJRN (homologação e produção) e acesso aos manuais restritos (CENSEC, e-Notariado, CONECTA+RN, SIRC).
- [ ] Credenciais de CRC, ONR, CNIB, CENPROT, ON-RTDPJ (variáveis `CARTORIO_<CENTRAL>_...`, ver `docs/centrais-credenciais.md`).
- [ ] Certificado digital A1 e CNPJ/código IBGE da serventia para a NFS-e.
- [ ] Ativar o BitLocker no computador do servidor.
- [ ] Certificado HTTPS da serventia (ou instalar o autoassinado nas máquinas) e definir onde ficará a cópia externa do backup e da chave dos anexos.
- [ ] Teste de invasão independente (terceiro).
**Decidir (oficial)**
- [ ] PEND-FL-03: emitir o selo definitivo já na etapa 4 (hoje fica reservado até o pagamento).
- [ ] PEND-FL-01: linhas por folha (40) e caracteres por linha (90) dos livros fora do RI.
- [ ] PEND-FL-04: prioridade do contraditório; PEND-FL-06: depósito prévio na prenotação (LRP 206-A).
- [ ] Art. 188 §1º (5 dias), virada de ano do Livro 1 e do protesto, uma prenotação por CV, baixa excepcional de selo, selo do protesto (N2), PEN-01 a PEN-36 (capítulo 12), texto das minutas.
