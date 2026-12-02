# Aceite humano — ciclo UI 2.3

Status: publicação autorizada pelo usuário e concluída em produção em 16/10/2026, imagem `nfse-plataforma:ui-2.3-20261016`. Ver [registro da entrega, backup e reversão](entrega-ui-2.3.md). O roteiro abaixo permanece disponível no ambiente isolado.

## Entrega

- Logs com filtro “Resultado da sincronização → Com falhas por empresa”, aplicado no servidor antes da contagem e da paginação.
- Diagnóstico operacional por empresa com orientação, mensagem técnica recolhida e disponibilidade calculada pelo cadastro atual.
- Seleção explícita das falhas para nova tentativa. Empresas com sucesso, sem identidade confiável, inativas, com sincronização pausada ou certificado ausente/vencido não entram na seleção.
- Nova tarefa vinculada à original, com o subconjunto de empresas nos parâmetros e registro de auditoria na mesma transação.
- Reenvio da mesma seleção retorna a tentativa existente, inclusive depois de finalizada. Empresas já encaminhadas apontam para a tentativa; outras falhas podem ser tratadas separadamente. Se a nova tentativa falhar, a próxima recuperação parte dela.
- Lock transacional impede que duas sessões enfileirem sincronizações conflitantes ao mesmo tempo.
- Worker respeita a seleção, revalida o cadastro e não transforma uma seleção vazia/inválida em consulta de toda a carteira. Empresa removida/inativada após o enfileiramento produz falha explícita.
- Resultados completos ficam recolhidos quando há diagnóstico de falhas. Fonte das tabelas permanece monoespaçada, peso 400. No celular, a recuperação usa blocos por empresa, sem rolagem horizontal.

O diagnóstico classifica mensagens conhecidas; causas não reconhecidas recebem orientação para revisão técnica. Ele não confirma que um problema externo foi resolvido nem substitui a validação do certificado pelo coletor.

## Onde testar

- URL: <http://127.0.0.1:8081/logs/tarefas?resultado_sync=com_falhas&tarefa=67>
- Conta demonstrativa: `teste-ui@section.com.br` / `Teste-UI-2026!`.
- Tarefa **#67**: cenário reservado para avaliação humana. Uma empresa elegível, uma bloqueada e uma concluída com sucesso.
- Tarefa **#65**: cenário usado na verificação do navegador; tentativa **#66** criada e interrompida antes de executar.

O ambiente não tem worker; as novas tentativas ficam na fila. Os endereços SEFIN/ADN apontam para a porta local 9, sem transmissão fiscal. O único certificado demonstrativo é autoassinado, gerado localmente e guardado no cofre de teste, sem validade fiscal. Nenhum cadastro, XML ou certificado de produção foi copiado.

## Roteiro

1. Abra a tarefa #67 e confira o diagnóstico e o motivo de bloqueio. A empresa concluída aparece apenas em “Todos os resultados por empresa”.
2. Marque a empresa “Recuperação Fictícia — Teste de Nova Tentativa”. O botão deve indicar uma selecionada.
3. Abra a confirmação e cancele. A seleção deve permanecer e nenhuma tarefa deve ser criada.
4. Confirme a nova tentativa. Abra o vínculo para a nova tarefa: resultado “Na fila”, origem #67 e uma empresa selecionada.
5. Retorne à tarefa original. A empresa encaminhada deve mostrar o vínculo da tentativa, sem permitir outro envio por este registro.
6. Feche o painel. O filtro aplicado e a página devem permanecer na URL e na listagem. Teste também o período e a limpeza dos filtros.
7. Em uma tela de celular, confira seleção, orientação e mensagens técnicas. Não deve haver rolagem horizontal na recuperação.
8. Para liberar a fila fictícia depois do teste, vá a Sincronização e interrompa a execução pendente. O histórico deve preservar a tentativa cancelada.

## Validação automatizada

Suíte completa: **266 testes Python e 32 testes JavaScript aprovados**. Ruff, `alembic check` e `git diff --check` aprovados. Os testes Python usam exclusivamente `nfse_ui_test`, separado do banco de aceite `nfse_ui`. A imagem anterior UI 2.2 foi executada sem rede e sem banco: rejeitou `sync_selecao` sem consultar o ADN.

Inclui: escopo de empresa, rejeição de sucessos e cadastros bloqueados, recuperação individual, cancelamento, filtro com paginação no SQL, idempotência após término, recuperação em etapas, rollback se a auditoria falhar, worker com seleção vazia e duas sessões concorrentes. Navegador: confirmação cancelada e confirmada, tarefa vinculada, cancelamento da fila, fontes peso 400, viewport 390 × 844 e console sem erros.

Sem migração de esquema. A nova tentativa usa o tipo próprio `sync_selecao`: um worker anterior rejeita esse tipo sem consultar o ADN. API e worker foram atualizados juntos na publicação. Em um rollback, interromper tentativas pendentes e verificar o histórico; não converter o tipo para `sync_carteira`.

## Próximo ciclo

Próximo incremento: rascunhos de emissão com salvamento e retomada; depois, validação dos campos e revisão antes do envio. As próximas publicações seguirão etapas próprias, com backup, imagem versionada e validação de API e worker.
