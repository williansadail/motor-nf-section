"""Configurações chave/valor em banco (substituem prefs.json e o agendamento
em memória do buscador). Cada chave tem um valor padrão e um validador."""
from typing import Any

from sqlalchemy.orm import Session

from .modelos import Configuracao

PADROES: dict[str, Any] = {
    # sincronização automática da carteira
    "agendamento": {"modo": "intervalo", "intervalo_minutos": 60, "horarios": []},
    # campos padrão de planilha/relatório (None = todos)
    "campos_exportacao": {"campos": None},
    # estado interno do job de sincronização automática
    "sync_auto_estado": {"ultima_execucao": None},
}


def ler(db: Session, chave: str) -> Any:
    reg = db.get(Configuracao, chave)
    if reg is None or reg.valor is None:
        return PADROES.get(chave)
    return reg.valor


def gravar(db: Session, chave: str, valor: Any, *, usuario_id: int | None = None,
           commit: bool = True) -> None:
    reg = db.get(Configuracao, chave)
    if reg is None:
        reg = Configuracao(chave=chave)
        db.add(reg)
    reg.valor = valor
    reg.atualizado_por = usuario_id
    if commit:
        db.commit()
    else:
        db.flush()


def validar_agendamento(cfg: dict) -> str | None:
    """Mensagem de erro ou None se válido (migrado de agenda.py)."""
    modo = cfg.get("modo")
    if modo not in ("desativado", "intervalo", "horarios"):
        return "Modo inválido — use: desativado, intervalo ou horarios"
    if modo == "intervalo":
        try:
            m = int(cfg.get("intervalo_minutos", 0))
        except (TypeError, ValueError):
            return "Intervalo em minutos inválido"
        if m < 5:
            return "Intervalo mínimo é de 5 minutos (respeito ao rate limit do ADN)"
    if modo == "horarios":
        horarios = cfg.get("horarios") or []
        if not horarios:
            return "Informe ao menos um horário (ex.: 08:00)"
        for h in horarios:
            try:
                hh, mm = str(h).strip().split(":")
                if not (0 <= int(hh) <= 23 and 0 <= int(mm) <= 59):
                    raise ValueError
            except (ValueError, AttributeError):
                return f"Horário inválido: '{h}' — use o formato HH:MM"
    return None
