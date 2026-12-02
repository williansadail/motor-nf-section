#!/usr/bin/env bash
# Gerencia as instâncias (a sua e a de cada parceiro) do seu computador, por SSH — sem entrar
# em cada VPS manualmente. Lê deploy/parceiros.txt (gitignorado, um por linha):
#   apelido [caminho-remoto]
# "apelido" é um Host do seu ~/.ssh/config (acesso só por chave SSH, sem senha nova para
# gerenciar). caminho-remoto é onde deploy/ foi copiado naquela VPS; padrão: ~/nfse
#
#   ./scripts/frota.sh status [apelido]
#   ./scripts/frota.sh atualizar <tag> [apelido]     # sem apelido, confirma um a um
#   ./scripts/frota.sh backup [apelido]
set -euo pipefail
cd "$(dirname "$0")/.."
LISTA="deploy/parceiros.txt"
[ -f "$LISTA" ] || { echo "não achei $LISTA — crie com uma linha por instância (apelido do ~/.ssh/config)" >&2; exit 1; }

linhas() {
  grep -vE '^[[:space:]]*(#|$)' "$LISTA"
}

alvos() {
  # imprime "apelido caminho" — filtrado por $1 se dado, senão todos
  local filtro="${1:-}" achou=""
  while read -r apelido caminho; do
    if [ -z "$filtro" ] || [ "$apelido" = "$filtro" ]; then
      echo "$apelido ${caminho:-~/nfse}"
      achou=1
    fi
  done < <(linhas)
  if [ -n "$filtro" ] && [ -z "$achou" ]; then
    echo "'$filtro' não está em $LISTA" >&2
    return 1
  fi
}

cmd_status() {
  while read -r apelido caminho; do
    echo "== $apelido"
    ssh "$apelido" "cd '$caminho' && grep '^NFSE_IMAGE_TAG=' .env && \
      docker compose --env-file .env -f compose.yml ps --format 'table {{.Name}}\t{{.Status}}' && \
      docker compose --env-file .env -f compose.yml exec -T api python -m scripts.doctor" \
      || echo "   [FALHOU] não respondeu"
  done < <(alvos "${1:-}")
}

cmd_atualizar() {
  local tag="${1:?informe a tag, ex.: v0.2.0}"
  local filtro="${2:-}"
  local lista=() apelido caminho ok
  mapfile -t lista < <(alvos "$filtro")
  for linha in "${lista[@]}"; do
    read -r apelido caminho <<< "$linha"
    read -rp "Atualizar $apelido para $tag? [s/N] " ok       # lê do terminal, não da lista acima
    if [ "$ok" != "s" ]; then echo "   pulado"; continue; fi
    ssh "$apelido" "cd '$caminho' && ./atualizar.sh '$tag'"
  done
}

cmd_backup() {
  while read -r apelido caminho; do
    echo "== $apelido"
    ssh "$apelido" "cd '$caminho' && ./backup.sh"
  done < <(alvos "${1:-}")
}

case "${1:-}" in
  status)    shift; cmd_status "${1:-}";;
  atualizar) shift; cmd_atualizar "${1:-}" "${2:-}";;
  backup)    shift; cmd_backup "${1:-}";;
  *) echo "uso: $0 {status|atualizar <tag> [apelido]|backup} [apelido]" >&2; exit 1;;
esac
