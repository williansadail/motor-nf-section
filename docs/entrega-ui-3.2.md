# Entrega UI 3.2 — validação junto aos campos

Publicada por autorização expressa do usuário em 16/10/2026 na produção local:
<http://localhost:8080/emissao>.

API e worker usam `nfse-plataforma:ui-3.2-20261016`, ID
`sha256:d074c5dc0125e90e59f68882b59a42f544f15512b871804d0fed60964c340a1e`.
Tag fixada no `.env`, modo demonstrativo desativado e sem montagem do código-fonte.
Schema permanece 0006, sem migração. A identificação fiscal `SectionEmissor 1.0` foi preservada.

## Comportamento

Na tela de [Emissão](http://localhost:8080/emissao), **Verificar preenchimento** apresenta
as pendências junto aos campos e em um resumo com atalhos. Selecionar uma pendência abre
o grupo recolhido e posiciona o foco. Depois da primeira conferência, alterações invalidam
o resultado e sair de um campo agenda nova verificação.

Mensagens distinguem falhas da conferência e erros do preenchimento. Os dados são preservados
em falhas de conexão; respostas atrasadas não substituem outro preenchimento. Blocos parciais
que seriam omitidos do pedido são sinalizados. Listas usam a fonte monoespaçada e peso 400.

Salvar rascunhos incompletos continua permitido. Conferir não reserva número, cria solicitação,
assina ou envia uma nota. As validações de servidor e a confirmação de emissão permanecem.
Pendências de cadastro e regras fiscais sem campo específico aparecem no resumo geral.

## Verificações

- **286 testes Python aprovados sobre o código da imagem final**, somente no banco isolado
  `nfse_ui_test`. Apenas testes e executor de testes foram montados no contêiner temporário.
- **63 testes JavaScript aprovados**; ruff, `git diff --check` e `alembic check` aprovados.
- API e worker saudáveis na mesma imagem; `/healthz` pela porta 8080 retorna `ok: true`.
- Navegador autenticado como Atendimento: formulário vazio com cinco pendências; atalho
  abriu o grupo Serviço e focou a descrição, com `aria-invalid` e descrição acessível.
  Emitente selecionado e endpoint de conferência verificado, retornando quatro pendências.
  Fonte monoespaçada em peso 400 e console sem erros.
- Nenhuma emissão, sincronização, reserva de número ou gravação de rascunho foi disparada
  nessa conferência. Testes com preenchimento completo permanecem no ambiente fictício.
- Imagem sem `.env`, segredos, testes, diretórios `.claude` ou preparador de dados fictícios.

Contagens antes/depois e após a conferência: **2 emitentes, 2 usuários, 12.230 notas,
2 certificados, 12.256 documentos fiscais, 26 eventos, 0 pessoas e 107 tarefas**.
Rascunhos, solicitações de emissão, emissões, pedidos de evento e sequenciais permanecem
zerados; nenhum usuário demonstrativo em produção. Filas ociosas.

## Backup e reversão

Backup desta entrega: `migracao-ui-3-2-20261016/`, ignorado pelo Git.
API e worker foram pausados com filas ociosas. Banco, volume de arquivos/cofre, configuração
e chave foram copiados com checksums. O dump foi integralmente restaurado em PostgreSQL
temporário sem rede; todas as contagens coincidiram. O arquivo do volume passou por
verificação gzip/tar. O contêiner temporário e seu volume foram removidos.
Scripts, contagens e identificação dos contêineres publicados estão junto ao backup.
Imagem anterior preservada como `nfse-plataforma:rollback-ui-3.2-20261016` (UI 3.1).
Configuração de reversão validada; não foi necessário acioná-la.
O override de reversão conserva o banco, os rascunhos e os arquivos atuais.
Ambas as versões usam schema 0006; não executar downgrade.

```powershell
docker compose --env-file .env -f docker/compose.yml -f docker/compose.local.yml -f docker/compose.rollback-ui-3.2.yml up -d --no-build --pull never --wait api worker
```

Para retomar a versão nova, usar o comando sem o override.

## Próximas melhorias

1. Revisão consolidada dos dados antes do envio, com retorno aos campos para correção.
2. Dashboard com pendências e atalhos de resolução.
3. Recuperação e alteração de senha com fluxo próprio.

Cada parte seguirá implementação, verificação e teste humano no ambiente isolado antes
de nova publicação autorizada.
