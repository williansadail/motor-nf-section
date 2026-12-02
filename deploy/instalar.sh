#!/usr/bin/env bash
# Instalador de um comando: primeira instalação numa VPS Ubuntu nova e limpa.
# Copie esta pasta (deploy/) inteira para a VPS (scp -r deploy usuario@vps:~/nfse) e rode,
# na própria VPS, dentro dela:
#   ./instalar.sh
# Ou sem prompts, com flags:
#   ./instalar.sh --dominio parceiro.exemplo.com.br --admin-email admin@parceiro.com.br \
#       --admin-nome "Nome Sobrenome" --github-usuario SEU_USUARIO --ghcr-token ghp_xxx \
#       --imagem-tag v0.1.0
set -euo pipefail
cd "$(dirname "$0")"

pedir() {
  local var="$1" prompt="$2" val
  eval "val=\${$var:-}"
  [ -n "$val" ] && return 0
  read -rp "$prompt: " val
  eval "$var=\$val"
}

DOMINIO="${DOMINIO:-}"
ADMIN_EMAIL="${ADMIN_EMAIL:-}"
ADMIN_NOME="${ADMIN_NOME:-}"
GITHUB_USUARIO="${GITHUB_USUARIO:-}"
GHCR_TOKEN="${GHCR_TOKEN:-}"
IMAGEM_TAG="${IMAGEM_TAG:-}"

while [ $# -gt 0 ]; do
  case "$1" in
    --dominio) DOMINIO="$2"; shift 2;;
    --admin-email) ADMIN_EMAIL="$2"; shift 2;;
    --admin-nome) ADMIN_NOME="$2"; shift 2;;
    --github-usuario) GITHUB_USUARIO="$2"; shift 2;;
    --ghcr-token) GHCR_TOKEN="$2"; shift 2;;
    --imagem-tag) IMAGEM_TAG="$2"; shift 2;;
    *) echo "flag desconhecida: $1" >&2; exit 1;;
  esac
done

pedir DOMINIO "Domínio desta instância (ex.: parceiro.secaodigital.com.br — já apontado para este IP)"
pedir ADMIN_EMAIL "E-mail do primeiro admin"
pedir ADMIN_NOME "Nome do primeiro admin"
pedir GITHUB_USUARIO "Usuário/organização do GitHub dona da imagem (ghcr.io/<isto>/nfse-plataforma)"
pedir GHCR_TOKEN "Token do GitHub (classic, escopo read:packages) para baixar a imagem privada"
pedir IMAGEM_TAG "Versão a instalar (tag, ex.: v0.1.0 — ver CHANGELOG.md no repositório)"

echo ">> Docker"
if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com | sh
fi

echo ">> login no GitHub Container Registry"
echo "$GHCR_TOKEN" | docker login ghcr.io -u "$GITHUB_USUARIO" --password-stdin

if [ -f .env ]; then
  echo ">> .env já existe, mantendo (apague-o antes se quiser recriar do zero)"
else
  PG_PASSWORD="$(openssl rand -hex 24)"
  cat > .env <<EOF
PG_PASSWORD=$PG_PASSWORD
NFSE_DOMINIO=$DOMINIO
NFSE_IMAGE=ghcr.io/$GITHUB_USUARIO/nfse-plataforma
NFSE_IMAGE_TAG=$IMAGEM_TAG
NFSE_SESSAO_HORAS=12
NFSE_LOG_NIVEL=INFO
NFSE_VERSAO_APLICATIVO=SectionEmissor 1.0
NFSE_ALERTA_CERT_DIAS=30
EOF
  echo ">> .env criado"
fi

mkdir -p secrets
if [ -f secrets/nfse_master_key ]; then
  echo ">> secrets/nfse_master_key já existe, mantendo"
else
  openssl rand -base64 32 | tr '+/' '-_' > secrets/nfse_master_key
  echo ">> master key do cofre gerada em secrets/nfse_master_key — inclua no seu backup, sem ela"
  echo "   os certificados guardados no cofre não podem ser lidos de volta"
fi

echo ">> subindo a stack (postgres, api, worker, caddy)"
docker compose --env-file .env -f compose.yml pull
docker compose --env-file .env -f compose.yml up -d --wait

SENHA_ADMIN="$(openssl rand -base64 18 | tr -d '=+/')"
docker compose --env-file .env -f compose.yml exec -T api \
  python -m scripts.criar_admin --email "$ADMIN_EMAIL" --nome "$ADMIN_NOME" --senha "$SENHA_ADMIN"

echo ">> checando /healthz (o certificado TLS pode levar até um minuto na primeira vez)"
ok=""
for _ in $(seq 1 20); do
  if curl -fsS "https://$DOMINIO/healthz" >/dev/null 2>&1; then ok=1; break; fi
  sleep 3
done
if [ -z "$ok" ]; then
  echo ">> aviso: https://$DOMINIO/healthz ainda não respondeu — confira o DNS e"
  echo "   'docker compose --env-file .env -f compose.yml logs caddy'"
fi

cat <<EOF

==========================================================
Instalação concluída.
URL:     https://$DOMINIO
Login:   $ADMIN_EMAIL
Senha:   $SENHA_ADMIN
Versão:  $IMAGEM_TAG
(a senha não fica salva em lugar nenhum além desta tela — troque-a no primeiro login)
==========================================================
EOF
