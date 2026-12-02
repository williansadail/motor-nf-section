# Entrega UI 1.2.1 — 16/10/2026

Implantada na instância de uso deste computador: **http://localhost:8080**.
Autorização: solicitação do usuário para aplicar as melhorias em produção e iniciar a próxima rodada.

- API e worker: `nfse-plataforma:ui-1.2.1-20261016`.
- ID da imagem: `sha256:d01ffe964a900922b5d6209b1b2a78f58a7ed395d552621f7b5aa3a74aba5bef`.
- Imagem anterior preservada: `nfse-plataforma:rollback-ui-20261016`.
- Banco migrado de `0002` para `0005`: campos de endereço, opção de inscrição municipal e tabela de pessoas.
  As migrações são aditivas. Não foi executado downgrade.
- Dependências Python fixadas no conjunto validado em `docker/requirements-runtime.txt`, também usado no CI.
- CSS e JavaScript próprios têm URL identificada pelo conteúdo para renovar o cache dos navegadores.
- Comando da API usa `exec uvicorn` para encaminhar os sinais de encerramento.
- Arquivos de demonstração e pastas `.claude` excluídos do build; modo de teste desligado.

## Verificação

230 testes Python aprovados dentro da imagem final, usando exclusivamente `nfse_ui_test`;
15 testes JavaScript aprovados. Ruff, `git diff --check` e `alembic check` aprovados.
API e worker saudáveis. Conta Atendimento e sessão existente preservadas.

No navegador de produção: oito listagens renderizadas, paginação até a página 490 de Notas,
abertura de nota real, fechamento por Escape e foco devolvido ao botão Detalhes.
Fonte monoespaçada e novo CSS confirmados após recarregamento; nenhum erro de console observado.
Não foram emitidas, canceladas ou substituídas notas durante a verificação.

Contagens antes/depois: 2 emitentes, 2 usuários, 12.230 notas, 2 certificados,
12.256 documentos e 26 eventos. Nenhum usuário demonstrativo na produção.

## Backup e reversão

Backup local em `migracao-ui-20261016/` (ignorado pelo Git): dump PostgreSQL, volume de arquivos,
configuração, chave do cofre, checksums e contagens. API e worker foram pausados para a cópia.
O dump foi restaurado integralmente em PostgreSQL temporário isolado, com contagens idênticas;
o arquivo do volume passou na verificação gzip/tar. O verificador temporário foi removido.

Para reverter somente o código, executar da raiz do projeto, com o Docker disponível:

```powershell
docker compose --env-file .env -f docker/compose.yml -f docker/compose.local.yml -f docker/compose.rollback-ui.yml up -d --no-build --pull never --wait api worker
```

O override seleciona a imagem anterior e inicia a API sem executar o Alembic antigo,
que não conhece a revisão `0005`. Conserva o banco e os arquivos atuais. A configuração de
reversão foi validada; a reversão não foi acionada. Manter esse override nos comandos enquanto
a reversão estiver ativa. Para retomar esta entrega, usar o mesmo comando sem o override.

## Próxima entrega

Ciclo 2, parte 1: resultados coerentes das tarefas de sincronização e consulta do histórico.
Entregar primeiro no ambiente fictício em `http://127.0.0.1:8081/sincronizacao`, com teste humano
antes de outra implantação. A produção permanece fixada na imagem acima durante esse trabalho.
