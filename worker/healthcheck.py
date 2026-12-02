"""Healthcheck do container: sai com 0 se este worker gravou heartbeat nos
últimos 90 s. Usado pelo Docker (`python -m worker.healthcheck`)."""
import os
import socket
import sys
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from plataforma.core.db import session_scope
from plataforma.core.modelos import WorkerHeartbeat


def main() -> int:
    prefixo = socket.gethostname() + ":"
    limite = datetime.now(UTC) - timedelta(seconds=90)
    with session_scope() as db:
        vivos = db.scalars(select(WorkerHeartbeat).where(
            WorkerHeartbeat.worker_id.like(prefixo + "%"), WorkerHeartbeat.visto_em >= limite)).all()
    if vivos:
        return 0
    print("nenhum heartbeat recente", file=sys.stderr)
    return 1


if __name__ == "__main__":
    os._exit(main())
