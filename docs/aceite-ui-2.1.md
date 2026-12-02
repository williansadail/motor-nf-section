# Ciclo 2, parte 1 — resultados da sincronização

Esta versão foi revisada após feedback humano. O aceite atual está no
[ciclo 2, parte 2](aceite-ui-2.2.md), com o histórico transferido para uma área própria de logs.
O roteiro abaixo registra a entrega anterior.

**Liberado somente para teste humano:** http://127.0.0.1:8081/sincronizacao.
Conta: `teste-ui@section.com.br` / `Teste-UI-2026!`. Versão visível: `Section UI C2.1`.
A produção em http://localhost:8080 permanece na imagem UI 1.2.1.

## Entrega

- Resultado agregado distingue Concluída, Com pendências, Falha, Interrompida e ausência de resultado.
- Contagens por empresa distinguem sucesso, falha, interrupção e empresas não processadas.
- Uma carteira encerrada com falhas não recebe mais o indicador verde de sucesso.
- Histórico antigo é interpretado na consulta, sem reescrever registros ou mudar o contrato de `status`.
- Novas tarefas de sincronização/diagnóstico recebem uma fase final consolidada, sem herdar o erro
  isolado da última empresa. O dashboard usa o mesmo resumo.
- O número de cada tarefa abre seu resultado; consultar o histórico preserva a página e o acompanhamento
  da tarefa em andamento. “Voltar à tarefa mais recente” restaura o acompanhamento.
- O botão de parada identifica a tarefa em andamento, mesmo durante a consulta de um resultado antigo.
- Verificação de conexões e aviso de serviço indisponível usam linguagem operacional.

## Roteiro de aceite

1. Nas quatro primeiras linhas, conferir os cenários fictícios: resultado parcial, todas com falha,
   interrupção e sucesso. Abrir cada um pelo número e conferir o indicador e os resultados por empresa.
2. Conferir que uma conexão fictícia indisponível aparece como falha, com a orientação ao lado.
3. Ir à página 2 do histórico, abrir uma tarefa e retornar à mais recente. O histórico deve continuar na página 2.
4. Abrir um resultado com 60 empresas e paginar seus resultados; a paginação do histórico deve permanecer independente.
5. Repetir no celular, conferindo os botões e a leitura dos resultados.

Não há worker, certificados ou transmissão fiscal neste ambiente. Os cenários já estão preparados;
não é necessário iniciar tarefas para testar esta entrega.

## Evidências

247 testes Python e 19 testes JavaScript aprovados; ruff e `git diff --check` aprovados.
Após o ajuste de redação, os 17 testes de resultado foram executados novamente e aprovados.
No navegador: quatro estados conferidos, tarefa histórica aberta na página 2 e retorno à tarefa
mais recente preservando a página. Em viewport de 390 px, o painel ocupa 351 px e a página não
apresenta transbordamento horizontal; botões e resumo foram conferidos visualmente.
Testes JavaScript verificam também o acompanhamento de tarefa ativa,
o aviso de conclusão parcial e o alvo do cancelamento durante uma consulta histórica.

Aceite humano pendente. Próxima parte: orientar a recuperação das empresas com falha, com ações
explícitas e sem repetir automaticamente operações.
