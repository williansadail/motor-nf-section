"""Tarefas persistentes (substituem o progresso em memória do buscador).

Rotas do painel INSEREM em `tarefas` e devolvem o id; o `worker` reivindica
por `FOR UPDATE SKIP LOCKED`, publica progresso/heartbeat no próprio registro e
o painel faz polling em GET /api/tarefas/{id}. Cancelamento é cooperativo:
o executor consulta `cancelar_solicitado` entre lotes.
"""
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from .modelos import STATUS_TAREFA, TIPOS_TAREFA, Tarefa

ATIVAS = ("pendente", "executando")
EXCLUSIVAS = {"sync_empresa", "sync_carteira", "sync_selecao", "reindex"}


class TarefaEmAndamento(Exception):
    def __init__(self, tarefa: Tarefa):
        self.tarefa = tarefa
        super().__init__(f"Tarefa {tarefa.tipo} #{tarefa.id} já está {tarefa.status}")


def _agora() -> datetime:
    return datetime.now(UTC)


def ativas(db: Session, tipo: str | None = None) -> list[Tarefa]:
    q = select(Tarefa).where(Tarefa.status.in_(ATIVAS)).order_by(Tarefa.id)
    if tipo:
        q = q.where(Tarefa.tipo == tipo)
    return list(db.scalars(q))


def conflitante(db: Session, tipo: str, parametros: dict | None) -> Tarefa | None:
    """Sincronizações e reindex disputam o cursor NSU e o índice: só uma ativa
    por vez entre {sync_empresa da mesma empresa, sync_carteira, reindex}.
    Demais tipos: uma ativa por (tipo, parâmetros)."""
    for t in ativas(db):
        if tipo in EXCLUSIVAS and t.tipo in EXCLUSIVAS:
            if tipo == "sync_empresa" and t.tipo == "sync_empresa":
                if (t.parametros or {}).get("empresa_id") != (parametros or {}).get("empresa_id"):
                    continue
            return t
        if tipo == t.tipo and (t.parametros or {}) == (parametros or {}):
            return t
    return None


def criar(db: Session, tipo: str, parametros: dict | None = None, *,
          criado_por: int | None = None, commit: bool = True) -> Tarefa:
    if tipo not in TIPOS_TAREFA:
        raise ValueError(f"tipo de tarefa desconhecido: {tipo}")
    # Serializa a verificação e a inserção entre API, agendador e réplicas.
    # Lock transacional: o commit/rollback libera inclusive em caso de falha.
    db.execute(text("SELECT pg_advisory_xact_lock(74192, 1)"))
    c = conflitante(db, tipo, parametros)
    if c is not None:
        raise TarefaEmAndamento(c)
    t = Tarefa(tipo=tipo, parametros=parametros or {}, status="pendente",
               progresso={"fase": "Na fila do worker…"}, criado_por=criado_por)
    db.add(t)
    if commit:
        db.commit()
    else:
        db.flush()
    return t


def reivindicar(db: Session, worker_id: str) -> Tarefa | None:
    """Pega a tarefa pendente mais antiga com lock de linha (várias réplicas
    do worker nunca pegam a mesma). Faz commit."""
    row = db.execute(text("""
        UPDATE tarefas SET status = 'executando', worker_id = :w,
               iniciado_em = now(), heartbeat_em = now()
         WHERE id = (SELECT id FROM tarefas WHERE status = 'pendente'
                     ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 1)
     RETURNING id"""), {"w": worker_id}).first()
    db.commit()
    if row is None:
        return None
    return db.get(Tarefa, row[0])


def atualizar(db: Session, tarefa: Tarefa | None, **campos: Any) -> None:
    """Mescla `campos` no progresso JSON e renova o heartbeat. Faz commit
    (o progresso precisa ficar visível para o painel imediatamente)."""
    if tarefa is None:
        return
    prog = dict(tarefa.progresso or {})
    prog.update({k: v for k, v in campos.items() if v is not None})
    prog["atualizado_em"] = _agora().isoformat()
    db.execute(update(Tarefa).where(Tarefa.id == tarefa.id)
               .values(progresso=prog, heartbeat_em=_agora()))
    tarefa.progresso = prog
    db.commit()


def incrementar(db: Session, tarefa: Tarefa | None, campo: str, n: int = 1) -> None:
    if tarefa is None:
        return
    atual = int((tarefa.progresso or {}).get(campo) or 0)
    atualizar(db, tarefa, **{campo: atual + n})


def cancelamento_solicitado(db: Session, tarefa: Tarefa | None) -> bool:
    if tarefa is None:
        return False
    v = db.scalar(select(Tarefa.cancelar_solicitado).where(Tarefa.id == tarefa.id))
    return bool(v)


def solicitar_cancelamento(db: Session, tarefa: Tarefa) -> None:
    prog = dict(tarefa.progresso or {})
    prog["fase"] = "Cancelamento solicitado — para no próximo lote…"
    db.execute(update(Tarefa).where(Tarefa.id == tarefa.id)
               .values(cancelar_solicitado=True, progresso=prog))
    tarefa.cancelar_solicitado, tarefa.progresso = True, prog
    db.commit()


def concluir(db: Session, tarefa: Tarefa, *, resultado: dict | None = None, erro: str | None = None,
             cancelada: bool = False, fase: str | None = None) -> None:
    status = "cancelada" if cancelada else ("erro" if erro else "concluida")
    assert status in STATUS_TAREFA
    prog = dict(tarefa.progresso or {})
    if not erro:
        prog.pop("erro", None)  # O erro da ultima empresa nao representa toda a carteira.
    if not fase and tarefa.tipo in {"sync_empresa", "sync_carteira", "sync_selecao", "doctor"}:
        fase = resumo_resultado(status, resultado, erro, prog)["mensagem"]
    if fase:
        prog["fase"] = fase
    if erro:
        prog["erro"] = erro[:500]
    db.execute(update(Tarefa).where(Tarefa.id == tarefa.id).values(
        status=status, fim_em=_agora(), resultado=resultado, erro=erro, progresso=prog))
    tarefa.status, tarefa.resultado, tarefa.erro, tarefa.progresso = status, resultado, erro, prog
    db.commit()


def resumo_resultado(status: str, resultado: dict | None = None, erro: str | None = None,
                     progresso: dict | None = None) -> dict:
    """Separa o termino da execucao do resultado, inclusive no historico antigo.

    O status persistido continua compativel com os consumidores da API; terminar
    uma carteira nao significa que todas as empresas foram sincronizadas.
    """
    resultado, progresso = resultado or {}, progresso or {}
    empresas = resultado.get("empresas")
    itens = empresas if isinstance(empresas, list) else []
    def interrompida(item: dict) -> bool:
        return item.get("cancelado") is True or item.get("erro") == "Cancelado pelo usuário"

    sucessos = sum(r.get("sucesso", r.get("ok")) is True and not interrompida(r) for r in itens)
    interrompidas = sum(interrompida(r) for r in itens)
    falhas = sum(r.get("sucesso", r.get("ok")) is False and not interrompida(r) for r in itens)
    desconhecidas = len(itens) - sucessos - falhas - interrompidas
    nao_processadas = max(0, int(progresso.get("total_empresas") or 0) - len(itens)) if empresas is not None else 0
    contagem = {"processadas": len(itens), "sucesso": sucessos, "falhas": falhas,
                "interrompidas": interrompidas, "sem_resultado": desconhecidas, "nao_processadas": nao_processadas}
    if status == "pendente":
        codigo, rotulo, classe, mensagem = "pendente", "Na fila", "", "Aguardando processamento."
    elif status == "executando":
        codigo, rotulo, classe = "executando", "Em andamento", "warn"
        mensagem = progresso.get("fase") or "Processamento em andamento."
    elif status == "cancelada":
        codigo, rotulo, classe = "cancelada", "Interrompida", "warn"
        mensagem = "Processamento interrompido. Os dados já obtidos foram preservados."
    elif status == "erro" or erro:
        codigo, rotulo, classe, mensagem = "falha", "Falha", "err", erro or "Falha no processamento."
    elif isinstance(empresas, list):
        if not itens:
            codigo, rotulo, classe, mensagem = "sem_itens", "Sem empresas", "", "Nenhuma empresa foi processada."
        elif desconhecidas:
            codigo, rotulo, classe = "sem_resultado", "Resultado incompleto", "warn"
            mensagem = f"Resultados disponíveis: {len(itens)-desconhecidas} de {len(itens)}."
        elif falhas == len(itens):
            codigo, rotulo, classe = "falha", "Falha", "err"
            mensagem = f"Nenhuma empresa concluída com sucesso. Falhas: {falhas}."
        elif falhas or nao_processadas or interrompidas:
            codigo, rotulo, classe = "parcial", "Com pendências", "warn"
            mensagem = f"Concluídas: {sucessos} · Com falha: {falhas} · Interrompidas: {interrompidas} · Não processadas: {nao_processadas}."
        else:
            codigo, rotulo, classe = "sucesso", "Concluída", "ok"
            mensagem = f"Empresas processadas com sucesso: {sucessos}."
    elif resultado.get("sucesso", resultado.get("ok")) is False or resultado.get("falhas"):
        codigo, rotulo, classe = "falha", "Falha", "err"
        mensagem = resultado.get("erro") or "Processamento encerrado com falha. Consulte os detalhes."
    elif resultado.get("sucesso", resultado.get("ok")) is True:
        codigo, rotulo, classe, mensagem = "sucesso", "Concluída", "ok", "Processamento concluído com sucesso."
    elif progresso.get("fase") == "Falhou" or progresso.get("erro"):
        codigo, rotulo, classe = "sem_resultado", "Resultado incompleto", "warn"
        mensagem = "O histórico contém uma falha sem resultado consolidado. Consulte os detalhes."
    else:
        codigo, rotulo, classe, mensagem = "sucesso", "Concluída", "ok", "Processamento concluído."
    # Novos resultados conservam os campos legados e detalham a execução por família.
    resultados_documentos = itens if isinstance(empresas, list) else [resultado]
    tem_familias = any(isinstance(r.get("documentos"), list) for r in resultados_documentos)
    documentos = [d for r in resultados_documentos for d in (r.get("documentos") or [])
                  if isinstance(d, dict)]
    contagem_documentos = {"processados": len(documentos),
                          "concluidos": sum(d.get("status") == "concluida" for d in documentos),
                          "falhas": sum(d.get("status") == "erro" for d in documentos),
                          "aguardando": sum(d.get("status") == "aguardando" for d in documentos),
                          "interrompidos": sum(d.get("status") == "cancelada" for d in documentos)}
    if tem_familias and status == "concluida" and not erro:
        if not documentos and all(r.get("status") == "desabilitada" for r in resultados_documentos):
            codigo, rotulo, classe = "sem_documentos", "Sem documentos habilitados", ""
            mensagem = "Nenhuma família de documento habilitada nas empresas selecionadas. Revise o cadastro."
        elif contagem_documentos["falhas"] and (contagem_documentos["concluidos"] or contagem_documentos["aguardando"]):
            codigo, rotulo, classe = "parcial", "Com pendências", "warn"
            mensagem = (f"Documentos concluídos: {contagem_documentos['concluidos']} · "
                        f"Com falha: {contagem_documentos['falhas']} · "
                        f"Em espera: {contagem_documentos['aguardando']}.")
        elif contagem_documentos["aguardando"] and codigo != "falha":
            codigo, rotulo, classe = "aguardando", "Em espera", "warn"
            mensagem = (f"Documentos concluídos: {contagem_documentos['concluidos']} · "
                        f"Em espera: {contagem_documentos['aguardando']}. "
                        "A próxima consulta respeitará o intervalo do serviço.")
        elif contagem_documentos["interrompidos"]:
            codigo, rotulo, classe = "cancelada", "Interrompida", "warn"
            mensagem = "Captura interrompida. Os documentos já recebidos foram preservados."
    saida = {"codigo": codigo, "rotulo": rotulo, "classe": classe, "mensagem": mensagem,
             "empresas": contagem}
    if tem_familias:
        saida["documentos"] = contagem_documentos
    return saida


def serializar(t: Tarefa) -> dict:
    return {
        "id": t.id, "tipo": t.tipo, "parametros": t.parametros, "status": t.status,
        "ativa": t.status in ATIVAS, "progresso": t.progresso or {},
        "cancelar_solicitado": t.cancelar_solicitado, "worker_id": t.worker_id,
        "criado_em": t.criado_em, "iniciado_em": t.iniciado_em, "fim_em": t.fim_em,
        "heartbeat_em": t.heartbeat_em, "resultado": t.resultado, "erro": t.erro,
        "resumo": resumo_resultado(t.status, t.resultado, t.erro, t.progresso),
    }
