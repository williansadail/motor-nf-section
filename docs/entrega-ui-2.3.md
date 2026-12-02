# Entrega UI 2.3 — 16/10/2026

Publicada por autorização expressa do usuário na instância de produção local:
<http://localhost:8080/logs/tarefas>.

## Versão implantada

API e worker usam `nfse-plataforma:ui-2.3-20261016`, ID
`sha256:0a42c2815c2d375535af49476170c6c40358de419f7f159c84b30b4231d689c2`.
A tag está fixada no `.env`. Banco na revisão `0005`, sem migração de esquema.
A identificação fiscal `SectionEmissor 1.0` foi preservada, pois é usada nos documentos fiscais.

Logs agora oferecem filtro de sincronizações com falhas, diagnóstico operacional por empresa,
seleção explícita para nova tentativa e vínculo entre a tarefa original e as tentativas.
Resultados completos ficam recolhidos durante a recuperação. No celular, os diagnósticos
aparecem em blocos por empresa. Tabelas mantêm fonte monoespaçada com peso 400.

O tipo próprio `sync_selecao` preserva o subconjunto na fila. O backend valida as empresas,
o escopo do usuário e o cadastro atual. Criação e auditoria são atômicas. Reenvio da mesma
seleção retorna a tentativa existente; empresas encaminhadas apontam para ela. Outras falhas
podem ser tratadas em etapas separadas. O worker revalida as condições antes da consulta.

## Verificações

- **266 testes Python aprovados dentro da imagem final**, somente no banco isolado `nfse_ui_test`.
- **32 testes JavaScript aprovados**, ruff, `git diff --check` e `alembic check` aprovados.
- API e worker saudáveis na mesma imagem; `/healthz` retorna `ok: true`.
- Imagem final sem `.env`, segredos, preparador de dados demonstrativos ou pastas `.claude`.
- Modo demonstrativo desativado; nenhum usuário demonstrativo no banco de produção.
- Navegador autenticado como Atendimento: novos filtros, tipo de tarefa seletiva, filtro com
  total paginado de 98 registros históricos e diagnóstico da tarefa real #132 conferidos.
  A conexão do navegador oscilou durante a checagem; o diagnóstico foi confirmado após retomá-la.
- Nenhuma nova sincronização, emissão, cancelamento fiscal ou substituição foi disparada na verificação.

Contagens antes/depois: **2 emitentes, 2 usuários, 12.230 notas, 2 certificados,
12.256 documentos fiscais, 26 eventos, 0 pessoas e 107 tarefas**. Nenhuma solicitação de emissão,
emissão ou pedido de evento pendente. Filas ociosas antes e depois da publicação.

## Backup e reversão

Backup consistente em `migracao-ui-2-3-20261016/`, ignorado pelo Git: dump PostgreSQL, volume
de arquivos/cofre, configuração, chave do cofre, checksums e contagens. API e worker foram
parados com filas ociosas para a cópia. O dump foi restaurado integralmente em PostgreSQL
temporário sem rede e todas as contagens coincidiram. O arquivo do volume passou por gzip/tar.
O contêiner temporário e seu volume foram removidos. Os scripts executados ficaram junto ao backup.

Imagem anterior preservada como `nfse-plataforma:rollback-ui-2.3-20261016` (UI 2.2).
O override de reversão foi validado, sem necessidade de acionamento.

Antes de reverter, drenar ou interromper tentativas seletivas pendentes. O worker anterior
rejeita `sync_selecao` sem consultar o ADN; esse comportamento foi testado sem rede ou banco.
Não converter essas tarefas para `sync_carteira`.

Da raiz do projeto, com Docker disponível:

```powershell
docker compose --env-file .env -f docker/compose.yml -f docker/compose.local.yml -f docker/compose.rollback-ui-2.3.yml up -d --no-build --pull never --wait api worker
```

As duas versões usam schema `0005`; o comando preserva banco e arquivos atuais. Manter o override
nos comandos enquanto a reversão estiver ativa. Para retomar a UI 2.3, usar o comando sem o override.

## Próximas melhorias

1. Rascunhos de emissão com salvamento por usuário e emitente, retomada e proteção ao sair da tela.
2. Validação junto aos campos e revisão dos dados antes do envio.
3. Dashboard com pendências de sincronização, certificados e eventos, com atalhos para correção.
4. Recuperação e alteração de senha com fluxo próprio.

Essas próximas melhorias ainda não fazem parte desta imagem. Cada incremento seguirá implementação,
verificação e teste humano no ambiente isolado antes de uma nova publicação.
