"""Sincronização das famílias selecionadas no cadastro, com resultados independentes."""
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..buscador import coletor
from ..core import tarefas
from ..core.documentos_controlados import tipos_controlados, validar_tipos
from ..core.modelos import Empresa, Tarefa

ROTULOS = {"nfse": "NFS-e", "nfe": "NF-e"}


def _documento(familia: str, status: str, erro: str | None = None, **campos) -> dict:
    return {"familia": familia, "rotulo": ROTULOS[familia], "status": status,
            "sucesso": status not in {"erro", "cancelada"}, "novas": 0, "eventos": 0,
            "resumos": 0, "erro": erro, "proxima_consulta_em": None, **campos}


def _nfse(db: Session, empresa: Empresa, tarefa: Tarefa | None) -> dict:
    reg = coletor.sincronizar_empresa(db, empresa, tarefa)
    status = "concluida" if reg.sucesso else (
        "cancelada" if reg.erro == "Cancelado pelo usuário" else "erro")
    return _documento("nfse", status, reg.erro, novas=reg.notas_novas or 0,
                      eventos=reg.eventos or 0)


def _nfe(db: Session, empresa: Empresa, tarefa: Tarefa | None) -> dict:
    from .captura_nfe import sincronizar_nfe

    return sincronizar_nfe(db, empresa, tarefa)


def sincronizar_empresa(db: Session, empresa: Empresa, tarefa: Tarefa | None = None, *,
                        familias: list[str] | None = None,
                        executores: dict[str, Callable] | None = None) -> dict:
    habilitadas = tipos_controlados(db, empresa.id)
    if familias is not None:
        selecionadas = validar_tipos(familias)
        habilitadas = [f for f in habilitadas if f in selecionadas]
    documentos = []
    executores = executores if executores is not None else {"nfse": _nfse, "nfe": _nfe}
    bloqueio = "Empresa inativa no cadastro" if not empresa.ativo else (
        "Sincronização inativa no cadastro" if not empresa.sincronizacao_ativa else None)
    for familia in habilitadas:
        if tarefas.cancelamento_solicitado(db, tarefa):
            documentos.append(_documento(familia, "cancelada", "Cancelado pelo usuário"))
            break
        tarefas.atualizar(db, tarefa, empresa=empresa.razao_social, empresa_atual=empresa.razao_social,
                          familia_atual=familia, documento_atual=ROTULOS[familia],
                          fase=f"{empresa.razao_social} · {ROTULOS[familia]}: preparando captura…")
        if bloqueio:
            documentos.append(_documento(familia, "erro", bloqueio))
            continue
        try:
            documentos.append(executores[familia](db, empresa, tarefa))
        except Exception as exc:
            db.rollback()
            documentos.append(_documento(familia, "erro", str(exc)[:1000]))
    falhas = [d for d in documentos if d["status"] == "erro"]
    cancelado = any(d["status"] == "cancelada" for d in documentos)
    aguardando = any(d["status"] == "aguardando" for d in documentos)
    novas = sum(int(d.get("novas") or 0) for d in documentos)
    return {"empresa_id": empresa.id, "empresa": empresa.razao_social, "cnpj": empresa.cnpj,
            "sucesso": not falhas and not cancelado, "novas": novas, "notas_novas": novas,
            "eventos": sum(int(d.get("eventos") or 0) for d in documentos),
            "resumos": sum(int(d.get("resumos") or 0) for d in documentos),
            "falhas": len(falhas), "aguardando": aguardando, "pendencias": bool(falhas) or aguardando,
            "cancelado": cancelado, "documentos": documentos,
            "erro": "; ".join(f"{d['rotulo']}: {d.get('erro') or 'Falha na captura'}" for d in falhas) or (
                "Cancelado pelo usuário" if cancelado else None),
            "status": "cancelada" if cancelado else ("erro" if falhas else (
                "aguardando" if aguardando else ("concluida" if documentos else "desabilitada")))}


def sincronizar_carteira(db: Session, tarefa: Tarefa | None = None, *,
                         empresa_ids: list[int] | None = None,
                         familias_por_empresa: dict[str, list[str]] | None = None,
                         executores: dict[str, Callable] | None = None) -> list[dict]:
    if empresa_ids == []:
        return []
    if familias_por_empresa is not None:
        for valor in familias_por_empresa.values():
            validar_tipos(valor)
    consulta = select(Empresa).where(Empresa.ativo, Empresa.sincronizacao_ativa)
    if empresa_ids is not None:
        consulta = select(Empresa).where(Empresa.id.in_(empresa_ids))
    empresas = list(db.scalars(consulta.order_by(Empresa.razao_social)))
    ausentes = set(empresa_ids or []) - {e.id for e in empresas}
    total = len(empresas) + len(ausentes)
    tarefas.atualizar(db, tarefa, total_empresas=total, fase=f"{total} empresa(s) na fila…")
    resultados = [{"empresa_id": eid, "empresa": f"Empresa #{eid}", "sucesso": False,
                   "novas": 0, "eventos": 0, "resumos": 0, "documentos": [],
                   "erro": "Empresa não encontrada no cadastro"} for eid in sorted(ausentes)]
    for indice, empresa in enumerate(empresas, 1):
        if tarefas.cancelamento_solicitado(db, tarefa):
            break
        tarefas.atualizar(db, tarefa, indice=indice, empresa_atual=empresa.razao_social,
                          fase=f"Sincronizando {indice}/{len(empresas)}: {empresa.razao_social}")
        familias = None if familias_por_empresa is None else familias_por_empresa.get(str(empresa.id), [])
        resultado = sincronizar_empresa(db, empresa, tarefa, familias=familias, executores=executores)
        resultados.append(resultado)
        tarefas.atualizar(db, tarefa, total_novas=sum(r["novas"] for r in resultados),
                          total_resumos=sum(r["resumos"] for r in resultados),
                          falhas=sum(not r["sucesso"] and not r.get("cancelado") for r in resultados),
                          aguardando=sum(bool(r.get("aguardando")) for r in resultados))
    return resultados
