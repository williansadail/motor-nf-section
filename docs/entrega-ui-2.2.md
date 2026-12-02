# Entrega UI 2.2 — 16/10/2026

Publicada por autorização expressa do usuário na instância de produção local:

- Sincronização: **http://localhost:8080/sincronizacao**.
- Logs de tarefas: **http://localhost:8080/logs/tarefas**.
- Ações de usuários: **http://localhost:8080/auditoria**.

## Versão implantada

API e worker usam `nfse-plataforma:ui-2.2-20261016`, ID
`sha256:4b44cfe9576bd56e720c992e630afd29875874ca482c304a20e33b5c3782844f`.
A configuração `.env` fixa essa tag para reinícios posteriores. Dependências Python preservam
o conjunto validado. O banco permanece na revisão `0005`, sem novas migrações nesta entrega.

A sincronização agora concentra ação principal, resumo da execução e busca de emitentes.
Histórico e resultados detalhados ficam na área própria de logs, com pesquisa, filtros e paginação.
As ações dos usuários permanecem segregadas na auditoria. Tabelas e demais listagens compartilhadas
usam peso regular 400, incluindo nomes e indicadores, preservando as cores dos estados.

## Verificações

- 255 testes Python aprovados dentro da imagem final, exclusivamente no banco `nfse_ui_test`.
- 28 testes JavaScript aprovados; ruff, `git diff --check` e `alembic check` aprovados.
- API e worker saudáveis, `/healthz` respondendo `ok: true`.
- Produção sem modo demonstrativo, sem arquivo `.env` ou preparação de dados fictícios na imagem,
  e sem usuário demonstrativo no banco de produção.
- No navegador: sincronização simplificada, ferramentas recolhidas, acesso ao resultado real,
  pesquisa por ID exato, paginação do histórico e resultado por empresa de uma tarefa antiga.
  Escape devolveu o foco à tarefa e preservou a página 2. Auditoria segregada conferida.
- Cabeçalhos, dados e indicadores retornaram peso de fonte 400. Nenhum erro de console observado.
- Nenhuma emissão, cancelamento ou substituição foi disparada durante a verificação.

Contagens antes/depois: 2 emitentes, 2 usuários, 12.230 notas, 2 certificados,
12.256 documentos fiscais, 26 eventos e 0 pessoas. Dados e credenciais existentes preservados.

## Backup e reversão

Backup consistente em `migracao-ui-2-2-20261016/`, ignorado pelo Git: banco, arquivos, configuração,
chave do cofre, checksums e contagens. API e worker foram pausados após confirmar ausência de
operações ativas. O dump foi restaurado integralmente em PostgreSQL temporário com rede isolada,
com contagens idênticas. Arquivo do volume validado por gzip/tar. Verificador temporário removido.

Imagem anterior preservada como `nfse-plataforma:rollback-ui-2.2-20261016` (UI 1.2.1).
Reversão de código, da raiz do projeto, com Docker disponível:

```powershell
docker compose --env-file .env -f docker/compose.yml -f docker/compose.local.yml -f docker/compose.rollback-ui-2.2.yml up -d --no-build --pull never --wait api worker
```

Ambas as imagens conhecem a revisão `0005`; a reversão conserva banco e arquivos atuais.
A configuração de reversão foi validada e não precisou ser acionada. Enquanto estiver ativa,
manter esse override nos comandos. Para retomar UI 2.2, usar o comando sem o override.

## Próximas melhorias, por prioridade

1. **Recuperação de sincronizações:** explicar causas por empresa, filtrar pendências por resultado/emitente
   e oferecer nova tentativa seletiva, mediante ação explícita do usuário.
2. **Rascunhos de emissão:** salvar por usuário e emitente, recuperar o preenchimento e proteger a saída da tela.
3. **Validação orientada:** erros junto aos campos, conferência do cadastro/certificado e revisão dos dados
   antes do envio, com ambiente de produção identificado com clareza.
4. **Dashboard operacional:** priorizar pendências de sincronização, certificados e eventos, com atalhos de correção.
5. **Acesso:** recuperação e alteração de senha com fluxo próprio e mensagens claras.

Planejamento registrado; essas próximas melhorias ainda não fazem parte desta imagem.
Cada parte seguirá implementação, verificação e teste humano antes de outra publicação.
