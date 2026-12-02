# Ciclo 2, parte 2 — sincronização e logs separados

Entrega de teste em **http://127.0.0.1:8081/sincronizacao**, identificada como `Section UI C2.2`.
Conta demonstrativa: `teste-ui@section.com.br` / `Teste-UI-2026!`.

## Revisão de UI e UX

O feedback identificou excesso de informação na sincronização. A tela reunia quatro tarefas
diferentes: iniciar operações, acompanhar a execução, investigar resultados e pesquisar o histórico.
A revisão separa o trabalho operacional da investigação de registros:

- **Sincronização:** uma ação principal, acompanhamento resumido, busca e paginação de emitentes.
  Contagens zeradas ficam fora do resumo. CNPJ acompanha o nome para reduzir colunas.
- **Manutenção:** verificação de conexões e reconstrução do índice ficam em uma seção recolhida.
- **Logs e auditoria:** navegação entre ações de usuários e tarefas do sistema, em áreas distintas.
  O histórico de tarefas fica em **http://127.0.0.1:8081/logs/tarefas**.
- **Investigação:** pesquisa por número (`#64` procura o ID exato), empresa ou mensagem; filtros
  por tipo, estado de execução e período de criação no horário de Brasília. “Finalizadas” inclui
  resultados com pendências; o resultado operacional continua identificado em sua própria coluna.
- **Detalhes:** painel acessível por tarefa com resultados paginados por empresa; informações
  técnicas recolhidas. Escape fecha e devolve o foco à lista, conservando filtros e página.
- **Leitura:** peso 400 nos cabeçalhos, dados, nomes, links e indicadores das listagens compartilhadas,
  inclusive cartões de notas e relatórios HTML. Cores de status preservadas. Títulos das páginas
  continuam usando sua hierarquia. O DANFSe oficial não foi alterado.

A lista de logs usa resposta resumida; os resultados completos são carregados ao abrir uma tarefa.
Os contratos anteriores da API permanecem disponíveis. O acompanhamento não baixa o histórico
completo e preserva o filtro e a página dos emitentes durante atualizações.

## Roteiro humano

1. Abrir Sincronização e conferir que não existe histórico nem tabela de resultados nessa tela.
2. Buscar `Aurora`, conferir um emitente e limpar a busca. Abrir as ferramentas de manutenção.
3. Acessar “Ver resultado completo” da última execução: deve abrir Logs com a tarefa selecionada.
4. Fechar o painel e pesquisar `Conexão fictícia`; devem aparecer duas tarefas demonstrativas.
5. Limpar e filtrar “Interrompidas”; deve aparecer uma tarefa. Experimentar tipo e período.
6. Inverter as datas e pesquisar: aparece a orientação e a lista anterior é preservada.
7. Limpar, ir à página 2, abrir uma tarefa com 60 empresas e paginar seus resultados.
   Fechar por Escape: a lista principal deve continuar na página 2 e o foco voltar ao botão da tarefa.
8. Usar as abas de Logs e auditoria para conferir a separação entre operações e ações de usuários.
9. Conferir o peso regular das fontes em Sincronização, Logs, Notas e outros cadastros.
10. Repetir em celular: controles, leitura, rolagem das tabelas e fechamento do painel em tela cheia.

Não é necessário disparar operações para avaliar os cenários preparados. O ambiente contém dados
fictícios, não tem worker nem certificados e não transmite ao SEFIN/ADN.

## Verificação técnica

255 testes Python e 28 testes JavaScript aprovados; ruff e `git diff --check` aprovados.
Os sete testes dos novos filtros foram repetidos após o ajuste da busca por ID exato.
Há cobertura de totais paginados, busca literal com `%` e `_`, intervalo de Brasília inclusive,
validação de filtros, autenticação, preservação do contrato anterior e navegação segregada.
JavaScript cobre respostas atrasadas, fechamento durante a consulta, URLs com filtros/página,
atualização da tarefa atual, prevenção de disparo duplicado e preservação da consulta de emitentes.

No navegador foram conferidos busca de emitente, link direto ao resultado, pesquisa por mensagem,
filtro de interrupção, validação de datas, paginação independente e retorno de foco por Escape.
Cabeçalhos, dados e indicadores retornaram peso de fonte 400. Em largura de 390 px, o formulário
de logs ocupa 351 px, sem transbordamento da página; o painel ocupa 390 × 844 px, com fechar de 44 px.

O usuário autorizou a implantação em produção em 16/10/2026. A revisão foi publicada na
instância de uso com a imagem UI 2.2; ver [registro da entrega](entrega-ui-2.2.md).
