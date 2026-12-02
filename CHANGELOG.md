# Changelog

Uma linha por versão publicada (tag `vX.Y.Z`, ver `docs/distribuicao-parceiros.md`) — para saber
a diferença entre a versão testada na sua instância e a instalada em cada parceiro.

## 1.2.1 — 2026-11-19

- Sincronização NFS-e envia explicitamente o CNPJ cadastrado em `cnpjConsulta` também com certificado próprio, preservando o modo procuração e a identificação de progresso.
- Testes sintéticos verificam o certificado e cursor da empresa, a URL nos dois modos e a preservação do NSU e do erro em rejeição HTTP 400 com lista de erros vazia.
- Sem alteração de dependências ou migração de banco.

## 1.2.0 — 2026-10-22

- Dashboard com valores e quantidades de NFS-e emitidas e recebidas no mês, ISSQN informado e notas canceladas/substituídas, por data de emissão em produção.
- Indicadores de sincronização NFS-e sem sucesso há 24 horas, falhas recentes, solicitações com erro e idade do pedido mais antigo na fila.
- Acervo NF-e com contagem de chaves únicas, XMLs completos, resumos, capturas em quarentena e CNPJs em espera preventiva ou revisão.
- Métricas e alertas de certificados respeitam o acesso por empresa; períodos seguem o horário de Brasília e valores excluem notas canceladas/substituídas e ambientes de teste.
- Atualização automática preserva a última posição em caso de falha e sinaliza dados desatualizados. Atalhos para resolver pendências e apresentação adaptada ao celular.
- Sem migração de banco ou consulta a serviços fiscais pelo dashboard. Schema 0008 preservado e reversão de código para 1.1.1 preparada.

## 1.1.1 — 2026-10-21

- Reserva persistente antes de cada consulta NF-e: quedas não permitem repetição imediata do POST.
- Espera mínima de 65 minutos após esgotamento ou consumo indevido (uma hora normativa e cinco minutos de margem local).
- Espera progressiva e suspensão após consumo indevido recorrente; rejeições de configuração exigem correção antes de nova consulta.
- Histórico de intenções e respostas com código, motivo oficial, NSU solicitado/retornado e horários, sem abrir certificados para diagnóstico.
- Reconciliação auditada com referência oficial e confirmação do operador, sem retroceder NSU nem antecipar consultas; histórico anterior exige conferência.
- HTTP sem redirecionamento automático de POST; respeito a Retry-After e classificação de falhas temporárias e permanentes.
- Interface informa a proteção por CNPJ, preservando consulta local de XMLs e sincronização NFS-e das empresas mistas.
- Migração aditiva 0008 preserva os cursores, bloqueios e documentos existentes.

## 1.1.0 — 2026-10-21

- Seleção de NFS-e e NF-e por CNPJ no cadastro único de emitentes, limitada ao sincronizador.
- Captura NF-e por distribuição DF-e com cursor persistente, originais preservados, quarentena e reprocessamento.
- Consulta e download dos documentos recebidos, distinguindo resumos, XML completo e eventos.
- Resultados e retomada por família, com isolamento de acesso por empresa.
- Leitura automática do certificado com preenchimento do cadastro e retorno visual.
- Consolidação das melhorias já existentes de interface, paginação, logs, rascunhos e conferência de emissão.
- Migração aditiva 0007; cadastros existentes permanecem com NFS-e habilitada.
- Validação anterior à implantação: 391 testes Python, 100 testes de interface e análise estática aprovados.
- CT-e e MDF-e permanecem indisponíveis. Manifestação automática do destinatário não incluída.

## Anterior à primeira versão identificada

- Esteira de CI/publicação de imagem e pacote de instalação (`deploy/`, `scripts/frota.sh`).
