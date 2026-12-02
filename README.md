# nfse-plataforma — Section Digital

Emissor multi-empresa de NFS-e no **padrão nacional** (SEFIN Nacional / ADN), com buscador
integrado que mantém o XML de todas as notas — emitidas e recebidas — atualizado em todos os
status (autorizada, cancelada, substituída) para consulta e auditoria.

Sucede os projetos `motor-emissor` (tronco) e `nfse-desenvolvimento` (buscador v0.3), que
ficam congelados como legado.

## Estado

- **F0** — estrutura, parser, catálogo, XSD oficiais, testes com XMLs reais.
- **F1** — Postgres/Alembic, autenticação (argon2 + sessões + CSRF), cofre, mTLS via memfd,
  painel base, Docker Compose, scripts de operação.
- **F2** — buscador com ciclo de vida da nota (eventos antes/depois da nota, substituição),
  coletor NSU sobre `tarefas`, reindex do disco, busca e exportações, sincronização automática,
  telas de notas/eventos/sincronização/configurações.
- **F3** — emissão DPS 1.01: contrato de pedido (`emissor/payload.py`), montagem validada no
  XSD (`fiscal/dps.py`), assinatura XML-DSig sem xmlsec (`fiscal/assinatura.py`), cliente do
  SEFIN (`fiscal/sefin_client.py`), numeração com lock (`emissor/numeracao.py`), fila com
  lease + reconciliação por Id da DPS (`emissor/fila.py`), jobs no worker, rotas `/api/emissao`
  e tela Emissão com prévia da DPS. Nota autorizada entra no buscador como `emissao_propria`.
  Cobre obra (construção civil), dedução por documentos, benefício municipal, PIS/COFINS e
  contato/regime especial do prestador — conferido contra uma NFS-e 1.01 real de BH.
  **← atual — aguardando homologação em produção restrita com e-CNPJ real**
- **F4** — cancelamento (101101) e cancelamento por substituição (105102):
  pedido montado e validado no XSD (`fiscal/evento.py`), assinado sobre `infPedReg`,
  `POST /nfse/{chave}/eventos` no cliente SEFIN, fila com lease e reconciliação
  (`emissor/eventos.py`), job no worker, rotas `/api/eventos-emissao` e botão de
  cancelar e substituir na tela de notas. Cancelamento **homologado em produção** em
  20/09/2026. Substituição implementada, ainda sem uso real.
- **F5** — DANFSe v2.0 conforme a NT 008/2026 (`fiscal/danfse.py`), gerado do XML da nota.
- **IBS/CBS (reforma tributária)** — grupo `IBSCBS` na emissão (`fiscal/ibscbs.py` com as
  tabelas oficiais dos Anexos VI e VII; CST e classe derivados da tributação do ISSQN; `cIndOp`
  sugerido pelo subitem), destinatário distinto, compra governamental (`tpEnteGov`), tipo de
  operação (`tpOper`) com NFS-e referenciadas, imóvel, e o bloco no DANFSe.
- **Conformidade com o Emissor Nacional** (auditoria em `docs/auditoria-emissor-nacional.md`,
  20/09/2026): comércio exterior (`comExt`), NBS com busca (`fiscal/nbs.py`, do Anexo VIII),
  pedido B2B (`xPed`/`xItemPed`), intermediário e destinatário com endereço Brasil/exterior e NIF,
  e as regras condicionais da RN RTC conferidas antes do envio (`fiscal/regras.py`).
- **Tela na ordem do Emissor Nacional** (21/09/2026): informações gerais (IBS/CBS sim/não, compra
  governamental), prestador somente leitura, busca do tomador na base (histórico, notas, cartão
  CNPJ), serviço pré-cadastrado preenchendo cTribNac/cTribMun, tributação municipal com regime
  especial por nota, suspensão de exigibilidade, benefício e estimativa de BC/ISSQN, federal com
  as 34 CST e retenções (IRRF, contribuições sociais, previdenciária), IBS/CBS com a **tabela
  nacional de CST/cClassTrib** (18 CST, 161 classes) e documentos de reembolso/repasse
  (`gReeRepRes`). Tabelas geradas por `scripts/gerar_tabelas_rtc.py` (Anexo VII v1.02, Anexo VI
  v1.04 — NT 009).
- **Cadastro de pessoas** (21/09/2026): tomadores, intermediários, destinatários e fornecedores
  por empresa emitente (`pessoas`, migração 0005), uma linha por CPF/CNPJ ou NIF com vários papéis.
  Alimentado automaticamente ao enfileirar cada emissão (`emissor/pessoas.py`), importável do
  histórico (tarefa `importar_pessoas`) e editável na página Pessoas; seletor `x-pessoa` na emissão
  e primeiro nível da busca de tomador.
- **Endereços** (21/09/2026): CEP primeiro, com autopreenchimento pelo ViaCEP (`x-cep`), e
  município pesquisável pelo nome com a tabela do IBGE (`fiscal/municipios.py`, gerada por
  `scripts/gerar_municipios.py`; diretiva `x-municipio`; rotas `/api/consultas/municipios`). O
  DANFSe passou a imprimir o nome do município dos endereços.
- Próximas: F6 Presumido/Real, F7 dashboard/acabamento,
  F8 API v1, F9 cutover para a VPS.

O plano completo (F0–F9) está no arquivo de planejamento aprovado em 18/09/2026.

## Desenvolvimento (dentro do Docker)

Pré-requisitos: Docker Desktop (backend WSL2) e Git Bash. Não precisa de Python nem venv no
Windows. O repositório é montado em `/app` num container com as dependências (imagem
`nfse-plataforma:dev`, estágio `dev` do `docker/Dockerfile`); a API roda com hot-reload e o
worker reinicia ao salvar qualquer `.py` (ambos com polling, porque bind mount NTFS não
propaga inotify). Projeto Compose `nfse-dev`, independente da stack de uso.

```bash
./scripts/dev.sh up                 # sobe postgres + api + worker; API em http://127.0.0.1:8000
./scripts/dev.sh test [args]        # pytest no container (banco nfse_test, criado no 1º boot do volume)
./scripts/dev.sh lint | fmt         # ruff check [--fix]
./scripts/dev.sh sh                 # bash no container api
./scripts/dev.sh migrate            # alembic upgrade head
./scripts/dev.sh revision "msg"     # alembic revision --autogenerate
./scripts/dev.sh logs [api|worker]  # segue os logs
./scripts/dev.sh psql [banco]       # psql (Postgres também em 127.0.0.1:5433 para DBeaver etc.)
./scripts/dev.sh admin --email .. --nome .. --senha ..
./scripts/dev.sh down | reset-db    # parar / recriar bancos e volume de dados
```

Detalhes: a chave do cofre de dev fica em `docker/dev/master_key` (gerada pelo `up`, não
versionada); `/data` (storage/vault) é um volume próprio; caches de pytest/ruff vão para
`/tmp` dentro do container. Bind mount NTFS → container tem I/O mais lento (import inicial e
pytest levam alguns segundos a mais); se incomodar, clone o repositório dentro do WSL2 e
remova `WATCHFILES_FORCE_POLLING` do `docker/compose.dev.yml`.

**VS Code (Dev Container):** com a extensão *Dev Containers*, "Reopen in Container" usa o
mesmo `docker/compose.dev.yml` (`.devcontainer/devcontainer.json`) com Python, Ruff e pytest
integrados. Não suba `dev.sh up` e o Dev Container ao mesmo tempo (o VS Code deriva outro
nome de projeto e disputa as portas 8000/5433), ou defina a variável de usuário do Windows
`COMPOSE_PROJECT_NAME=nfse-dev` para os dois usarem a mesma stack.

## Estágio 1 — PC de teste (Docker, rede local)

```bash
cp docker/.env.exemplo .env            # preencha PG_PASSWORD e NFSE_DOMINIO=nfse.local
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())" > secrets/nfse_master_key
docker compose --env-file .env -f docker/compose.yml -f docker/compose.local.yml up -d --build
docker compose --env-file .env -f docker/compose.yml -f docker/compose.local.yml exec api     python -m scripts.criar_admin --email admin@section.com.br --nome Admin --senha '...'
# painel: http://localhost:8080  (login → Empresas → certificado → Sincronização)
```

Importar o legado (SQLite + XMLs do buscador antigo):

```bash
docker compose --env-file .env -f docker/compose.yml -f docker/compose.local.yml run --rm     -v "D:/caminho/motor-emissor/data:/legado:ro" api python -m scripts.importar_legado     --sqlite /legado/nfse.db --vault-antigo /legado/vault --storage-origem /legado/storage
# depois: Sincronização → "Reindexar do disco"
```

Migrar para outro host: `scripts/migrar_host.sh` (dump + volume + segredos, com checksums) e
`scripts/restaurar_host.sh <pasta>` no destino. Para ensaiar a restauração no mesmo PC sem
tocar nos volumes de uso: `COMPOSE_PROJECT_NAME=nfse-ensaio ./scripts/restaurar_host.sh <pasta>`.

## Distribuição para escritórios parceiros

Cada parceiro roda a própria instância, numa VPS própria, a partir da imagem versionada
publicada pela esteira de CI — não do código-fonte. Passo a passo de instalação nova,
atualização e gestão de várias instâncias por SSH: `docs/distribuicao-parceiros.md`.

## Emissão (F3) — como funciona

1. Painel (ou API) valida o pedido (`PedidoEmissao`) e as guardas da empresa (emissão habilitada,
   certificado do próprio CNPJ no cofre, município IBGE, serviço autorizado) e insere em
   `solicitacoes_emissao`. "Prévia da DPS" monta e valida no XSD sem numerar nem assinar.
2. O worker reivindica por lease (`FOR UPDATE SKIP LOCKED`), reserva o número em `dps_sequencial`,
   monta a DPS 1.01, assina com o e-CNPJ (chave só em memória), grava a DPS no storage e registra
   a emissão como `enviando` **antes** do POST.
3. `POST /nfse` no SEFIN: 201 → a NFS-e devolvida é indexada pelo buscador e a DPS copiada para
   junto dela; 4xx → `rejeitada` (códigos guardados); rede/5xx → `reconciliando`.
4. A cada 60 s o worker reconcilia emissões paradas: `GET /dps/{id}` diz se a DPS foi processada.
   Nunca se reenvia às cegas; um `erro` confirmado pode ser reprocessado com o mesmo número.
5. `Empresa.emissao_simulada` para em "DPS assinada e gravada" (`storage_homolog/`) sem transmitir.
6. **Duplicar** reaproveita um pedido já enviado: o payload gravado em `solicitacoes_emissao`
   volta na listagem e no detalhe, e `aplicarPedido()` (o inverso de `corpo()`, em
   `templates/emissao.html`) remonta o formulário, inclusive os estados que a tela deriva e
   que não existem no payload — onde está o tomador, se há endereço, obra e em qual modo,
   modo de dedução. Competência e referência externa não se copiam: a nota é nova. Duplicar
   uma solicitação já autorizada pede confirmação, porque gera outra NFS-e com valor fiscal.

## Eventos (F4) — cancelar e substituir

1. O painel valida e **insere** em `pedidos_evento` (`POST /api/eventos-emissao/nfse/{id}/cancelar`).
   As guardas são do servidor: nota autorizada, da empresa, **com a empresa como prestadora**,
   dentro do prazo do município (`parametros_municipio`, supletivo de 730 dias) e com certificado
   do próprio prestador — procuração não registra evento.
2. O worker reivindica por lease, monta o `pedRegEvento`, valida no XSD, assina sobre `infPedReg`,
   grava e registra como `enviando` **antes** do POST.
3. `POST /nfse/{chave}/eventos`: 201 → o evento devolvido passa por `ciclo_vida.registrar_evento`,
   o mesmo caminho do evento que chega do ADN, e é ele que muda a situação da nota; 4xx →
   `rejeitado` com os códigos; rede/5xx → `reconciliando`.
4. A reconciliação pergunta `GET /nfse/{chave}/eventos/{tipo}`. Se o evento existe, adota; se não
   existe, devolve o pedido à fila. Nunca reenvia às cegas.

Dois Ids de tamanhos diferentes, e confundi-los é a armadilha do leiaute: o **pedido** que
enviamos usa `PRE` + chave(50) + tpEvento(6) = **59**; o **evento** que o SEFIN devolve usa
`EVT` + chave(50) + tpEvento(6) + nSeq(3) = **62**. Os códigos de motivo também diferem: o
cancelamento usa um dígito (1, 2, 9) e a substituição usa dois (01–05, 99).

### Substituição, em duas metades

Substituir é emitir a nota nova **e** anular a antiga com o evento 105102 apontando para ela.
São dois documentos, e a ordem é essa: cancelar antes de emitir deixaria a operação sem nota
válida no meio.

As guardas do evento rodam no **enfileiramento da emissão**, não depois — descobrir só na volta
que a original não aceita mais evento deixaria as duas notas válidas ao mesmo tempo. Autorizada a
substituta, `_encadear_substituicao` põe o evento na fila e o resultado da solicitação passa a
carregar `substituicao_pendente` com o id do pedido. Se ainda assim o evento for recusado, o aviso
fica gravado na emissão e visível no painel: duas notas válidas nunca viram silêncio.

Na tela, "Substituir" no detalhe da nota abre a emissão em `/emissao?substituir=<id>`, já
preenchida com o pedido que gerou a original (quando ela saiu daqui) e com a seção de substituição
em destaque.

## DANFSe v2.0 (F5) — conforme a NT 008/2026

`GET /api/nfse/{id}/danfse` devolve o PDF e o guarda ao lado da nota (`<chave>.pdf`). Botões no
detalhe da nota e na tela de Emissão. O desenho (`fiscal/danfse.py`) segue a **Nota Técnica
008/2026 v1.02**, guardada em `docs/oficial/`: grade de 4 colunas nas posições do §2.4.5, fontes e
tamanhos por tipo de elemento, sombreado de 5 %, chave em bloco único, QR de 1,52 cm com a URL da
consulta pública, aviso "NFS-e SEM VALIDADE JURÍDICA" em homologação, marca d'água cinza K35 para
cancelada e substituída, blocos suprimíveis com as frases fixas da norma, e a linha obrigatória de
Totais Aproximados dos Tributos nas informações complementares. Uma página, sempre.

A API central que gerava o DANFSe foi **suspensa em 03/08/2026**; gerar o documento é obrigação do
emissor, e é isso que este módulo faz. As decisões que a norma deixa em aberto (Liberation Sans no
lugar da Arial, nome do município sem tabela do IBGE, reparto da altura livre) estão em
`docs/achados-leiaute.md`.

Duas regras que mudam o que sai no papel:

- **A situação vem do índice, não do XML.** O XML da nota autorizada não muda quando ela é
  cancelada — o evento chega num XML separado. O cache é descartado quando
  `pdf_gerado_em < data_situacao`, e também quando não há registro de quando o arquivo foi gerado.
- **Campo sem dado é traço, não zero** (nota 12). O parser do índice zera o que falta, o que serve
  para buscar e não para imprimir: alíquota, ISSQN apurado e retenções são lidos direto do XML.

## Cadastro da empresa — certificado opcional no cadastro

O e-CNPJ A1 é opcional no formulário (21/09/2026): enviá-lo lê o `.pfx` em memória
(`POST /api/certificados/inspecionar`, nada gravado) e preenche CNPJ, razão social, município e UF
automaticamente; ao salvar, a empresa é criada e o certificado vai ao cofre na mesma ação. Sem
certificado, o CNPJ é digitado à mão (14 dígitos, sem checagem de DV) e a empresa é criada mesmo
assim, com `status_onboarding = "pendente_certificado"` — aparece como "pendente" na lista e não
sincroniza nem emite (`emissor/fila.py::validar_empresa` e `buscador/coletor.py` exigem certificado
próprio válido) até o certificado ser enviado depois, pela edição.

- **Endereço do cartão CNPJ** — CEP, logradouro, número, complemento e bairro em `empresas`
  (migration 0003). "Preencher pelo cartão CNPJ" consulta `minhareceita.org`; digitar o CEP
  consulta o ViaCEP, que devolve também o **código IBGE de 7 dígitos** usado como `cLocEmi`.
  Ambas em `core/consultas.py`, expostas em `/api/consultas/{cnpj,cep}`. São conveniências: a
  fonte fora do ar nunca impede o cadastro manual, e o operador pode sobrescrever tudo.
- **Pré-cadastro de serviços** — `fiscal/servicos_nacionais.py` traz os subitens da LC 116 com a
  redação oficial. Digitando código ou parte do nome, as opções aparecem no campo ao lado para
  seleção e preenchem `cTribNac` e descrição. Os 4 primeiros dígitos são o subitem; os 2 últimos
  são o desdobramento nacional, sugerido como `01` e confirmado pelo operador.
- **Numeração da DPS** — para quem já emitia por outro sistema, `PUT /api/empresas/{id}/numeracao`
  reposiciona `dps_sequencial` para o último número usado. **Só avança**: recuar reemitiria um
  número já usado, que o SEFIN recusa como duplicidade.
- **Inscrição municipal** — fica guardada no cadastro, mas só vai na DPS com `informar_im` ligado
  (padrão desligado). Informar a IM onde o município não tem informações complementares no CNC
  NFS-e é rejeição `E0120` — é o caso de Belo Horizonte.
- **Diagnóstico** — `GET /api/empresas/{id}/diagnostico` confere o cadastro contra o que a emissão
  exige e separa `impede` de `atencao` (certificado, IBGE, regime, serviços, `cTribMun` em BH,
  envio da IM, contato, endereço, ambiente). Só lê: não altera nada e não impede salvar uma
  empresa incompleta.
- **Campos monetários** — a diretiva Alpine `x-moeda` (em `static/js/app.js`) mascara em pt-BR:
  o operador digita só dígitos, os centavos entram pela direita e o modelo recebe `Number`.
  Duas casas por padrão; `x-moeda.<n>` muda a precisão. Campo vazio continua vazio (`null`),
  para não transformar opcional em `0,00` na DPS.

## Painel (design system)

Tokens, componentes e o shell com menu lateral estão em `plataforma/web/static/app.css`; as macros
Jinja (`icone`, `cabecalho_pagina`, `barra_filtros`, `tabela`, `pill`, `vazio`, `painel_detalhe`,
`par`) em `templates/_componentes.html`. O modal de confirmação (`confirmar`, `pedirCampo`) usa
`$root` para achar o `<dialog>`: `$el` aponta para o elemento que disparou o evento — no submit é
o `<form>` — e usá-lo deixava o modal preso aberto depois de confirmar. Fonte Inter (OFL) e ícones Lucide (ISC) ficam vendorizados
em `static/vendor/`; para acrescentar um ícone, baixe o SVG do Lucide e regenere o sprite com
`python -m scripts.montar_sprite <pasta> nome1 nome2…`. Sem CDN, sem build.

Formulários usam `.grid` com **subgrid**: cada `<label>` ocupa três trilhas (rótulo, campo, `.ajuda`),
então campos vizinhos ficam na mesma altura mesmo quando só um tem texto de ajuda; grades de
checkboxes usam `.grid.marcadores`. O menu lateral recolhe para 64px pelo botão da topbar (estado em
`localStorage`, chave `nfse.menu`, aplicado antes da pintura por um script no `<head>`).

## Layout

```
plataforma/
  core/       configuração, banco, autenticação, cofre, auditoria, tarefas (F1)
  fiscal/     leiaute nacional: parser, XSD, DPS, assinatura XML-DSig, clientes SEFIN/ADN
  buscador/   sincronização por NSU, ciclo de vida da nota, busca/exportação
  emissor/    payload (contrato), numeração, fila de emissão + reconciliação (F3)
  api/        rotas do painel (sessão) e API v1 (API key)
  web/        templates Jinja2 + HTMX + Alpine
worker/       processo separado com todos os jobs
tests/        pytest; fixtures com XMLs reais em tests/fixtures/xml
```

Os XSD em `plataforma/fiscal/xsd/` são o pacote oficial
`NFSe-ESQUEMAS_XSD-v1.01-20260209.zip` (gov.br/nfse), sem alterações.
