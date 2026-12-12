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
- Como serviço (Windows): NSSM ou Agendador de Tarefas "ao iniciar o sistema" executando `iniciar.cmd --sem-navegador --host 0.0.0.0`.

## Selos (revisão de 12/12)
- Selos de anos anteriores nunca são sorteados (CN TJRN, art. 121-E, parágrafo único). Antes, na virada do ano, um selo antigo no início do estoque bloqueava todas as emissões mesmo com lote novo. Agora o sorteio usa só o ano corrente, o painel mostra os vencidos e eles saem do estoque ao reiniciar.
- Reserva (etapa 4) e consumo (após o pagamento) usam a mesma função de escolha; o consumo confere se a linha foi realmente atualizada (sem selo duplicado sob concorrência; testado com 4 processos).
- Selo reservado não pode ser cancelado à mão: volta ao estoque quando a minuta muda ou o ato é cancelado. Painel de selos mostra os reservados.

## LGPD
- Novo: **relatório de acessos por titular** (LGPD → "Relatório de acessos por titular"): quem consultou, alterou ou exportou os dados, com data. A própria consulta fica na auditoria.
- Retenção: atos e livros são permanentes (Lei 8.935/94, art. 46); contatos por consentimento são eliminados pela tela da pessoa; PLD 5 anos.
- Disco criptografado (BitLocker) é requisito da instalação, não do programa; ver lista abaixo.

## Continua dependendo de terceiros (parâmetros já existem)
Credenciais SIEX/TJRN reais, certificado e CNPJ da NFS-e, integrações reais com CRC, CENSEC, ONR, CNIB, CENPROT, ON-RTDPJ (hoje simuladas), BitLocker/criptografia de anexos, teste de invasão independente, e as decisões do oficial listadas em `docs/auditoria-homologacao-2026-12-12.md` (§3).
