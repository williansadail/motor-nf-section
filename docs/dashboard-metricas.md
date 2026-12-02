# Dashboard — métricas da versão 1.2.0

O painel usa somente o banco local. Abrir ou atualizar a página não agenda captura,
consulta serviços fiscais, altera cursores ou envia documentos. Atualiza a cada 30 segundos;
em falha, conserva a posição anterior e exibe aviso e horário da última atualização.

## Critérios de contagem

- **Mês:** data de emissão da NFS-e no mês corrente em Brasília, somente ambiente de
  produção. Competência não define esse recorte. Quantidades e valores de serviços
  prestados/tomados incluem somente notas atualmente autorizadas. O CNPJ da empresa
  identifica seu papel como prestadora ou tomadora; a origem da nota não interfere.
- **ISSQN informado:** soma do campo de ISSQN das notas emitidas incluídas no período;
  não representa apuração, saldo a recolher ou imposto pago.
- **Canceladas/substituídas:** situação atual das notas emitidas no mês, independentemente
  da data do evento. Seus valores ficam fora dos totais monetários.
- **Fila e erros:** posição atual das solicitações em todos os ambientes. A idade considera
  a criação do pedido mais antigo recebido, na fila ou em processamento. Autorizações de
  hoje e rejeições dos últimos sete dias consideram tentativas em produção; hoje começa
  à meia-noite de Brasília e usa o horário de atualização do estado da emissão.
- **Sincronização NFS-e atrasada:** empresas ativas com NFS-e e sincronização habilitadas
  sem sucesso há mais de 24 horas ou nunca sincronizadas. Ausência da configuração de
  famílias mantém a compatibilidade com NFS-e legada. Uma falha não atualiza o último sucesso.
- **NF-e:** chaves únicas com vínculo e captura processada visíveis, em produção. Completo
  exige `procNFe_` ou `nfeProc_` disponível no próprio escopo; resumos repetidos não duplicam
  a contagem. Eventos isolados e arquivos em quarentena não contam como notas disponíveis.
  Uma chave compartilhada na carteira é contada uma vez; o XML de outra empresa não
  aumenta a completude vista por um usuário restrito.
- **Quarentena:** quantidade de capturas NF-e em produção nesse estado, não chaves únicas.
- **Proteção NF-e:** CNPJs de empresas ativas com captura NF-e habilitada, classificados pelo
  mesmo controle usado no sincronizador. Espera e revisão são grupos exclusivos. O painel
  não antecipa prazos nem permite retomar consultas.
- **Certificados:** empresas ativas, dentro da janela configurada ou vencidos. Empresa sem
  certificado cadastrado tem contagem própria. Nenhuma abertura do cofre é necessária.

Todos os agregados de empresas e documentos e a lista de alertas respeitam `empresa_id`
do usuário do portal. A equipe interna mantém a visão da carteira. O estado de atividade
do worker é operacional; identificadores internos de workers não são enviados ao portal.

## Validação e operação

Validação em PostgreSQL descartável, com dados sintéticos para as métricas e rede interna
sem saída: **429 testes Python e 118 JavaScript aprovados**, além de Ruff. Conferidos no
navegador os valores, estados vazios, atalhos, console e layout desktop/móvel (viewport
390 × 844, sem transbordamento horizontal). Os testes automatizados cobrem escopo,
completude compartilhada, deduplicação, valores decimais, estados da nota e virada do mês/dia.

Sem migração: o schema permanece **0008**. A imagem deve ser identificada pelo commit
Git e manter as dependências de produção já validadas. Antes da troca, fazer backup de
banco, volume e configuração; verificar checksums e restauração em PostgreSQL isolado.
Guardar a identificação da imagem, verificações e backup no registro operacional local,
fora do Git. Não executar suítes automatizadas sobre a base de produção.

Reversão de código para a imagem preservada 1.1.1, conservando todos os dados e proteções:

```powershell
docker compose --env-file .env -f docker/compose.yml -f docker/compose.local.yml -f docker/compose.release.yml -f docker/compose.rollback-1.2.0.yml up -d --no-build --pull never --wait api worker
```

Não remover volumes nem executar downgrade do banco. Para voltar à nova versão, usar
o mesmo comando sem o override de reversão, com a imagem da 1.2.0 fixada na configuração.
