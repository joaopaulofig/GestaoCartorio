# Auditoria de páginas por competência e reorganização da navegação

Data: 2026-12-05 · Base: PR 9 (obrigações e consultas) · Escopo: **estrutura e navegação** (cores e tipografia ficam com o redesenho da interface, que aguarda aprovação).

## 1. Regra adotada

A serventia declara as competências que exerce em **Administração → Serventia → Competências** (o mesmo campo é preenchido pelo Cadastro CNJ/Justiça Aberta; coluna `serventia.atribuicoes`; ao menos uma é obrigatória). O modelo já existia; faltavam clareza na tela e a aplicação da regra.

**Sem a competência, nada dela aparece e nada dela abre.** Aplicação em quatro camadas (`cartorio/competencias.py`):

1. **Menu e painel** são montados só com as competências ativas (e habilitadas para o usuário).
2. **Rotas próprias** (`/modulo/<c>`, `/consultas/<c>`, `/notas`, `/balcao`, `/ri/`, `/protesto`, `/rcpn`, `/rcpj`) respondem 403 "Competência não habilitada" (barreira única na aplicação).
3. **Rotas por registro** (`/atos/<id>`, `/protocolos/<id>`, obrigações, procedimentos) passam por `exigir(..., atribuicao)`, que agora também confere a serventia.
4. **Serviços** (`abrir_protocolo`, `criar_ato`) recusam competência ausente, mesmo por chamada direta.

Dados já gravados permanecem no banco; reabilitar a competência traz tudo de volta.

## 2. Páginas por competência

| Grupo | Páginas (rota) | Competência exigida |
|---|---|---|
| Notas | `/modulo/notas`, `/balcao` (firmas e autenticações, cartões, termos), `/notas/livro`, `/notas/agenda`, `/consultas/notas` | notas |
| Registro de Imóveis | `/modulo/ri`, `/ri/matriculas/<n>`, `/ri/encerramento`, `/ri/indicadores`, `/consultas/ri` | ri |
| Registro Civil (RCPN) | `/modulo/rcpn`, `/rcpn/anotacoes`, `/consultas/rcpn` | rcpn |
| Protesto | `/modulo/protesto`, `/protesto/painel`, `/protesto/lote/*`, `/consultas/protesto` | protesto |
| RTD | `/modulo/rtd`, `/consultas/rtd` | rtd |
| RCPJ | `/modulo/rcpj`, `/rcpj/entidades`, `/consultas/rcpj` | rcpj |
| Atendimento (transversal, filtrado por competência) | `/protocolos`, `/protocolos/novo`, `/pessoas`, `/tarefas`, `/prazos`, `/certidoes`, `/consultas`, `/buscar` | todas as ativas |
| Acervo e relatórios (filtrado) | `/livros`, `/indices`, `/relatorios/mensal` | todas as ativas |
| Financeiro e fiscal (transversal puro) | `/caixa`, `/caixa/relatorios`, `/fiscal/nfse`, `/livro`, `/selos` | — |
| Centrais, Governança, Admin | `/integracoes`, `/lgpd`, `/auditoria`, `/admin/*` | — (admin: fluxos, emolumentos, usuários e obrigações listam só as ativas) |

## 3. Problemas encontrados e o que foi feito

| # | Problema | Onde | Solução |
|---|---|---|---|
| 1 | Menu mostrava "Firmas" e "Livros de Notas" fora de grupo e uma lista "Atribuições" misturada com transversais | menu lateral | Menu agrupado: Atendimento · uma seção por competência · Acervo e relatórios · Financeiro e fiscal · Centrais · Governança · Sistema |
| 2 | **Páginas órfãs** (sem nenhum link): `/indices`, `/notas/agenda`, `/ri/indicadores`, `/protesto/painel`, `/rcpn/anotacoes`, `/admin/fluxos`, `/admin/centrais` | todo o sistema | Entraram no menu da competência (ou nas abas de Administração) |
| 3 | **Quase órfãs** (só um link escondido em outra página): `/livros`, `/ri/encerramento`, `/rcpj/entidades`, `/relatorios/mensal` | idem | Entraram no menu |
| 4 | Competência ausente aparecia em listas e filtros: protocolos, índices, emolumentos, fluxos, usuários, novo protocolo, relatório mensal, livros e termos, obrigações (admin), certidões (inclusive o quadro de espécies), prazos, tarefas, busca | vários | Filtrados pelas competências ativas |
| 5 | Qualquer URL de módulo ausente abria normalmente (`/modulo/protesto` etc.) | rotas | Barreira central (403) |
| 6 | Painel mostrava indicadores globais e cartões sem separar por competência; fila e KPIs contavam atos de competência desabilitada | `/` | Painel por competência: protocolos abertos, a conferir, a selar e selados hoje + atalhos (Novo ato, páginas da competência, Consultar) |
| 7 | Rótulo "Atribuições" no cadastro sem explicar o efeito | `/admin/serventia` | Seção "Competências da serventia" com texto da regra |
| 8 | Páginas sem trilha; as que tinham, cada uma de um jeito | várias | Trilha automática "Início › Competência › Seção" nas páginas de competência que não trazem a própria |
| 9 | Abas de Administração não incluíam Fluxos e Centrais | `/admin/*` | Abas completas |
| 10 | `/consultas` redirecionava à 1ª competência sem indicar as demais | consultas | Abas só com competências ativas (já existia; agora via helper único) |

## 4. Pontos que ficaram para decidir (não alterei)

- **Pessoas → detalhe** ainda lista os protocolos da pessoa de qualquer competência (mostra o nome, não abre o ato bloqueado). Decidir se oculta.
- **Usuário restrito a uma competência que a serventia desabilitou** vê painel vazio com aviso; o admin deve reatribuir.
- **Caixa, Selos e NFS-e** são transversais; os selos de tipos usados só por competência desabilitada continuam no estoque.
- Nomes curtos do menu ("Prenotação e registros", "Apontamento e protesto") são propostas; ajustar se o oficial preferir outros.
- Cores e tipografia: nada alterado (aguardam o redesenho).

## 5. Verificação

- `tests/test_competencias.py` (14 testes): menu só com as ativas, menu completo, 403 nas rotas de cada uma das seis competências quando ausentes, formulários e listas sem a ausente, recusa na abertura de protocolo, painel e certidões, ao menos uma competência, reabilitação.
- Suíte completa verde.
- Capturas em `docs/auditoria-navegacao/`: `antes-*` (PR 9) e `depois-*`, nas configurações **só Notas+RI** (`notas-ri`) e **todas** (`todas`), para o painel e para "Novo atendimento".

## Atualização de 2026-12-06 (uso por toque)

O menu agrupado descrito acima foi enxugado: as telas transversais (tarefas, prazos, certidões, consultas, livros, índices, relatório, caixa, conciliação, notas fiscais, livro diário, selos, centrais, LGPD e auditoria) passaram a ser abertas pelas áreas **Acompanhar**, **Financeiro e fiscal** e **Gestão e conformidade** (`/area/{chave}`), em abas com cartões grandes. As competências continuam com uma entrada cada, e seus atalhos moram no painel e na página da competência. Detalhes em `docs/formatos-minutas-filiacao-toque.md`.
