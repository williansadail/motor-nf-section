"""Reindexação — reconstrói o índice a partir dos XMLs já gravados em disco,
sem tocar o ADN. Varre `storage/` (produção) e `storage_homolog/` (restrita),
processa NOTAS antes de EVENTOS (por pasta), registra DPS em
`documentos_fiscais` e, ao final, aplica eventos pendentes globalmente.

Caso de uso: migração do buscador antigo (só a pasta de XMLs), restauração de
backup do storage, ou banco e disco dessincronizados.
"""
from pathlib import Path

from lxml import etree
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import storage, tarefas
from ..core.logging import get_logger
from ..core.modelos import Empresa, Tarefa
from . import ciclo_vida

log = get_logger("reindex")


def _classificar(arq: Path) -> str:
    nome = arq.name
    if nome.endswith("-dps.xml"):
        return "dps"
    if storage.eh_arquivo_evento(arq):
        return "evento"
    return "nota"


def reindexar(db: Session, tarefa: Tarefa | None = None) -> dict:
    stats = {"arquivos": 0, "notas_novas": 0, "notas_ja_indexadas": 0, "eventos_novos": 0,
             "eventos_ja_registrados": 0, "eventos_aplicados": 0, "dps": 0, "erros": 0,
             "cnpjs_sem_empresa": set()}
    empresas = {e.cnpj: e for e in db.scalars(select(Empresa))}
    cancelado = False

    for ambiente in ("producao", "producao_restrita"):
        raiz = storage.raiz(ambiente)
        arquivos = sorted(raiz.glob("*/*/*/*.xml")) if raiz.exists() else []
        ordem = {"nota": 0, "evento": 1, "dps": 2}
        arquivos.sort(key=lambda a: (a.parent, ordem[_classificar(a)], a.name))
        total = len(arquivos)
        tarefas.atualizar(db, tarefa, fase=f"{total} arquivo(s) em {raiz.name}/", ambiente=ambiente)
        for i, arq in enumerate(arquivos, 1):
            if i % 25 == 0 and tarefas.cancelamento_solicitado(db, tarefa):
                cancelado = True
                break
            stats["arquivos"] += 1
            if i % 25 == 0 or i == total:
                tarefas.atualizar(db, tarefa, fase=f"Conferindo arquivo {i}/{total} ({raiz.name}/)…",
                                  detalhe=arq.relative_to(raiz).as_posix(), lotes=i,
                                  notas_novas=stats["notas_novas"], eventos=stats["eventos_novos"],
                                  erros=stats["erros"])
            cnpj_pasta = arq.relative_to(raiz).parts[0]
            empresa = empresas.get(cnpj_pasta)
            if empresa is None:
                stats["cnpjs_sem_empresa"].add(cnpj_pasta)
                continue
            try:
                xml = arq.read_bytes()
                classe = _classificar(arq)
                if classe == "dps":
                    storage.registrar_documento(db, caminho=arq, conteudo=xml, tipo="dps",
                                                empresa_id=empresa.id, ambiente=ambiente, origem="reindex")
                    stats["dps"] += 1
                    continue
                tipo, _obj, novo = ciclo_vida.processar_documento(
                    db, empresa, xml, origem="reindex", ambiente=ambiente, xml_path=arq)
                if tipo == "nota":
                    stats["notas_novas" if novo else "notas_ja_indexadas"] += 1
                else:
                    stats["eventos_novos" if novo else "eventos_ja_registrados"] += 1
                if (stats["notas_novas"] + stats["eventos_novos"]) % 100 == 0:
                    db.commit()
            except (ciclo_vida.DocumentoInvalido, etree.XMLSyntaxError, ValueError) as e:
                stats["erros"] += 1
                log.warning("reindex.arquivo_invalido", arquivo=str(arq), erro=str(e)[:200])
        db.commit()
        if cancelado:
            break

    stats["eventos_aplicados"] = ciclo_vida.aplicar_eventos_pendentes(db)
    db.commit()
    stats["cnpjs_sem_empresa"] = sorted(stats["cnpjs_sem_empresa"])
    stats["cancelado"] = cancelado

    extra = (" · atenção: pastas de CNPJ sem empresa cadastrada: " + ", ".join(stats["cnpjs_sem_empresa"])
             if stats["cnpjs_sem_empresa"] else "")
    if cancelado:
        fase = (f"Interrompido: {stats['arquivos']} arquivo(s) conferido(s), {stats['notas_novas']} nota(s) "
                f"recuperada(s) até aqui — rode de novo para continuar." + extra)
    else:
        fase = (f"Reindexação concluída: {stats['notas_novas']} nota(s) e {stats['eventos_novos']} evento(s) "
                f"recuperado(s) do disco, {stats['notas_ja_indexadas']} já no índice, "
                f"{stats['erros']} erro(s) de leitura." + extra)
    stats["fase"] = fase
    return stats
