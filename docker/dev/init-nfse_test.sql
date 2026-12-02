-- Executado pelo entrypoint do postgres só na PRIMEIRA inicialização do volume nfse-dev_pgdata.
-- Banco usado pelo pytest (tests/conftest.py lê NFSE_DATABASE_URL_TEST).
-- Se o volume já existir sem ele: ./scripts/dev.sh reset-db
CREATE DATABASE nfse_test OWNER nfse;
