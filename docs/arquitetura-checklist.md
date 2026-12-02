# Checklist de arquitetura — melhoria prática e crescimento da base (21/09/2026)

Objetivo: chegar a uma arquitetura que aguente crescer em empresas, notas e usuários sem
reescrever o que já funciona. O ponto de partida é o que existe hoje, não um ideal abstrato.

Legenda: **P1** faz antes de ampliar a base · **P2** faz enquanto cresce · **P3** só quando o
número justificar. Esforço: **S** horas · **M** dias · **L** semanas.

## Estado atual (o que há para preservar)

| Camada | Como está | Avaliação |
|---|---|---|
| Código | `fiscal/` (XML, XSD, regras, tabelas, DANFSe — sem banco) · `emissor/` (payload, fila, eventos) · `buscador/` (ADN, ciclo de vida) · `core/` (config, auth, cofre, storage, tarefas) · `api/painel/` · `web/` (Jinja + Alpine) | Limites de módulo bons; `fiscal` puro é o maior ativo |
| Banco | Postgres 16, SQLAlchemy 2, Alembic (4 migrações), 23 tabelas, 46 índices, JSONB para payload/resultados, tudo escopado por `empresa_id` | Adequado até centenas de empresas |
| Fila | Worker único com APScheduler; jobs a cada 5 s/60 s; `FOR UPDATE SKIP LOCKED`; heartbeat em banco; réplicas permitidas por desenho | Simples e correto; sem prioridade nem justiça entre empresas |
| Arquivos | XML/DPS/PDF/cofre em volume local `/data` (Fernet para .pfx) | Amarra a um único host |
| Integrações | SEFIN (mTLS, gzip/base64), ADN (NSU, lotes de 50), ViaCEP, minhareceita, tabelas IBGE/NBS/RTC geradas | Sem backoff/circuit breaker explícitos |
| Segurança | Sessão com token hasheado, argon2, rate limit no login e nas rotas caras, auditoria, CSRF por cabeçalho, master key por secret, Caddy com TLS | Boa base; falta rotação e política de retenção |
| Operação | Compose único (api ×2 uvicorn, worker, postgres, caddy), `/healthz`, `/api/status`, logs structlog em json-file, `migrar_host.sh` com pg_dump | Sem CI, sem backup agendado, sem alerta |
| Testes | 203 testes (pytest em container), ruff | Sem teste de navegador; sem pipeline |

## 1. Código e limites de módulo

- [ ] **P1 · S** Manter `fiscal/` sem importar banco ou FastAPI (hoje é assim; colocar um teste que
      falhe se `plataforma.fiscal` importar `sqlalchemy`/`fastapi`).
- [ ] **P2 · M** Dividir `emissor/payload.py` (791 linhas) por domínio: pessoas, serviço, valores,
      tributação, IBS/CBS; reexportar em `payload.py` para não quebrar chamadas.
- [ ] **P2 · M** Tirar o componente Alpine de `emissao.html` (≈1 000 linhas, metade JS) para
      `static/js/emissao.js`; mesmo para `empresas.html`. Permite `node --check` e testes de unidade
      de `corpo()`/`aplicarPedido()` sem navegador.
- [ ] **P2 · S** Registrar os widgets reutilizáveis (`x-moeda`, `x-cep`, `x-municipio`, macros
      `identificacao`/`endereco_dual`) num `docs/frontend.md` com o contrato de cada um.
- [ ] **P3 · L** API v1 (`api/v1/`) para integrações externas com o mesmo `PedidoEmissao`: `ApiKey`
      já existe; faltam versionamento de contrato, idempotência exposta e webhooks.
- [ ] **P2 · S** Decidir o destino dos ganchos mortos: `Notificacao` (outbox), `MonitorEvento`,
      `webhook_url` em `SolicitacaoEmissao`. Ligar ou remover — código morto vira dívida.

## 2. Banco de dados e multi-tenancy

- [ ] **P1 · S** Índices compostos para as consultas que o painel faz por empresa:
      `nfse (empresa_id, data_emissao desc)`, `solicitacoes_emissao (empresa_id, status, id desc)`,
      `pedidos_evento (status, id)`. Conferir com `EXPLAIN` nas listagens.
- [ ] **P1 · S** Índice de expressão para a busca de tomador no histórico
      (`payload -> tomador ->> documento` em `solicitacoes_emissao`) — a rota `/api/consultas/tomador`
      faz varredura hoje.
- [ ] **P1 · S** `statement_timeout` na conexão (ex.: 30 s) e `pool_max_overflow` explícito; hoje
      `pool_size=5` sem limite de fila declarado, com 2 processos uvicorn + worker.
- [x] **P2 · M** (feito em 21/09/2026: tabela `pessoas`) Tabela de **tomadores** por empresa (documento, nome, endereço, IM, e-mail),
      alimentada pela emissão e pela sincronização. Hoje a "base" é o histórico de payloads: funciona,
      mas não permite editar nem listar.
- [ ] **P2 · S** Política de retenção: `emissao_log`, `log_sync`, `auditoria`, `sessoes` crescem sem
      poda. Job mensal com prazos definidos (XML/NFS-e: nunca; logs: 12 meses).
- [ ] **P2 · S** `alembic check` no CI (migração esquecida = build vermelho) e proibir
      `--autogenerate` sem revisão.
- [ ] **P3 · L** Particionar `nfse` e `documentos_fiscais` por ano (ou por empresa) quando passar de
      alguns milhões de linhas; até lá, só índices.
- [ ] **P3 · M** Postgres gerenciado com PITR (ou pgBackRest) quando o dado for de terceiros em
      volume — o `pg_dump` do script de migração não é backup.

## 3. Arquivos (XML, PDF, certificados)

- [ ] **P1 · S** Backup agendado de `/data` + `pg_dump` diário para fora do host (rclone para B2/S3),
      com **teste de restauração** documentado. Hoje só existe no `migrar_host.sh`.
      **Parcial (ver `docs/distribuicao-parceiros.md`):** `deploy/backup.sh` já faz o dump +
      volume diário por cron, local, em cada instância (sua e de cada parceiro). Falta o envio
      para fora do host (rclone) e o teste de restauração documentado.
- [ ] **P2 · M** Interface de storage (`core/storage.py` já concentra os caminhos): implementar um
      backend S3-compatível (MinIO/B2) atrás das mesmas funções, escolhido por configuração.
      Pré-requisito para mais de um host de API/worker.
- [ ] **P2 · S** Separar o cofre (`vault/`) do storage de notas em volumes distintos com permissões
      próprias; o .pfx cifrado não precisa ir para o mesmo backup que os PDFs.
- [ ] **P3 · S** Limpar PDFs não acessados há N meses (o DANFSe é regerado sob demanda e já tem
      cache) — é o maior consumidor de disco (≈50 KB por nota contra ≈15 KB do XML).

## 4. Fila e worker

- [ ] **P1 · S** Expor em `/api/status`: tamanho da fila por status, idade do item mais antigo,
      última execução de cada job, rejeições por código nas últimas 24 h. É o que permite saber
      **quando** escalar.
- [ ] **P1 · S** Política de retentativa explícita na fila de emissão e de eventos: backoff
      exponencial por tentativa, limite e estado "erro definitivo" (hoje `tentativas` existe, mas o
      intervalo é o do job).
- [ ] **P2 · M** Justiça entre empresas: `ORDER BY id` deixa uma empresa com 5 000 pedidos travar as
      demais. Reivindicar por rodízio de `empresa_id` ou limitar itens por empresa por ciclo.
- [ ] **P2 · S** Segunda réplica do worker no compose (o desenho já suporta) e a sincronização
      pesada (ADN) num processo separado dos jobs de 5 s.
- [ ] **P3 · L** Trocar polling por LISTEN/NOTIFY ou fila dedicada só se a latência de 5 s virar
      problema — para emissão fiscal, não é.

## 5. Integrações externas (SEFIN, ADN, ViaCEP, Receita)

- [ ] **P1 · S** Timeouts e retentativas por integração num só lugar (`sefin_client`, `coletor`,
      `consultas`): hoje cada um define o seu; padronizar e registrar latência/erro.
- [ ] **P2 · M** Circuit breaker por ambiente do SEFIN/ADN: após N falhas consecutivas, pausar os
      jobs por X minutos e alertar, em vez de martelar a API a cada 5 s.
- [ ] **P2 · S** Guardar código/mensagem de cada rejeição do SEFIN em tabela consultável (o XML já é
      guardado) — base para um painel de rejeições e para o suporte.
- [ ] **P2 · S** Cache local de ViaCEP/minhareceita (tabela com TTL) para não depender da
      disponibilidade deles na hora de emitir.
- [ ] **P3 · M** Produção restrita como homologação contínua: uma empresa de teste com certificado
      e um job noturno que emite/cancela para detectar mudança de comportamento do SEFIN antes dos
      clientes (depende de credencial que hoje não se tem).

## 6. Segurança e conformidade

- [ ] **P1 · S** Procedimento escrito de **rotação da master key** (recifrar o cofre) e de
      revogação de sessões/API keys; testar uma vez.
- [ ] **P1 · S** `pip-audit` e atualização de dependências no CI; `cryptography`, `lxml` e
      `reportlab` recebem CVE com frequência.
- [ ] **P2 · S** Cabeçalhos de segurança no Caddy (CSP, HSTS, X-Frame-Options); hoje só TLS.
- [ ] **P2 · M** Matriz de papéis por empresa (admin / operador / leitura) e escopo das API keys por
      empresa e por ação; hoje `papel` é global e `empresa_id` nulo vê tudo.
- [ ] **P2 · S** LGPD: inventário dos dados pessoais (CPF de tomadores, e-mails), prazo de retenção e
      exportação/exclusão por empresa cliente ao encerrar contrato.
- [ ] **P3 · M** 2FA (TOTP) opcional para admins.

## 7. Observabilidade e operação

- [ ] **P1 · S** `request_id` em cada log e resposta (middleware) para cruzar painel, worker e SEFIN.
- [ ] **P1 · S** Alertas mínimos (e-mail/Telegram a partir do próprio worker): worker sem heartbeat,
      fila com item há mais de 15 min, certificado a vencer (`alerta_cert_dias` já existe),
      sincronização falhando há mais de 1 h, disco acima de 80 %.
- [ ] **P2 · M** Métricas Prometheus (`/metrics`) e um painel; ou, no mínimo, os contadores do
      item 4 gravados por hora numa tabela para ver tendência.
- [ ] **P2 · S** Captura de exceções com contexto (Sentry ou GlitchTip auto-hospedado).
- [ ] **P2 · S** Runbook: o que fazer quando (a) SEFIN fora, (b) nota autorizada sem retorno,
      (c) cancelamento pendente, (d) restaurar backup. Metade já está em `docs/achados-leiaute.md`.

## 8. Qualidade, CI/CD e ambientes

- [x] **P1 · M** GitHub Actions: ruff + pytest com serviço Postgres + `alembic check` + build da
      imagem em cada push; tag semântica gera imagem publicada. Feito em `.github/workflows/ci.yml`
      — ver `docs/distribuicao-parceiros.md`.
- [x] **P1 · S** Deploy por script idempotente (`compose pull && up -d`, migração, smoke test em
      `/healthz`) e rollback por tag anterior. Feito em `deploy/atualizar.sh` +
      `scripts/frota.sh` (rollback = `atualizar.sh` com uma tag anterior). Falta a prévia de DPS
      no smoke test — hoje só confere `/healthz`.
- [ ] **P2 · M** Teste de navegador (Playwright) para os três fluxos que mudam toda semana:
      emissão com CEP/município, duplicar, cancelar. Cobre o que os testes de API não veem.
- [ ] **P2 · S** Ambiente `ensaio` (o compose já existe) com banco restaurado do backup da véspera:
      testa o backup e dá um lugar para o cliente validar antes da produção.
- [ ] **P3 · S** Marcar `fiscal/tabelas_rtc.py`, `nbs.py` e `municipios.py` com a data da fonte e
      um teste que avisa quando o portal publicar NT nova (hash das páginas de documentação).

## 9. Plano de crescimento por faixa

| Faixa | O que precisa estar pronto | Itens |
|---|---|---|
| até 50 empresas / 5 mil notas por mês (hoje) | backup, CI, alertas, índices | P1 das seções 2, 3, 4, 6, 7, 8 |
| 50 a 500 empresas | storage S3, 2 workers com justiça, tomadores, papéis por empresa, Playwright, métricas | P2 das seções 2, 3, 4, 6, 7, 8 |
| acima de 500 ou clientes via API | API v1 + webhooks, Postgres gerenciado com PITR, partições, homologação contínua em produção restrita, LGPD formal | P3 de todas as seções |

Gargalos previsíveis, na ordem em que aparecem: (1) disco do host único (PDF + XML), (2) tempo
de sincronização inicial de empresas grandes no ADN (50 por lote), (3) CPU do DANFSe em picos de
impressão, (4) latência do SEFIN em fim de mês. Nenhum exige trocar a arquitetura; todos exigem
medir antes (item 4, P1).

## 10. Primeiras duas semanas (ordem sugerida)

1. Backup diário para fora do host + teste de restauração (3, P1).
2. CI com ruff, pytest e `alembic check` (8, P1).
3. Índices compostos, índice de expressão do tomador e `statement_timeout` (2, P1).
4. `/api/status` com fila, idade, jobs e rejeições; alertas por heartbeat, fila e certificado (4 e 7, P1).
5. Backoff e erro definitivo na fila; timeouts padronizados (4 e 5, P1).
6. Procedimento de rotação da master key e `pip-audit` (6, P1).

## 11. Ciclos de UI/UX — aceite humano (16/10/2026)

Cada ciclo segue: delimitar escopo → implementar → verificar automaticamente e no navegador
→ liberar ambiente local de teste → registrar feedback humano → ajustar e só então avançar.
Não acumular várias mudanças de fluxo antes do aceite. Publicação na instância de uso é uma
etapa posterior ao teste de cada entrega.

| Ciclo | Entrega | Situação |
|---|---|---|
| 1 | Consulta de notas, tipografia e paginação de todas as listagens | Autorizado pelo usuário e implantado na instância de uso em 16/10/2026; ver entrega UI 1.2.1 |
| 2 | Resultados de sincronização, tela operacional simplificada e histórico segregado em logs | Autorizado pelo usuário e implantado em 16/10/2026; ver entrega-ui-2.2.md |
| 3 | Emissão: rascunho por usuário/empresa, proteção de descarte, revisão de dados e confirmação de produção | Rascunhos e proteção publicados na UI 3.1; revisão consolidada planejada |
| 4 | Validação junto aos campos, navegação entre grupos, prontidão do emitente e pendências acionáveis | Publicada na UI 3.2 por autorização expressa em 16/10/2026 |
| 5 | Dashboard com prioridades, acessibilidade/navegação móvel, ajustes de tabelas e recuperação/alteração de senha | Planejado |

### Ambiente de aceite do ciclo 1

- Subir: `docker compose -f docker/compose.ui.yml up -d --wait`.
- Abrir: `http://127.0.0.1:8081/notas` (a instância de uso permanece em `http://localhost:8080`).
- Conta demonstrativa: `teste-ui@section.com.br` / `Teste-UI-2026!`.
- Base própria `nfse_ui`: 240 notas sintéticas, incluindo canceladas, substituídas e homologação;
  62 emitentes, 160 pessoas e conjuntos adicionais de usuários inativos, eventos, solicitações
  simuladas, tarefas e auditoria para percorrer várias páginas. A conta demonstrativa tem perfil
  administrador exclusivamente nesta base. Não há certificados, XMLs reais ou worker. Downloads fiscais não
  fazem parte deste conjunto de dados; consultas, filtros, exportação CSV e detalhes podem ser testados.
- A versão do repositório é montada somente para leitura no ambiente de teste; reiniciar a API
  aplica alterações de Python. Templates e arquivos estáticos são lidos do repositório.
- Testes Python usam exclusivamente `nfse_ui_test`; nunca apontar pytest à base de uso ou de aceite.
- Parar preservando os dados: `docker compose -f docker/compose.ui.yml stop`.

### Roteiro humano do ciclo 1

1. Conferir a identificação do ambiente fictício e a lista inicial em produção.
2. Selecionar empresa, situação e período; buscar; abrir “Mais filtros” e combinar competência/valor.
3. Conferir os filtros aplicados. Alterar um campo sem buscar e verificar que a exportação ainda
   representa a lista exibida. Depois buscar novamente e conferir a atualização.
4. Avançar de página, rolar a lista e abrir uma nota: o painel deve aparecer imediatamente.
5. Conferir prestador, tomador, valores, competência e dados completos. Fechar pelo botão e por
   Escape; a lista deve conservar página, filtros, rolagem e foco no botão de origem.
6. Repetir no celular: filtros avançados recolhidos, fechamento acessível e detalhes em tela cheia.
7. Buscar um número inexistente e testar um intervalo de datas invertido: a orientação deve ser clara.

Verificação técnica realizada: 214 testes Python e 7 testes JavaScript aprovados; ruff e
`alembic check` aprovados.
No navegador: página 2 mantida ao fechar o painel por Escape, foco devolvido ao botão de origem
e rolagem preservada (1564 px antes/depois); filtro e link de exportação coerentes; painel de
390 px em viewport de 390 px, sem transbordamento horizontal do conteúdo. Os testes JavaScript
cobrem respostas fora de ordem, fechamento durante carregamento, falha de paginação e exportação.
As demais telas seguem a versão atual do repositório; o escopo de aceite deste ciclo é `/notas`.

Registrar feedback por item: **aprovado** ou **ajustar**, passos para reproduzir e resultado esperado.
O usuário autorizou a implantação em produção em 16/10/2026; ver [registro da entrega](entrega-ui-1.2.md).

### Padrão tipográfico das listagens (feedback do ciclo 1)

Listagens extensas usam a mesma fonte da coluna **Nº** de `/notas`: a família `--mono`
(`ui-monospace`, Cascadia Mono, Consolas, JetBrains Mono, monospace), com números tabulares.
O padrão é aplicado a todas as tabelas compartilhadas, aos cartões de notas no celular,
aos dados completos da nota e aos relatórios HTML, tanto em tabela quanto em fichas e impressão.
No painel, o tamanho-base dessas listagens é 12 px; a opção de grade densa controla o espaçamento.

### Entrega 1.2 — exibição e paginação de todas as listagens

- Componente único com intervalo/total, 10/25/50/100 itens por página (padrão 25), primeira,
  anterior, páginas numeradas, próxima, última e salto direto quando houver muitas páginas.
- Controles acima e abaixo dos resultados, com adaptação para celular e indicação da página atual.
- Cabeçalho fixo no quadro da tabela, altura limitada, navegação por teclado e linhas alternadas.
- Paginação no servidor em notas, eventos, cadastros de pessoas, emitentes, usuários,
  solicitações de emissão, auditoria e histórico de tarefas. Seletores e dashboard preservam
  o contrato anterior de listas simples. Os resumos de cinco itens do dashboard continuam sendo prévias.
- Listas internas de eventos da nota, linha do tempo da emissão, serviços e resultados de
  sincronização usam o mesmo controle, sem compartilhar estado com a listagem principal.
- Filtros aplicados permanecem durante a navegação. Trocar o tamanho retorna à primeira página;
  falhas conservam os dados anteriores e respostas atrasadas são descartadas. Se o total diminuir,
  a consulta ajusta para a última página existente. Atualizações automáticas preservam a página.
- Em emitentes e usuários, há busca por nome/documento ou nome/e-mail. O filtro de pessoas
  inativas agora possui parâmetro explícito e funciona com o total paginado.

Aceite humano da entrega 1.2: testar tamanho de página, primeira/última, salto direto, filtros,
listas vazias, retorno de detalhes e controles no celular nas oito telas acima. Em Pessoas,
selecionar **Empresa Fictícia Aurora** ou **Empresa Fictícia Horizonte** para percorrer os cadastros.
O usuário autorizou a implantação dessas entregas em produção em 16/10/2026.

Verificação da entrega 1.2: **229 testes Python e 15 testes JavaScript aprovados**, ruff e
`git diff --check` aprovados. No navegador foram conferidos os controles das oito telas,
última página e salto para a página 12 em Notas, troca para 10 itens, paginação independente
do histórico/resultados/emitentes da sincronização, linha do tempo com 40 etapas e controles
móveis de 390 px sem transbordamento horizontal. Os testes cobrem contratos antigos,
restrição de acesso aos usuários, escopo dos emitentes, contagens/filtros e respostas fora de ordem.

### Entrega 2.3 — recuperação seletiva de falhas

Publicada por autorização expressa em 16/10/2026 na produção local, imagem `nfse-plataforma:ui-2.3-20261016`.
O cenário de aceite permanece em `http://127.0.0.1:8081`. Ver [registro da publicação](entrega-ui-2.3.md).
Logs têm filtro de sincronizações com falhas, diagnóstico por empresa e seleção explícita para
nova tentativa. O tipo `sync_selecao` preserva o subconjunto na fila; auditoria e criação são
atômicas, com proteção contra reenvio e sincronizações conflitantes. No celular, os diagnósticos
aparecem em blocos com fonte leve. Resultados completos ficam recolhidos durante a recuperação.

Validação: **266 testes Python e 32 JavaScript aprovados**, lint e esquema conferidos, navegador
desktop e 390 × 844 sem erros de console. A imagem anterior do worker foi testada sem rede e
rejeita a nova tarefa sem consultar o ADN. Ver [roteiro de aceite e limites](aceite-ui-2.3.md).

### Entrega 3.1 — rascunhos de emissão

Publicada por autorização expressa em 16/10/2026 na produção local, imagem `nfse-plataforma:ui-3.1-20261016`.
O aceite fictício permanece em `http://127.0.0.1:8081/emissao`. Ver [registro da publicação](entrega-ui-3.1.md).
Rascunhos privados por usuário/emitente, salvamento manual, retomada de campos incompletos,
lista paginada, arquivamento/restauração e cópia. Revisão impede sobrescrita entre abas e
há proteção de navegação com alterações pendentes. Encaminhar vincula uma única solicitação;
salvar não reserva número nem insere na fila fiscal.

O schema 0006 foi aplicado em teste e produção, com backup restaurado e contagens preservadas.
A lógica da emissão passou a ser servida
em JavaScript externo, com módulo próprio para persistência. **280 testes Python e 47 JavaScript
aprovados**, lint e esquema conferidos; roteiro em [aceite da UI 3.1](aceite-ui-3.1.md).

### Entrega 3.2 — validação orientada do preenchimento

Publicada por autorização expressa em 16/10/2026 na produção local, imagem `nfse-plataforma:ui-3.2-20261016`.
O ambiente fictício permanece em `http://127.0.0.1:8081/emissao`.
Conferência sem efeitos fiscais, mensagens junto aos campos, resumo com
atalhos para grupos recolhidos, estado de conferência desatualizada e revalidação ao sair
do campo após a primeira tentativa. Rascunhos incompletos continuam permitidos.

**286 testes Python e 63 JavaScript aprovados**; lint, esquema e navegador desktop/móvel
conferidos. Sem migração de banco. Produção na UI 3.2, com backup restaurado e contagens preservadas.
Ver [registro da publicação](entrega-ui-3.2.md) e [roteiro de aceite e limites](aceite-ui-3.2.md). Próxima entrega: revisão consolidada
antes do envio; depois dashboard de pendências e recuperação/alteração de senha.
