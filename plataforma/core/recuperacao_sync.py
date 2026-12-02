"""Diagnóstico operacional e seleção explícita das falhas de sincronização."""
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..documentos.politica_nfe import serializar_controle
from .documentos_controlados import tipos_controlados
from .identificadores import normalizar_cnpj
from .modelos import CursorFiscal, Empresa, Tarefa
from .tarefas import ATIVAS


def _cnpj_busca(valor) -> str:
    try:
        return normalizar_cnpj(str(valor or ""))
    except ValueError:
        return ""


def diagnostico(erro: str | None) -> dict:
    texto = (erro or "").lower()
    regras = [
        (("656", "consumo indevido"), "Consulta temporariamente bloqueada", "Respeite o intervalo informado pelo serviço antes de tentar novamente."),
        (("certificado vencido",), "Certificado vencido", "Atualize o certificado no cadastro e reative a sincronização."),
        (("sem e-cnpj", "sem certificado"), "Certificado ausente", "Cadastre um e-CNPJ A1 válido para esta empresa."),
        (("sincronização inativa",), "Sincronização pausada", "Revise o cadastro e ative a sincronização quando estiver pronto."),
        (("403 em", "acesso negado"), "Acesso recusado pelo ADN", "Revise o certificado, o CNPJ consultado e as permissões de acesso antes de tentar novamente."),
        (("rate limit", "adn respondeu 429"), "Limite de consultas atingido", "Aguarde antes de tentar novamente para evitar novas recusas do ADN."),
        (("ssl", "mtls", "tls", "cofre"), "Falha de certificado ou conexão segura", "Peça ao administrador para verificar o certificado, o cofre e a conexão segura."),
        (("falha de rede", "timeout", "timed out", "conexão", "connection"), "Falha de conexão", "Verifique a conexão. Se estiver restabelecida, tente novamente somente esta empresa."),
        (("adn respondeu 500", "adn respondeu 502", "adn respondeu 503", "adn respondeu 504"), "ADN temporariamente indisponível", "Aguarde a normalização do serviço antes de tentar novamente."),
    ]
    for termos, titulo, orientacao in regras:
        if any(t in texto for t in termos):
            return {"titulo": titulo, "orientacao": orientacao}
    return {"titulo": "Falha a verificar", "orientacao": "Consulte a mensagem técnica e revise a causa antes de tentar novamente."}


def falhas(t: Tarefa) -> list[dict]:
    if t.tipo not in {"sync_empresa", "sync_carteira", "sync_selecao"} or t.status in (*ATIVAS, "cancelada"):
        return []
    resultado = t.resultado or {}
    if t.tipo == "sync_empresa":
        if t.status != "erro" and not t.erro and resultado.get("sucesso", resultado.get("ok")) is not False:
            return []
        itens = [{**resultado, "empresa_id": (t.parametros or {}).get("empresa_id"), "erro": t.erro or resultado.get("erro")}]
    else:
        itens = resultado.get("empresas") or []
    return [r for r in itens if isinstance(r, dict) and r.get("cancelado") is not True
            and r.get("erro") != "Cancelado pelo usuário"
            and (t.tipo == "sync_empresa" or r.get("sucesso", r.get("ok")) is False)]


def plano(db: Session, t: Tarefa, empresa_escopo: int | None = None) -> dict:
    """Nunca deduz identidade pelo nome. O CNPJ exato cobre históricos antigos."""
    itens = falhas(t)
    ids = {r["empresa_id"] for r in itens if type(r.get("empresa_id")) is int}
    cnpjs = {_cnpj_busca(r.get("cnpj")) for r in itens if not r.get("empresa_id")}
    empresas = list(db.scalars(select(Empresa).options(selectinload(Empresa.certificado)).where(
        Empresa.id.in_(ids) | Empresa.cnpj.in_({c for c in cnpjs if len(c) == 14})))) if itens else []
    por_id, por_cnpj = {e.id: e for e in empresas}, {e.cnpj: e for e in empresas}
    saida, vistos = [], set()
    for r in itens:
        e = por_id.get(r.get("empresa_id")) if r.get("empresa_id") else por_cnpj.get(_cnpj_busca(r.get("cnpj")))
        if empresa_escopo is not None and (e is None or e.id != empresa_escopo):
            continue
        chave = e.id if e else (r.get("empresa_id"), r.get("cnpj"), r.get("empresa"))
        if chave in vistos:
            continue
        vistos.add(chave)
        bloqueio = ""
        documentos_repetir = None
        documentos_aguardando = []
        if isinstance(r.get("documentos"), list):
            documentos_repetir = sorted({d["familia"] for d in r["documentos"]
                                         if isinstance(d, dict) and d.get("status") == "erro"
                                         and d.get("familia") in {"nfse", "nfe"}})
        if e is None:
            bloqueio = "Empresa não identificada no cadastro. Não é possível repetir por este registro."
        elif not e.ativo:
            bloqueio = "Empresa inativa. Revise o cadastro."
        elif not e.sincronizacao_ativa:
            bloqueio = "Sincronização pausada. Revise o cadastro."
        elif e.certificado is None:
            bloqueio = "Certificado ausente. Atualize o cadastro."
        elif e.certificado.validade < date.today():
            bloqueio = "Certificado vencido. Atualize o cadastro."
        if not bloqueio and documentos_repetir is not None:
            habilitadas = tipos_controlados(db, e.id)
            documentos_repetir = [f for f in documentos_repetir if f in habilitadas]
            if not documentos_repetir:
                bloqueio = "As famílias com falha estão desabilitadas no cadastro."
            elif "nfe" in documentos_repetir:
                cursor = db.scalar(select(CursorFiscal).where(
                    CursorFiscal.empresa_id == e.id, CursorFiscal.fonte == "sefaz_nfe",
                    CursorFiscal.ambiente == "producao", CursorFiscal.documento_consultado == e.cnpj))
                controle = serializar_controle(cursor, e)
                if not controle["pode_consultar"]:
                    documentos_repetir.remove("nfe")
                    documentos_aguardando = ["nfe"]
                    if not documentos_repetir:
                        bloqueio = (controle["mensagem"] if controle["estado"] == "revisao" else
                                    "A NF-e está aguardando o intervalo obrigatório de consulta.")
        saida.append({"empresa_id": e.id if e else None, "empresa": e.razao_social if e else r.get("empresa") or "Empresa não identificada",
                      "cnpj": e.cnpj if e else r.get("cnpj"), "diagnostico": diagnostico(r.get("erro")),
                      "erro": r.get("erro"), "bloqueio": bloqueio, "elegivel": not bloqueio})
        if documentos_repetir is not None:
            saida[-1]["documentos_repetir"] = documentos_repetir
            saida[-1]["documentos_aguardando"] = documentos_aguardando
    tentativas = list(db.scalars(select(Tarefa).where(Tarefa.parametros["origem_tarefa_id"].as_integer() == t.id).order_by(Tarefa.id)))
    visiveis = [a for a in tentativas if empresa_escopo is None or empresa_escopo in (a.parametros or {}).get("empresa_ids", [])]
    por_empresa = {eid:a.id for a in visiveis for eid in a.parametros.get("empresa_ids", [])}
    for item in saida:
        if "documentos_repetir" in item:
            anteriores = [a for a in visiveis if item["empresa_id"] in a.parametros.get("empresa_ids", [])]
            tentadas = set()
            for anterior in anteriores:
                mapa = anterior.parametros.get("familias_por_empresa")
                if mapa is None:
                    tentadas.update({"nfse", "nfe"})
                else:
                    tentadas.update(mapa.get(str(item["empresa_id"]), []))
            item["documentos_repetir"] = [f for f in item["documentos_repetir"] if f not in tentadas]
            item["tentativa_id"] = None
            if not item["documentos_repetir"] and anteriores:
                item["tentativa_id"] = anteriores[-1].id
                item["elegivel"] = False
                item["bloqueio"] = ("A NF-e está aguardando o intervalo obrigatório de consulta."
                                    if item.get("documentos_aguardando") else
                                    f"Nova tentativa #{anteriores[-1].id} registrada para as famílias com falha.")
            continue
        item["tentativa_id"] = por_empresa.get(item["empresa_id"])
        if item["tentativa_id"]:
            item["elegivel"] = False
            item["bloqueio"] = f"Nova tentativa #{item['tentativa_id']} registrada. Consulte o resultado dela."
    return {"empresas": saida, "tentativa_id": visiveis[-1].id if visiveis else None}
