# Aceite humano — ciclo UI 3.1: rascunhos de emissão

Status: publicado por autorização expressa em 16/10/2026 na produção local,
<http://localhost:8080/emissao>, imagem `nfse-plataforma:ui-3.1-20261016`, schema `0006`.
Registro de backup, publicação e reversão em [entrega da UI 3.1](entrega-ui-3.1.md).
O ambiente fictício permanece disponível em <http://127.0.0.1:8081/emissao>.

## Comportamento entregue

- Salvar dados incompletos, com título e emitente, para retomar em outra sessão do mesmo usuário.
- Rascunhos privados ao autor, inclusive em relação a outros administradores. O escopo do emitente também é conferido em todas as operações.
- Área “Meus rascunhos” com busca por título, emitente e situação, total e paginação no servidor.
- Arquivar e restaurar, sem exclusão permanente. Salvar como novo mantém a edição local em uma cópia, útil para resolver conflito entre abas.
- Indicadores de alterações não salvas, salvando e última confirmação de salvamento. Salvar é uma ação manual; o sistema não promete salvamento automático.
- Confirmação antes de substituir o preenchimento, trocar de emitente ou navegar sem salvar. Recarregar e fechar a aba usam a proteção nativa do navegador. O primeiro emitente pode ser escolhido preservando título e campos já preenchidos.
- Competência, referência, endereços, destinatário, intermediário, IBS/CBS, obra, deduções, reembolsos e substituição preservados no formato de formulário.
- Cadastro e sequencial consultados novamente ao retomar. XML, número reservado, prévia e resultado antigo de validação não são guardados no rascunho. Alterar o preenchimento invalida a prévia exibida.
- Depois de encaminhado, o rascunho aponta para a solicitação existente e deixa de aceitar alterações. Reenviar a mesma operação retorna essa solicitação, sem criar outra. Para outra emissão, o operador inicia um novo preenchimento.

Os dados ficam no PostgreSQL, separados da fila fiscal. Salvar, arquivar ou retomar não gera DPS,
não reserva número e não consulta SEFIN/ADN. O envio continua dependendo de ação explícita,
das permissões e das validações fiscais existentes. A confirmação de emissão real foi preservada.

## Onde testar

- Conta demonstrativa: `teste-ui@section.com.br` / `Teste-UI-2026!`.
- 30 rascunhos e 3 arquivados sintéticos foram preparados. A verificação adicionou o rascunho
  “Verificação UI C3.1” e renomeou o antigo “Rascunho Fictício 001” para “Aceite — revisão de rascunho”.
- Os demais rascunhos fictícios permanecem disponíveis. “Rascunho Fictício 030” tem competência
  de 15/09/2026 e valor de R$ 125,50, com preenchimento ainda incompleto.
- Sem worker e com URLs fiscais na porta local 9. Os emitentes Aurora/Horizonte mantêm emissão
  desabilitada; o roteiro humano deste incremento é salvar e retomar, sem enviar notas.

## Roteiro humano

1. Abra “Meus rascunhos”, avance à segunda página e retome um rascunho. Confira título,
   emitente, competência, descrição e valor. Nenhum dado obrigatório deve ser exigido só para salvar.
2. Altere o título e outro campo. Clique em Notas no menu: a confirmação deve permitir cancelar
   e continuar editando. A indicação deve ser “Alterações não salvas”.
3. Salve o rascunho. Recarregue a página, busque pelo título e retome. Os dados devem continuar salvos.
4. Use “Novo preenchimento” e salve um rascunho próprio. Trocar de emitente com alterações pendentes
   deve pedir confirmação; cancelar conserva o emitente e os campos anteriores.
5. Abra o mesmo rascunho em duas abas. Salve na primeira e tente salvar uma alteração na segunda:
   o sistema deve informar o conflito, preservando a edição local. Use “Salvar como novo” para mantê-la em uma cópia.
6. Arquive um rascunho, localize em Arquivados e restaure. Volte ao filtro Em edição e retome.
7. Combine título, emitente e situação. Navegue entre páginas e mude o tamanho; os filtros aplicados
   devem permanecer. Teste também uma busca sem resultados.
8. Em celular, confira os botões do editor, o aviso de saída e a paginação. A página não deve
   ter rolagem horizontal; tabelas extensas mantêm rolagem dentro do próprio quadro.

Registre o feedback como aprovado ou ajustar, com os passos e o resultado esperado.

## Validação e limites

- **280 testes Python e 47 testes JavaScript aprovados**; ruff, `git diff --check` e `alembic check` aprovados.
- Banco dos testes automatizados: `nfse_ui_test`; banco de aceite humano: `nfse_ui`.
- Testes incluem preservação de campos opcionais, retomada parcial, erro de rede, reenvio de criação,
  conflito de revisão, cópia, troca de emitente, proteção ao sair, escopo/autor, CSRF,
  arquivamento reversível e encaminhamento atômico com auditoria.
- Navegador: paginação, retomada, confirmação de saída cancelada, salvamento, recarregamento,
  arquivamento e restauração conferidos. Fontes da lista com peso 400. Viewport 390 × 844 sem
  transbordamento da página após ajuste dos controles das solicitações. Console sem erros.
- Valores monetários de rascunhos parciais aceitam texto pt-BR ou decimal canônico. A retomada
  normaliza apenas os campos monetários/percentuais, preservando identificadores e textos.
  Formatos numéricos inválidos são recusados antes de alterar o formulário. R$ 125,50 conferido no resumo.
- Ao fim da conferência: 34 rascunhos, 60 solicitações e 60 emissões sintéticas já existentes,
  nenhum sequencial de DPS criado pelo fluxo de rascunhos. Nenhuma emissão foi disparada no navegador.
- Formato de formulário versionado em `1`, limite de 128 KB e até 500 itens por lista.
  Formato incompatível é recusado sem substituir a edição atual. Conteúdo fiscal não é copiado para a auditoria.
- A proteção de fechar/recarregar depende do diálogo nativo do navegador. Somente os dados
  confirmados em “Salvar rascunho” estarão disponíveis em uma nova sessão.

## Implementação e publicação

Migração **0006**, aditiva: tabela `rascunhos_emissao`, com autor, emitente, chave idempotente,
conteúdo, formato, revisão, datas e vínculo com a solicitação. O worker não reivindica essa tabela.
Teste e produção receberam a migração; em produção, após backup restaurado e conferido.

Rotas próprias em `/api/rascunhos-emissao`. A listagem omite o conteúdo completo do formulário;
o detalhe é carregado ao retomar. Atualizações usam revisão e lock de linha. A criação repetida
usa chave por sessão de edição. Encaminhamento, vínculo e auditoria são confirmados na mesma transação.

O JavaScript da emissão foi extraído para `static/js/emissao.js`; a persistência e a proteção de
navegação ficam em `static/js/rascunhos-emissao.js`, ambos com URL versionada pelo conteúdo.

Publicada com backup, imagem nova e migração 0006. Para reverter o código à UI 2.3
mantendo a tabela e os rascunhos, o comando de inicialização da API anterior deve pular o Alembic
antigo, que não conhece 0006. Não remover a tabela com dados de uso por causa de um rollback de código.

Próxima parte: validação orientada nos campos e revisão dos dados antes do envio.
