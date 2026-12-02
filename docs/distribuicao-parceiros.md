# Distribuição para escritórios contábeis parceiros

## Decisão

Cada parceiro roda a própria instância, numa VPS própria — banco, cofre (master key) e domínio
isolados por natureza, sem multi-tenant numa instância só. Marca única (Section Digital, sem
white-label). Você atualiza remotamente; o parceiro nunca mexe em código nem em compose. Todas
as instâncias rodam a mesma imagem versionada, nunca um build ad hoc feito na hora naquele host.

Fora do escopo por ora (ver `docs/arquitetura-checklist.md` para quando crescer): multi-tenant
numa instância só, white-label por parceiro, autoatualização sem controle.

## Peças

- **CI** (`.github/workflows/ci.yml`): em todo push, `ruff` + `pytest` + `alembic check`. Em toda
  tag `vX.Y.Z`, publica `ghcr.io/<sua-conta>/nfse-plataforma:vX.Y.Z` (privada, no GitHub
  Container Registry).
- **`CHANGELOG.md`**: uma linha por versão publicada.
- **`deploy/`**: o pacote que vai para a VPS do parceiro — só compose, Caddyfile e os três
  scripts abaixo. Nunca o repositório inteiro.
- **`scripts/frota.sh`**: roda no seu computador, gerencia todas as instâncias por SSH.

## Publicar uma versão nova

1. Testar e revisar normalmente; dar merge na branch principal (CI roda testes a cada push).
2. Atualizar `CHANGELOG.md` com o que mudou.
3. `git tag vX.Y.Z && git push --tags` — a CI publica a imagem em GHCR automaticamente.
4. Aplicar primeiro na sua própria instância: `./scripts/frota.sh atualizar vX.Y.Z <apelido-da-sua-vps>`.
   Validar por alguns dias antes de aplicar a parceiros.
5. Aplicar a 1–2 parceiros piloto, validar, só então ao restante — `frota.sh atualizar vX.Y.Z`
   sem apelido pergunta confirmação um a um; nunca aplica em lote sem essa confirmação.

## Colocar um parceiro novo no ar

1. Provisionar uma VPS Ubuntu nova para ele (isolada — nunca reaproveitar a de outro parceiro) e
   apontar o subdomínio/domínio dele para o IP.
2. Criar um `Host` para essa VPS no seu `~/.ssh/config` (chave SSH, sem senha).
3. Copiar o pacote de instalação: `scp -r deploy usuario@vps:~/nfse` (não clonar o repositório —
   `deploy/` não tem código-fonte).
4. Na VPS: `cd ~/nfse && ./instalar.sh` — pergunta domínio, e-mail/nome do admin, a conta do
   GitHub dona da imagem, um token com `read:packages` (crie um em
   github.com/settings/tokens, classic, só esse escopo) e a tag a instalar. Gera senhas e a
   master key do cofre sozinho; imprime a senha do admin uma vez só.
5. Adicionar uma linha em `deploy/parceiros.txt` (gitignorado, não faz parte do repositório):
   `apelido-do-ssh-config ~/nfse`.
6. `./scripts/frota.sh status apelido` para confirmar que está saudável.
7. Agendar `./backup.sh` num cron diário na VPS dele (`deploy/LEIA-ME.md` tem o comando).

## Token do GitHub Container Registry

A imagem é privada — cada VPS precisa de `docker login ghcr.io` para baixar. Use um token
classic (github.com/settings/tokens) só com o escopo `read:packages`, um por parceiro (para
poder revogar individualmente se uma VPS for comprometida, sem afetar as outras). Depois do
primeiro `docker login` feito pelo `instalar.sh`, a VPS fica autenticada — só é preciso repetir
se o token expirar ou for revogado (`deploy/LEIA-ME.md` tem o comando).

No primeiro `git push --tags`, confira em GitHub → seu perfil → Packages → o pacote
`nfse-plataforma` → Package settings, que a visibilidade está **Private** e ligada a este
repositório — o GITHUB_TOKEN da Action publica automaticamente, mas vale conferir uma vez.

## Parceiro de teste (não comercial)

O primeiro uso desta esteira é um parceiro que só está ajudando a testar, sem cobrança. Ele passa
pelo mesmo processo (VPS própria, `instalar.sh`, `frota.sh`) — assim o teste já valida o processo
real. A única diferença: `docs/termo-de-uso-rascunho.md` não é pré-requisito para ele; passa a
ser obrigatório a partir do primeiro parceiro pagante.
