# Entrega UI 3.1 — rascunhos de emissão

Publicada por autorização expressa do usuário em 16/10/2026 na produção local:
<http://localhost:8080/emissao>.

API e worker usam `nfse-plataforma:ui-3.1-20261016`, ID
`sha256:50251c6f030f12e6f6a2af95bf3a8ee76e048ba9fa5741bcbf5541c2386b98dd`.
A tag está fixada no `.env`, sem montagem do código-fonte e com modo demonstrativo desativado.
Banco atualizado de 0005 para 0006. A identificação fiscal `SectionEmissor 1.0` foi preservada.

## Comportamento

Na tela de [Emissão](http://localhost:8080/emissao), cada usuário pode salvar um preenchimento
incompleto, retomar em outra sessão, copiar, arquivar e restaurar seus próprios rascunhos.
A lista oferece busca por título, emitente e situação, com paginação no servidor.
O salvamento é manual. Alterações pendentes geram aviso ao navegar; revisões impedem que
uma aba sobrescreva silenciosamente a edição salva em outra.

Salvar não reserva número nem encaminha uma nota. O envio continua exigindo a ação explícita
do operador e as validações fiscais existentes. O vínculo com a solicitação é atômico e
idempotente. Rascunhos são privados ao autor, inclusive entre administradores.

## Verificações

- **280 testes Python aprovados sobre o código da imagem final**, somente no banco isolado
  `nfse_ui_test`. Apenas testes e executor de testes foram montados no contêiner temporário.
- **47 testes JavaScript aprovados**; ruff, `git diff --check` e `alembic check` aprovados.
- API e worker saudáveis na mesma imagem. `/healthz` pela porta 8080 retorna `ok: true`.
- Navegador autenticado como Atendimento: editor, lista vazia de rascunhos, filtros,
  paginação e worker ativo conferidos. Console sem erros. Nenhum rascunho fictício criado
  em produção e nenhuma emissão ou sincronização disparada nessa conferência.
- Imagem sem `.env`, segredos, dados demonstrativos, testes ou diretórios `.claude`.

Contagens antes/depois: **2 emitentes, 2 usuários, 12.230 notas, 2 certificados,
12.256 documentos fiscais, 26 eventos, 0 pessoas e 107 tarefas**. Solicitações de emissão,
emissões e pedidos de evento continuam zerados; filas ociosas. A tabela nova iniciou vazia,
sem usuário demonstrativo na produção.

## Backup e reversão

Backup desta entrega: `migracao-ui-3-1-20261016/`, ignorado pelo Git.
API e worker foram pausados com filas ociosas. Dump, volume de arquivos/cofre, configuração
e chave foram copiados com checksums. O dump foi integralmente restaurado em PostgreSQL
temporário sem rede e todas as contagens coincidiram. O arquivo do volume passou por
verificação gzip/tar. O contêiner temporário e seu volume foram removidos.
As contagens, scripts e identificação dos contêineres publicados estão junto ao backup.
Imagem anterior preservada como `nfse-plataforma:rollback-ui-3.1-20261016` (UI 2.3).

A migração 0006 adiciona apenas a tabela `rascunhos_emissao`. A reversão de código conserva
essa tabela e seus dados. O override inicia a API anterior diretamente com uvicorn, porque
o Alembic antigo não conhece a revisão 0006. Não executar downgrade para reverter a interface.

```powershell
docker compose --env-file .env -f docker/compose.yml -f docker/compose.local.yml -f docker/compose.rollback-ui-3.1.yml up -d --no-build --pull never --wait api worker
```

Para retomar a versão nova, usar o comando sem o override. Banco e arquivos devem ser
preservados em ambos os casos. O worker da UI 2.3 já entende as solicitações vinculadas,
pois o fluxo fiscal permanece na fila existente.

## Próximas melhorias

1. Validação junto aos campos e revisão dos dados antes do envio.
2. Dashboard com pendências e atalhos de correção.
3. Recuperação e alteração de senha com fluxo próprio.

Cada incremento seguirá implementação, verificação e teste humano no ambiente isolado
antes de uma nova publicação autorizada.
