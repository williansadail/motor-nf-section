"""Proteção persistente da distribuição NF-e, inclusive após quedas do worker.

NT 2014.002, seções 3.11.4.1/2: esperar uma hora ao esgotar a distribuição
ou receber 656. A margem adicional é política local, não prazo da SEFAZ.
Não existe atalho para ignorar a pausa nem reset automático de NSU.
"""
import hashlib
import json
from datetime import UTC, datetime, timedelta

from plataforma.core.config import get_settings


def agora():
    return datetime.now(UTC)


def utc(valor):
    return valor.replace(tzinfo=UTC) if valor and valor.tzinfo is None else valor


def pausa(falhas=1):
    # Uma hora é o mínimo normativo; cinco minutos adicionais evitam a borda.
    return timedelta(hours=min(24, 2 ** min(max(int(falhas) - 1, 0), 5)), minutes=5)


def configuracao(empresa):
    cert = empresa.certificado
    valores = [empresa.cnpj, empresa.uf, getattr(get_settings(), "nfe_url_producao", ""),
               cert.vault_ref if cert else None,
               str(cert.validade) if cert else None]
    return hashlib.sha256(json.dumps(valores).encode()).hexdigest()


def prazo(cursor):
    if cursor is None:
        return None
    data = utc(cursor.proxima_consulta_em)
    if cursor.ultimo_codigo in {"137", "656"} and cursor.ultima_consulta_em:
        minimo = utc(cursor.ultima_consulta_em) + pausa()
        data = max(data, minimo) if data else minimo
    return data


def serializar_controle(cursor, empresa=None):
    if cursor is None:
        return {"estado": "liberada", "pode_consultar": True, "mensagem": "",
                "proxima_consulta_em": None, "codigo_retorno": None,
                "sequencia_externa": False, "reconciliacao_disponivel": False,
                "retomada_disponivel": False}
    controle = cursor.controle_consulta or {}
    corrigida = (empresa is not None and controle.get("revisao_motivo") == "configuracao"
                 and controle.get("configuracao_hash") != configuracao(empresa))
    revisao = controle.get("estado") == "revisao" and not corrigida
    proxima = prazo(cursor)
    esperando = bool(proxima and proxima > agora())
    incerta = controle.get("estado") == "incerta"
    mensagem = controle.get("mensagem") or cursor.ultimo_erro or ""
    if esperando and not mensagem:
        mensagem = "A distribuição NF-e está em espera preventiva. Nenhuma nova consulta será enviada antes do horário indicado."
    if incerta:
        mensagem = "O resultado da última consulta não foi confirmado. A espera preventiva protege contra repetição após interrupção."
    if not revisao and not esperando:
        mensagem = controle.get("aviso_historico") or "Consulta NF-e liberada pelo controle local."
    return {"estado": "revisao" if revisao else "aguardando" if esperando else "liberada",
            "pode_consultar": not revisao and not esperando, "mensagem": mensagem,
            "proxima_consulta_em": proxima.isoformat() if proxima else None,
            "codigo_retorno": cursor.ultimo_codigo,
            "sequencia_externa": bool(controle.get("sequencia_externa")),
            "reconciliacao_disponivel": (revisao and controle.get("revisao_motivo") == "sequencia_divergente"
                                         and type(controle.get("nsu_informado_sefaz")) is int
                                         and controle["nsu_informado_sefaz"] > cursor.ultimo_nsu),
            "retomada_disponivel": (revisao and not esperando
                                     and controle.get("revisao_motivo") == "consumo_recorrente"),
            "aviso_historico": controle.get("aviso_historico"),
            "retorno_sefaz": controle.get("retorno_sefaz")}


def revisar_configuracao(cursor, empresa):
    controle = dict(cursor.controle_consulta or {})
    if controle.get("revisao_motivo") == "configuracao" and controle.get("configuracao_hash") != configuracao(empresa):
        controle.update(estado="aguardando", revisao_motivo=None,
                        mensagem="Configuração alterada. A próxima consulta continuará respeitando o intervalo de proteção.")
        cursor.controle_consulta = controle


def reservar(db, cursor, empresa):
    """Commit ANTES do POST; um SIGKILL não deixa o CNPJ elegível imediatamente."""
    from plataforma.core.modelos import ConsultaFiscal

    inicio = agora()
    controle = dict(cursor.controle_consulta or {})
    if cursor.ultimo_codigo == "656" and not controle.get("consumos_consecutivos"):
        controle["consumos_consecutivos"] = 1
    controle.update(estado="incerta", configuracao_hash=configuracao(empresa),
                    mensagem="Consulta reservada; aguardando confirmação do retorno.")
    cursor.controle_consulta = controle
    cursor.proxima_consulta_em = inicio + pausa()
    cursor.ultima_consulta_em = inicio
    cursor.ultimo_codigo = "em_envio"
    registro = ConsultaFiscal(cursor_id=cursor.id, nsu_solicitado=cursor.ultimo_nsu,
                             iniciado_em=inicio, estado="iniciada")
    db.add(registro)
    db.commit()
    return registro


def registrar_resposta(cursor, registro, lote):
    fim = agora()
    registro.respondido_em, registro.estado = fim, "recebida"
    registro.codigo_retorno, registro.motivo = lote.codigo, lote.motivo[:500]
    registro.nsu_retornado = lote.ultimo_nsu if lote.ultimo_nsu_presente else None
    registro.max_nsu_retornado = lote.max_nsu if lote.max_nsu_presente else None
    cursor.ultima_consulta_em, cursor.ultimo_codigo = fim, lote.codigo
    controle = dict(cursor.controle_consulta or {})
    controle["retorno_sefaz"] = lote.motivo[:500]
    if lote.codigo in {"137", "138"}:
        controle.update(estado="liberada", mensagem="", falhas_consecutivas=0,
                        consumos_consecutivos=0, revisao_motivo=None)
        cursor.ultimo_erro = None
        cursor.proxima_consulta_em = fim + pausa() if lote.codigo == "137" or lote.ultimo_nsu == lote.max_nsu else None
    elif lote.codigo == "656":
        quantidade = int(controle.get("consumos_consecutivos") or 0) + 1
        controle.update(consumos_consecutivos=quantidade, estado="aguardando",
                        mensagem="SEFAZ informou consumo indevido (656). A consulta ficará em espera, com intervalo maior se o bloqueio se repetir. Não repita consultas em outro sistema durante a pausa.")
        cursor.proxima_consulta_em = fim + pausa(quantidade)
        if lote.ultimo_nsu_presente and lote.ultimo_nsu != cursor.ultimo_nsu:
            controle.update(estado="revisao", revisao_motivo="sequencia_divergente",
                            nsu_informado_sefaz=lote.ultimo_nsu,
                            max_nsu_informado_sefaz=lote.max_nsu if lote.max_nsu_presente else None,
                            sequencia_externa=True,
                            mensagem="A SEFAZ informou consumo indevido (656) e uma posição de consulta diferente da posição local. Confira o histórico e os arquivos existentes antes de reconciliar a continuidade. A divergência também pode ocorrer após uma resposta não confirmada.")
        elif quantidade >= 3:
            controle.update(estado="revisao", revisao_motivo="consumo_recorrente",
                            mensagem="O consumo indevido se repetiu três vezes. As consultas automáticas de NF-e foram suspensas para evitar novos bloqueios. Revise os outros coletores deste CNPJ e a configuração da captura.")
        cursor.ultimo_erro = controle["mensagem"]
    elif lote.codigo in {"108", "109"}:
        quantidade = int(controle.get("falhas_consecutivas") or 0) + 1
        controle.update(estado="aguardando", falhas_consecutivas=quantidade,
                        mensagem=f"Serviço NF-e temporariamente indisponível ({lote.codigo}). A retomada respeitará a espera progressiva.")
        cursor.proxima_consulta_em = fim + pausa(quantidade)
        cursor.ultimo_erro = controle["mensagem"]
    else:
        controle.update(estado="revisao", revisao_motivo="configuracao",
                        mensagem=f"A SEFAZ rejeitou a consulta ({lote.codigo}). Novas consultas estão suspensas até corrigir certificado, CNPJ, UF ou configuração do serviço.")
        cursor.proxima_consulta_em = fim + pausa()
        cursor.ultimo_erro = controle["mensagem"]
    cursor.controle_consulta = controle


def registrar_falha(cursor, empresa, registro, exc):
    controle = dict(cursor.controle_consulta or {})
    quantidade = int(controle.get("falhas_consecutivas") or 0) + 1
    permanente = bool(getattr(exc, "permanente", False))
    fim = agora()
    controle.update(estado="revisao" if permanente else "aguardando",
                    revisao_motivo="configuracao" if permanente else None,
                    configuracao_hash=configuracao(empresa), falhas_consecutivas=quantidade,
                    mensagem=str(exc)[:500])
    cursor.ultimo_codigo, cursor.ultima_consulta_em = "erro_local", fim
    cursor.ultimo_erro = controle["mensagem"]
    datas = [fim + pausa(quantidade)]
    if cursor.proxima_consulta_em:
        datas.append(utc(cursor.proxima_consulta_em))
    if getattr(exc, "retry_after", None):
        datas.append(utc(exc.retry_after))
    cursor.proxima_consulta_em = max(datas)
    cursor.controle_consulta = controle
    if registro is not None:
        registro.respondido_em, registro.estado = fim, "falha"
        registro.codigo_retorno, registro.motivo = "erro_local", str(exc)[:500]
        registro.http_status = getattr(exc, "http_status", None)
