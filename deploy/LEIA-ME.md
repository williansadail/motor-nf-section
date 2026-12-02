# Operar esta instância

Três comandos, rodados nesta pasta (na VPS, via SSH):

- `./instalar.sh` — só na primeira vez, numa VPS nova. Pergunta domínio, e-mail do admin e a
  versão a instalar; gera senhas e a chave do cofre sozinho.
- `./atualizar.sh [tag]` — aplica uma nova versão (ex.: `./atualizar.sh v0.2.0`). Sem argumento,
  reaplica a versão já gravada em `.env` (útil depois de reiniciar a VPS).
- `./backup.sh` — dump do banco + volume de dados em `backups/AAAAMMDD-HHMM/`, com checksums.
  Agende num cron diário: `crontab -e` → `0 3 * * * cd $(pwd) && ./backup.sh >> backup.log 2>&1`.

Outros comandos úteis:

```bash
docker compose --env-file .env -f compose.yml logs -f api         # acompanhar a aplicação
docker compose --env-file .env -f compose.yml exec api python -m scripts.doctor   # certificado/ADN por empresa
```

Se `./atualizar.sh` falhar com erro de autenticação ao baixar a imagem, refaça o login no
GitHub Container Registry:

```bash
echo SEU_TOKEN | docker login ghcr.io -u SEU_USUARIO --password-stdin
```

Não edite `compose.yml` nem `Caddyfile` aqui — eles vêm da esteira publicada; mudanças locais se
perdem na próxima atualização. Ajustes de configuração vão em `.env`.

Guarde uma cópia de `secrets/nfse_master_key` fora desta VPS assim que instalar: sem ela, os
certificados guardados no cofre não podem ser lidos de volta, mesmo com o banco restaurado.
