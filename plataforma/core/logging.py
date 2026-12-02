"""Logs estruturados (JSON em stdout) com redação de segredos."""
import logging
import sys

import structlog

_CHAVES_SENSIVEIS = {"senha", "password", "pfx", "master_key", "token", "api_key", "chave_hash"}


def _redigir(_logger, _method, event_dict):
    for k in list(event_dict):
        if k.lower() in _CHAVES_SENSIVEIS:
            event_dict[k] = "***"
    return event_dict


def configurar(nivel: str = "INFO", json: bool = True) -> None:
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=nivel.upper())
    renderer = structlog.processors.JSONRenderer(ensure_ascii=False) if json \
        else structlog.dev.ConsoleRenderer()
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            _redigir,
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(nivel.upper())),
        logger_factory=structlog.PrintLoggerFactory(sys.stdout),
        cache_logger_on_first_use=True,
    )


def get_logger(nome: str):
    return structlog.get_logger(nome)
