# Aceite humano — UI 3.2: validação junto aos campos

Status: publicado por autorização expressa em 16/10/2026 na produção local,
<http://localhost:8080/emissao>, imagem `nfse-plataforma:ui-3.2-20261016`, schema 0006.
Registro de backup, publicação e reversão em [entrega da UI 3.2](entrega-ui-3.2.md).
O ambiente fictício permanece disponível em <http://127.0.0.1:8081/emissao>.

Esta é a primeira das quatro melhorias planejadas. A etapa consolidada de revisão antes
do envio será a próxima entrega, seguida pelo dashboard e pelo fluxo de senhas.

## Comportamento

- Botão **Verificar preenchimento** disponível no início e ao fim do formulário.
- Resumo de pendências antes dos grupos, com atalhos que abrem o grupo recolhido e focam o campo.
- Mensagens junto aos campos, borda de destaque, `aria-invalid` e descrição acessível.
  A identificação do campo permanece estável quando a mensagem aparece.
- Erros de documentos repetidos indicam o número do documento de dedução ou reembolso.
- Campos obrigatórios para emitir são identificados. Competência em branco continua usando
  a data da emissão; não é apresentada como obrigatória.
- Depois da primeira conferência, editar invalida o resultado e sair do campo agenda uma
  nova verificação. Respostas atrasadas não substituem o resultado de outro preenchimento.
- Falha de rede informa que a conferência não foi concluída e conserva os dados.
- Blocos incompletos que seriam omitidos do payload são sinalizados: pessoa com dados mas
  sem identificação, intermediário ativado, benefício sem identificador, dedução por documentos
  sem documentos e compra governamental sem ente escolhido.
- Prévia e emissão também apresentam erros 422 no resumo. As validações existentes do
  servidor continuam obrigatórias. A conferência não representa autorização do SEFIN.
- Salvar rascunho permanece permitido com pendências. O resultado da conferência não é
  armazenado como parte dos dados fiscais do rascunho.
- Listas de pendências e avisos usam a fonte monoespaçada das listagens, peso 400;
  mensagens próximas dos campos também usam peso 400.

## Cenários e roteiro

Conta fictícia: `teste-ui@section.com.br` / `Teste-UI-2026!`.
Não usar credenciais nem dados de produção neste ambiente.

1. Em um novo preenchimento vazio, clique em **Verificar preenchimento**. Confira os atalhos
   para emitente, serviço, descrição, valor e percentual do Simples.
2. Recolha os grupos e selecione a pendência da descrição. O grupo Serviço deve abrir e
   o foco deve ir ao campo. Preencha uma descrição e saia dele: o erro deve desaparecer
   depois da nova conferência, conservando as outras pendências.
3. Em **Meus rascunhos**, busque `Conferência fictícia` e retome
   **Conferência fictícia — preenchimento completo**. Clique em verificar: deve aparecer
   **Preenchimento conferido**, com avisos informativos separados. Não acione a geração de DPS.
4. Para testar correções sem sobrescrever o cenário completo, use **Salvar como novo**.
   Experimente documento curto, competência futura, endereço incompleto e valores inválidos.
   Os erros devem orientar o campo ou grupo correspondente. Cancele um salvamento/troca
   quando quiser preservar a edição local.
5. Ative intermediário sem identificação e dedução por documentos sem adicionar documentos.
   A conferência deve apontar essas pendências. Salvar o rascunho deve continuar funcionando.
6. No celular, confira leitura, alvos de toque e acesso aos campos. A página deve manter
   a largura da tela; tabelas de rascunhos e solicitações usam sua própria região de rolagem.

Também está disponível **Validação — preenchimento parcial**, criado na conferência desta
entrega. O emitente **Conferência Fictícia — Somente Simulação** tem serviço de teste,
emissão exclusivamente simulada e sincronização desativada. O Compose permanece sem worker,
com destinos SEFIN/ADN locais na porta 9. Nenhuma transmissão fiscal foi efetuada.

## Verificações e limites

- **286 testes Python e 63 testes JavaScript aprovados**. Ruff, `git diff --check` e
  `alembic check` aprovados. Bancos `nfse_ui_test` para testes automatizados e `nfse_ui`
  para avaliação humana; nenhuma suíte apontou para produção.
- Navegador: formulário vazio, abertura/foco de grupo recolhido, mensagens acessíveis,
  correção ao sair do campo, salvamento parcial e conferência completa com avisos verificados.
- Viewport 390 × 844: largura do conteúdo 375 px, sem transbordamento da página. Controles
  de pendências com texto em fluxo normal e alvos de ao menos 44 px. Viewport restaurado.
- Cenário completo conferido sem criar solicitação, emissão ou número. A base fictícia
  mantém as 60 solicitações e 60 emissões anteriores, com zero sequenciais de DPS.
- `POST /api/emissao/{empresa_id}/validar` reutiliza `PedidoEmissao`, regras de prontidão
  e prévia XSD existentes. A consulta é autenticada, respeita o escopo do emitente e CSRF.
  Não grava auditoria fiscal, rascunhos, fila ou sequenciais, nem consulta SEFIN/ADN.
- Erros do contrato retornam caminhos de campo e mensagens, sem copiar a entrada para a
  resposta. Falhas de cadastro e regras fiscais sem caminho específico permanecem no resumo
  geral; não se atribui uma causa a um campo por aproximação de texto.
- A avaliação desta entrega não substitui o aceite fiscal. Regras que dependem de cadastros
  externos continuam sujeitas à validação do serviço nacional no envio.
- Não há migração de esquema nesta entrega. API e worker saudáveis na imagem imutável
  da UI 3.2, publicada após autorização específica e backup restaurado e conferido.
