"""Captura persistente NF-e: o cursor só avança depois de preservar o lote.

O advisory lock utiliza conexão PostgreSQL dedicada. Não é liberado pelos
commits de progresso, de lote nem de cursor. Uma queda da conexão libera-o no
servidor; lease persistido é apenas observabilidade, nunca autorização para
ignorar o lock. Cada XML mantém o docZip original, inclusive na quarentena.
"""
import hashlib
import re
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation

from lxml import etree
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import SQLAlchemyError

from plataforma.core import tarefas
from plataforma.core.config import get_settings
from plataforma.core.modelos import CapturaFiscal, CursorFiscal, Dfe, DfeEmpresa, DfeEvento, Empresa
from plataforma.integracoes.nfe import (
    NS,
    FalhaNfe,
    cliente_empresa,
    decodificar_doczip,
    documento_cnpj,
    xml_seguro,
)

from . import politica_nfe as politica

FONTE = "sefaz_nfe"
AMBIENTE = "producao"  # independente do ambiente_emissao da empresa


def _agora():
    return datetime.now(UTC)


@contextmanager
def _lock_fluxo(db, documento, ambiente=AMBIENTE):
    engine = db.get_bind().engine
    if engine.dialect.name != "postgresql":
        raise FalhaNfe("A sincronização NF-e exige PostgreSQL para exclusividade do fluxo.")
    chave = int.from_bytes(hashlib.sha256(f"{FONTE}:{ambiente}:{documento}".encode()).digest()[:8],
                           "big", signed=True)
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conexao:
        adquirido = conexao.scalar(text("SELECT pg_try_advisory_lock(:chave)"), {"chave": chave})
        try:
            yield bool(adquirido)
        finally:
            if adquirido:
                conexao.execute(text("SELECT pg_advisory_unlock(:chave)"), {"chave": chave})


def _txt(no, caminho):
    return no.findtext("/".join(f"{{{NS}}}{p}" for p in caminho.split("/")), default="").strip()


def _chave(valor):
    valor = valor.upper()
    if not re.fullmatch(r"[0-9]{6}[A-Z0-9]{12}[0-9]{26}", valor) or valor[20:22] != "55":
        raise FalhaNfe("Chave de acesso inválida ou documento diferente de NF-e modelo 55.")
    return valor


def _data(valor):
    if not valor:
        return None
    try:
        retorno = datetime.fromisoformat(valor.replace("Z", "+00:00"))
        if retorno.tzinfo is None:
            raise ValueError("fuso ausente")
        return retorno
    except ValueError as exc:
        raise FalhaNfe("Data fiscal inválida ou sem fuso horário.") from exc


def _valor(valor):
    try:
        if not re.fullmatch(r"[0-9]{1,16}(\.[0-9]{1,2})?", valor):
            raise InvalidOperation
        return Decimal(valor)
    except InvalidOperation as exc:
        raise FalhaNfe("Valor total inválido no documento fiscal.") from exc


def _documento(valor):
    if not valor:
        return None
    if re.fullmatch(r"[0-9]{11}", valor):
        return valor
    return documento_cnpj(valor)


def identificar_documento(xml, schema):
    raiz = xml_seguro(xml)
    if etree.QName(raiz).namespace != NS:
        raise FalhaNfe("Namespace fiscal desconhecido.")
    tipo = etree.QName(raiz).localname
    schemas = {
        "resNFe": r"resNFe_v1\.(00|01)\.xsd",
        "nfeProc": r"(procNFe|nfeProc)_v4\.00\.xsd",
        "procNFe": r"(procNFe|nfeProc)_v4\.00\.xsd",
        "resEvento": r"resEvento_v1\.(00|01)\.xsd",
        "procEventoNFe": r"procEventoNFe_v1\.00\.xsd",
    }
    if tipo not in schemas or not re.fullmatch(schemas[tipo], schema or ""):
        raise FalhaNfe("Leiaute ainda não suportado; original preservado para reprocessamento.")
    if tipo in {"resEvento", "procEventoNFe"}:
        evento = raiz if tipo == "resEvento" else raiz.find(f"{{{NS}}}evento/{{{NS}}}infEvento")
        if evento is None:
            raise FalhaNfe("Evento NF-e sem identificação.")
        sequencia = _txt(evento, "nSeqEvento")
        codigo = _txt(evento, "tpEvento")
        if not re.fullmatch(r"[0-9]{6}", codigo) or not re.fullmatch(r"[0-9]{1,2}", sequencia):
            raise FalhaNfe("Identidade de evento NF-e inválida.")
        chave = _chave(_txt(evento, "chNFe"))
        retorno = raiz.find(f"{{{NS}}}retEvento/{{{NS}}}infEvento") if tipo == "procEventoNFe" else raiz
        if retorno is None:
            raise FalhaNfe("Evento NF-e sem retorno de processamento.")
        if any(_txt(no, "tpAmb") not in {"", "1"} for no in (evento, retorno)):
            raise FalhaNfe("Evento recebido fora do ambiente de produção da captura.")
        chave_ret = _txt(retorno, "chNFe")
        tipo_ret, seq_ret = _txt(retorno, "tpEvento"), _txt(retorno, "nSeqEvento")
        if tipo == "procEventoNFe" and not all((chave_ret, tipo_ret, seq_ret)):
            raise FalhaNfe("Protocolo de evento NF-e sem chave, tipo ou sequência obrigatórios.")
        if chave_ret.upper() != chave:
            raise FalhaNfe("Chave do protocolo de evento NF-e divergente.")
        if tipo_ret != codigo or seq_ret != sequencia:
            raise FalhaNfe("Identidade do protocolo de evento NF-e divergente.")
        situacao = _txt(retorno, "cStat")
        return {"categoria": "evento", "chave_acesso": chave, "tipo": codigo,
                "sequencia": int(sequencia), "data_evento": _data(_txt(evento, "dhEvento")),
                "protocolo": _txt(retorno, "nProt") or None,
                "detalhe": {"descricao": _txt(evento, "detEvento/descEvento") or _txt(evento, "xEvento"),
                            "codigo_retorno": situacao or None, "resumo": tipo == "resEvento",
                            "cancelamento": codigo == "110111" and (tipo == "resEvento" or situacao in {"135", "155"})}}
    if tipo == "resNFe":
        chave = _chave(_txt(raiz, "chNFe"))
        return {"categoria": "documento", "chave_acesso": chave, "nivel_informacao": "resumo",
                "numero": str(int(chave[25:34])), "serie": str(int(chave[22:25])),
                "data_emissao": _data(_txt(raiz, "dhEmi")),
                "emitente_documento": _documento(_txt(raiz, "CNPJ") or _txt(raiz, "CPF")),
                "emitente_nome": _txt(raiz, "xNome")[:300] or None,
                "valor_total": _valor(_txt(raiz, "vNF")), "versao_layout": raiz.get("versao"),
                "situacao": {"1": "autorizada", "2": "denegada", "3": "cancelada"}.get(_txt(raiz, "cSitNFe"), "desconhecida")}
    inf = raiz.find(f"{{{NS}}}NFe/{{{NS}}}infNFe")
    protocolo = raiz.find(f"{{{NS}}}protNFe/{{{NS}}}infProt")
    if inf is None or protocolo is None or _txt(inf, "ide/mod") != "55":
        raise FalhaNfe("XML completo sem NF-e modelo 55 e protocolo.")
    chave = _chave(inf.get("Id", "").removeprefix("NFe"))
    if _chave(_txt(protocolo, "chNFe")) != chave:
        raise FalhaNfe("Chave do protocolo NF-e divergente.")
    ambiente = _txt(protocolo, "tpAmb") or _txt(inf, "ide/tpAmb")
    if ambiente != "1":
        raise FalhaNfe("Documento recebido fora do ambiente de produção da captura.")
    if _txt(protocolo, "cStat") not in {"100", "150", "110", "301", "302", "303"}:
        raise FalhaNfe("Protocolo NF-e não representa autorização ou denegação reconhecida.")
    return {"categoria": "documento", "chave_acesso": chave, "nivel_informacao": "completo",
            "numero": _txt(inf, "ide/nNF"), "serie": _txt(inf, "ide/serie"),
            "data_emissao": _data(_txt(inf, "ide/dhEmi")),
            "emitente_documento": _documento(_txt(inf, "emit/CNPJ") or _txt(inf, "emit/CPF")),
            "emitente_nome": _txt(inf, "emit/xNome")[:300] or None,
            "destinatario_documento": _documento(_txt(inf, "dest/CNPJ") or _txt(inf, "dest/CPF")),
            "destinatario_nome": _txt(inf, "dest/xNome")[:300] or None,
            "valor_total": _valor(_txt(inf, "total/ICMSTot/vNF")), "versao_layout": inf.get("versao"),
            "situacao": "autorizada" if _txt(protocolo, "cStat") in {"100", "150"} else "denegada"}


def _vincular(db, dfe, empresa, dados):
    papeis = []
    if dfe.emitente_documento == empresa.cnpj:
        papeis.append("emitente")
    if dfe.destinatario_documento == empresa.cnpj:
        papeis.append("destinatario")
    if not papeis:
        if dados.get("nivel_informacao") == "resumo":
            papeis = ["destinatario"]
        else:
            if db.scalar(select(DfeEmpresa.id).where(DfeEmpresa.dfe_id == dfe.id,
                                                    DfeEmpresa.empresa_id == empresa.id).limit(1)) is not None:
                return
            papeis = ["interessado"]
    if papeis != ["interessado"]:
        for generico in db.scalars(select(DfeEmpresa).where(DfeEmpresa.dfe_id == dfe.id,
                DfeEmpresa.empresa_id == empresa.id, DfeEmpresa.papel == "interessado")):
            db.delete(generico)
    for papel in papeis:
        if db.scalar(select(DfeEmpresa.id).where(DfeEmpresa.dfe_id == dfe.id,
                                               DfeEmpresa.empresa_id == empresa.id, DfeEmpresa.papel == papel)) is None:
            db.add(DfeEmpresa(dfe_id=dfe.id, empresa_id=empresa.id, papel=papel))
    db.flush()


def _aplicar_eventos(db, dfe):
    for evento in db.scalars(select(DfeEvento).where(DfeEvento.familia == "nfe",
            DfeEvento.ambiente == dfe.ambiente, DfeEvento.chave_acesso == dfe.chave_acesso)):
        evento.dfe_id = dfe.id
        db.execute(update(CapturaFiscal).where(CapturaFiscal.evento_id == evento.id)
                   .values(dfe_id=dfe.id))
        empresa_evento = db.get(Empresa, evento.empresa_id)
        if empresa_evento is not None:
            _vincular(db, dfe, empresa_evento, {})
        if (evento.detalhe or {}).get("cancelamento"):
            dfe.situacao = "cancelada"


def _processar_captura(db, captura, empresa):
    if captura.codificacao != "doczip_base64":
        raise FalhaNfe("Codificação da captura NF-e não suportada.")
    if hashlib.sha256(captura.conteudo).hexdigest() != captura.sha256:
        raise FalhaNfe("Integridade da captura NF-e divergente; original preservado para análise.")
    dados = identificar_documento(decodificar_doczip(captura.conteudo), captura.schema)
    categoria = dados.pop("categoria")
    # Empresas diferentes podem receber a mesma nota ao mesmo tempo. Serializa
    # o índice compartilhado sem bloquear a consulta de outros fluxos.
    chave_lock = int.from_bytes(hashlib.sha256(
        f"indice:nfe:{captura.ambiente}:{dados['chave_acesso']}".encode()).digest()[:8], "big", signed=True)
    db.execute(text("SELECT pg_advisory_xact_lock(:chave)"), {"chave": chave_lock})
    dfe = db.scalar(select(Dfe).where(Dfe.familia == "nfe", Dfe.ambiente == captura.ambiente,
                                    Dfe.chave_acesso == dados["chave_acesso"]))
    contagem = {"novas": 0, "resumos": 0, "eventos": 0}
    if categoria == "evento":
        filtro = dict(empresa_id=empresa.id, familia="nfe", ambiente=captura.ambiente,
                      chave_acesso=dados["chave_acesso"], tipo=dados["tipo"], sequencia=dados["sequencia"])
        evento = db.scalar(select(DfeEvento).filter_by(**filtro))
        if evento is None:
            evento = DfeEvento(**filtro)
            db.add(evento)
            contagem["eventos"] = 1
        # XML completo promove resumo, nunca o inverso.
        if not evento.detalhe or not dados["detalhe"]["resumo"]:
            evento.protocolo, evento.data_evento, evento.detalhe = dados["protocolo"], dados["data_evento"], dados["detalhe"]
        evento.dfe_id = dfe.id if dfe else None
        db.flush()
        captura.evento_id = evento.id
        if dfe is not None:
            _vincular(db, dfe, empresa, {})
            _aplicar_eventos(db, dfe)
    else:
        novo = dfe is None
        capturas_anteriores = [] if novo else list(db.scalars(select(CapturaFiscal).where(
            CapturaFiscal.empresa_id == empresa.id, CapturaFiscal.dfe_id == dfe.id,
            CapturaFiscal.schema.in_(["resNFe_v1.00.xsd", "resNFe_v1.01.xsd", "procNFe_v4.00.xsd", "nfeProc_v4.00.xsd"]))))
        completo_anterior = any(c.schema in {"procNFe_v4.00.xsd", "nfeProc_v4.00.xsd"} for c in capturas_anteriores)
        if novo:
            dfe = Dfe(familia="nfe", ambiente=captura.ambiente, chave_acesso=dados["chave_acesso"])
            db.add(dfe)
        if novo or dados["nivel_informacao"] == "completo" or dfe.nivel_informacao != "completo":
            for campo, valor in dados.items():
                if campo == "situacao" and dfe.situacao == "cancelada":
                    continue
                if valor is not None:
                    setattr(dfe, campo, valor)
        # O resumo posterior pode informar cancelamento de um XML completo;
        # preservar o nível de informação não deve esconder essa situação.
        if dados["situacao"] == "cancelada":
            dfe.situacao = "cancelada"
        db.flush()
        _vincular(db, dfe, empresa, dados)
        _aplicar_eventos(db, dfe)
        contagem["novas"] = int(dados["nivel_informacao"] == "completo" and not completo_anterior)
        contagem["resumos"] = int(not capturas_anteriores and dados["nivel_informacao"] == "resumo")
    captura.dfe_id = dfe.id if dfe else None
    captura.status, captura.erro = "processada", None
    return contagem


def reprocessar_capturas_nfe(db, empresa_id, *, incluir_quarentena=False, tarefa=None):
    """Reindexa originais locais sem consultar a SEFAZ. Quarentena é opt-in."""
    empresa = db.get(Empresa, empresa_id)
    if empresa is None:
        raise FalhaNfe("Empresa não encontrada para reprocessar capturas.")
    estados = ["pendente", "quarentena"] if incluir_quarentena else ["pendente"]
    ids = list(db.scalars(select(CapturaFiscal.id).where(CapturaFiscal.empresa_id == empresa_id,
        CapturaFiscal.fonte == FONTE, CapturaFiscal.ambiente == AMBIENTE,
        CapturaFiscal.status.in_(estados)).order_by(CapturaFiscal.nsu, CapturaFiscal.id)))
    totais = {"novas": 0, "resumos": 0, "eventos": 0, "quarentena": 0}
    for captura_id in ids:
        if tarefas.cancelamento_solicitado(db, tarefa):
            break
        captura = db.get(CapturaFiscal, captura_id)
        try:
            with db.begin_nested():
                parcial = _processar_captura(db, captura, empresa)
            for nome, valor in parcial.items():
                totais[nome] += valor
        except (FalhaNfe, SQLAlchemyError, ValueError) as exc:
            captura.status = "quarentena"
            captura.erro = str(exc)[:500] if isinstance(exc, FalhaNfe) else "Falha ao indexar documento; original preservado para reprocessamento."
            totais["quarentena"] += 1
        db.commit()
    return totais


def _preservar_lote(db, empresa_id, lote):
    for item in lote.documentos:
        digest = hashlib.sha256(item.conteudo).hexdigest()
        existente = db.scalar(select(CapturaFiscal).where(CapturaFiscal.empresa_id == empresa_id,
            CapturaFiscal.fonte == FONTE, CapturaFiscal.ambiente == AMBIENTE, CapturaFiscal.nsu == item.nsu))
        if existente is not None:
            if existente.sha256 != digest or existente.schema != item.schema:
                raise FalhaNfe("Mesmo NSU recebido com conteúdo ou schema divergente; cursor preservado para análise.")
            continue
        db.add(CapturaFiscal(empresa_id=empresa_id, fonte=FONTE, familia="nfe", ambiente=AMBIENTE,
                            nsu=item.nsu, schema=item.schema, sha256=digest, conteudo=item.conteudo,
                            codificacao="doczip_base64", status="pendente"))
        db.flush()  # permite detectar duplicidade dentro do próprio lote
    db.commit()  # lote já durável antes do commit separado do cursor


def _resumos_sem_xml(db, empresa_id):
    completos = select(CapturaFiscal.dfe_id).where(CapturaFiscal.empresa_id == empresa_id,
        CapturaFiscal.fonte == FONTE, CapturaFiscal.ambiente == AMBIENTE,
        CapturaFiscal.status == "processada", CapturaFiscal.dfe_id.is_not(None),
        CapturaFiscal.schema.in_(["procNFe_v4.00.xsd", "nfeProc_v4.00.xsd"]))
    pendentes = select(CapturaFiscal.dfe_id).where(CapturaFiscal.empresa_id == empresa_id,
        CapturaFiscal.fonte == FONTE, CapturaFiscal.ambiente == AMBIENTE,
        CapturaFiscal.status == "processada", CapturaFiscal.dfe_id.is_not(None),
        CapturaFiscal.schema.in_(["resNFe_v1.00.xsd", "resNFe_v1.01.xsd"]),
        CapturaFiscal.dfe_id.not_in(completos)).distinct().subquery()
    return db.scalar(select(func.count()).select_from(pendentes))


def sincronizar_nfe(db, empresa, tarefa=None, *, fabrica_cliente=None):
    resultado = {"familia": "nfe", "rotulo": "NF-e", "status": "concluida", "sucesso": True,
                 "novas": 0, "resumos": 0, "eventos": 0, "erro": None, "proxima_consulta_em": None}
    cursor = None
    registro = None
    def finalizar(status=None, erro=None):
        if status:
            resultado["status"] = status
        resultado["erro"] = erro
        resultado["sucesso"] = resultado["status"] not in {"erro", "cancelada"}
        if cursor is not None:
            controle = politica.serializar_controle(cursor)
            proxima = politica.prazo(cursor)
            resultado["proxima_consulta_em"] = proxima.isoformat() if proxima else None
            resultado["controle_nfe"] = controle
            resultado["retorno_sefaz"] = controle.get("retorno_sefaz")
            if not controle["pode_consultar"]:
                resultado["mensagem"] = controle["mensagem"]
            if controle.get("aviso_historico"):
                resultado["aviso_historico"] = controle["aviso_historico"]
            pendentes = _resumos_sem_xml(db, empresa.id)
            if pendentes:
                resultado["resumos_pendentes"] = pendentes
                complemento = "Resumos recebidos aguardam XML completo. Nenhuma manifestação foi enviada."
                resultado["mensagem"] = " ".join(filter(None, [resultado.get("mensagem"), complemento]))
                if resultado["status"] == "concluida":
                    resultado["status"] = "aguardando"
        return resultado
    try:
        documento = documento_cnpj(empresa.cnpj)
        with _lock_fluxo(db, documento) as adquirido:
            if not adquirido:
                return finalizar("aguardando", "A distribuição NF-e deste CNPJ já está sendo consultada.")
            cursor = db.scalar(select(CursorFiscal).filter_by(empresa_id=empresa.id, fonte=FONTE,
                                ambiente=AMBIENTE, documento_consultado=documento)
                               .execution_options(populate_existing=True))
            if cursor is None:
                cursor = CursorFiscal(empresa_id=empresa.id, fonte=FONTE, ambiente=AMBIENTE,
                                      documento_consultado=documento, ultimo_nsu=0, max_nsu=0)
                db.add(cursor)
                db.commit()
            token = uuid.uuid4().hex
            cursor.lease_token, cursor.lease_ate = token, _agora() + timedelta(minutes=5)
            db.commit()
            try:
                totais = reprocessar_capturas_nfe(db, empresa.id, tarefa=tarefa)
                for nome in ("novas", "resumos", "eventos"):
                    resultado[nome] += totais[nome]
                if tarefas.cancelamento_solicitado(db, tarefa):
                    return finalizar("cancelada", "Cancelado pelo usuário.")
                politica.revisar_configuracao(cursor, empresa)
                db.commit()
                protecao = politica.serializar_controle(cursor)
                if not protecao["pode_consultar"]:
                    if protecao["estado"] == "revisao":
                        return finalizar("erro", protecao["mensagem"])
                    estado = "erro" if cursor.ultimo_erro and cursor.ultimo_codigo != "656" else "aguardando"
                    return finalizar(estado, cursor.ultimo_erro)
                limite = max(1, min(100, getattr(get_settings(), "nfe_lotes_por_execucao", 20)))
                with (fabrica_cliente or cliente_empresa)(empresa) as cliente:
                    for _ in range(limite):
                        if tarefas.cancelamento_solicitado(db, tarefa):
                            return finalizar("cancelada", "Cancelado pelo usuário.")
                        tarefas.atualizar(db, tarefa, fase="Consultando distribuição NF-e…", familia_atual="nfe")
                        registro = politica.reservar(db, cursor, empresa)
                        lote = cliente.consultar(cursor.ultimo_nsu)
                        if lote.codigo in {"137", "138"}:
                            if lote.ultimo_nsu < cursor.ultimo_nsu or (lote.codigo == "138" and lote.ultimo_nsu == cursor.ultimo_nsu):
                                raise FalhaNfe("Distribuição NF-e não avançou a sequência esperada; cursor preservado.")
                            _preservar_lote(db, empresa.id, lote)
                            cursor.ultimo_nsu, cursor.max_nsu = lote.ultimo_nsu, lote.max_nsu
                            politica.registrar_resposta(cursor, registro, lote)
                            cursor.lease_ate = _agora() + timedelta(minutes=5)
                            db.commit()
                            totais = reprocessar_capturas_nfe(db, empresa.id, tarefa=tarefa)
                            for nome in ("novas", "resumos", "eventos"):
                                resultado[nome] += totais[nome]
                            if totais["quarentena"]:
                                resultado["quarentena"] = resultado.get("quarentena", 0) + totais["quarentena"]
                            if cursor.proxima_consulta_em:
                                break
                        else:
                            politica.registrar_resposta(cursor, registro, lote)
                            db.commit()
                            revisao = (cursor.controle_consulta or {}).get("estado") == "revisao"
                            return finalizar("aguardando" if lote.codigo in {"656", "108", "109"} and not revisao else "erro", cursor.ultimo_erro)
                    else:
                        if cursor.ultimo_nsu < cursor.max_nsu:
                            resultado["status"] = "aguardando"
                            resultado["mensagem"] = "Limite de lotes desta execução atingido. A captura restante continuará na próxima sincronização."
                quarentena = db.scalar(select(func.count(CapturaFiscal.id)).where(
                    CapturaFiscal.empresa_id == empresa.id, CapturaFiscal.fonte == FONTE,
                    CapturaFiscal.ambiente == AMBIENTE, CapturaFiscal.status == "quarentena"))
                if quarentena:
                    resultado["quarentena"] = quarentena
                    cursor.ultimo_erro = "Há capturas NF-e em quarentena. Os originais foram preservados para reprocessamento."
                    db.commit()
                    return finalizar("erro", cursor.ultimo_erro)
                if cursor.ultimo_codigo == "137" and not any(resultado[n] for n in ("novas", "resumos", "eventos")):
                    return finalizar("aguardando")
                return finalizar()
            except (FalhaNfe, OSError, ValueError, SQLAlchemyError) as exc:
                db.rollback()
                seguro = exc if isinstance(exc, FalhaNfe) else FalhaNfe("Falha na captura NF-e; cursor e originais preservados.")
                politica.registrar_falha(cursor, empresa, registro, seguro)
                db.commit()
                return finalizar("erro", cursor.ultimo_erro)
            finally:
                db.execute(update(CursorFiscal).where(CursorFiscal.id == cursor.id,
                    CursorFiscal.lease_token == token).values(lease_token=None, lease_ate=None))
                db.commit()
    except FalhaNfe as exc:
        return finalizar("erro", str(exc))
