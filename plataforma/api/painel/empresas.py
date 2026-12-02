"""Cadastro de empresas, habilitação de emissão, serviços autorizados e troca
de ambiente de emissão (por empresa, só admin, com senha)."""
import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...core import auditoria, auth
from ...core.documentos_controlados import (
    catalogo_tipos,
    configurar_tipos,
    tipos_controlados,
    validar_tipos,
)
from ...core.identificadores import normalizar_cnpj
from ...core.modelos import (
    AMBIENTES_EMISSAO,
    MODOS_ACESSO,
    REGIMES,
    CapturaFiscal,
    CursorFiscal,
    Empresa,
    LogSync,
    Nfse,
    ServicoAutorizado,
    Usuario,
)
from ...documentos.politica_nfe import serializar_controle
from ...emissor import numeracao
from ..deps import empresa_autorizada, exige_papel, get_db, ip_de, usuario_atual

router = APIRouter(prefix="/empresas", tags=["empresas"])

CAMPOS_AUDITADOS = ["razao_social", "municipio", "uf", "regime", "regime_apuracao_sn", "regime_especial",
                    "cep", "logradouro", "numero", "complemento", "bairro",
                    "telefone", "email", "modo_acesso",
                    "sincronizacao_ativa", "pode_emitir", "codigo_municipio", "inscricao_municipal",
                    "ambiente_emissao", "emissao_simulada", "serie_dps", "informar_im", "ativo"]


def _digitos(v: str) -> str:
    return re.sub(r"\D", "", v or "")


REGIMES_ESPECIAIS = ("0", "1", "2", "3", "4", "5", "6", "9")
REGIMES_APURACAO_SN = ("1", "2", "3")
BELO_HORIZONTE = "3106200"


def _telefone(v):
    d = _digitos(v)
    if not d:
        return None
    if not 6 <= len(d) <= 20:
        raise ValueError("Telefone deve ter de 6 a 20 dígitos (DDD + número)")
    return d


def _email(v):
    v = (v or "").strip()
    if not v:
        return None
    if "@" not in v or len(v) > 80:
        raise ValueError("E-mail inválido (máx. 80 caracteres)")
    return v


def _cep(v):
    d = _digitos(v)
    if not d:
        return None
    if len(d) != 8:
        raise ValueError("CEP deve ter 8 dígitos")
    return d


def _texto(v, maximo: int):
    v = (v or "").strip()
    if not v:
        return None
    if len(v) > maximo:
        raise ValueError(f"Máximo de {maximo} caracteres")
    return v


# campos de endereço comuns a EmpresaIn e EmpresaUpdate (limites do modelo)
ENDERECO = {"logradouro": 255, "numero": 60, "complemento": 156, "bairro": 120}


class EmpresaIn(BaseModel):
    cnpj: str
    razao_social: str = Field(min_length=2, max_length=255)
    municipio: str | None = None
    uf: str | None = Field(default=None, max_length=2)
    regime: str | None = None
    modo_acesso: str = "certificado_proprio"
    documentos_controlados: list[str] = Field(default_factory=lambda: ["nfse"])
    cep: str | None = None
    logradouro: str | None = None
    numero: str | None = None
    complemento: str | None = None
    bairro: str | None = None
    telefone: str | None = None
    email: str | None = None
    codigo_municipio: str | None = None    # IBGE, 7 dígitos (o formulário preenche pelo CEP ou pela busca por nome)

    @field_validator("documentos_controlados")
    @classmethod
    def _documentos(cls, v):
        return validar_tipos(v)

    @field_validator("cep")
    @classmethod
    def _zip(cls, v):
        return _cep(v)

    @field_validator("codigo_municipio")
    @classmethod
    def _ibge(cls, v):
        d = _digitos(v or "")
        if not d:
            return None
        if len(d) != 7:
            raise ValueError("Código IBGE do município deve ter 7 dígitos")
        return d

    @field_validator("logradouro", "numero", "complemento", "bairro")
    @classmethod
    def _end(cls, v, info):
        return _texto(v, ENDERECO[info.field_name])

    @field_validator("telefone")
    @classmethod
    def _fone(cls, v):
        return _telefone(v)

    @field_validator("email")
    @classmethod
    def _mail(cls, v):
        return _email(v)

    @field_validator("cnpj")
    @classmethod
    def _cnpj(cls, v):
        return normalizar_cnpj(v)

    @field_validator("regime")
    @classmethod
    def _regime(cls, v):
        if v is None:
            return v
        v = v.lower()
        if v not in REGIMES:
            raise ValueError(f"Regime deve ser um de {REGIMES}")
        return v

    @field_validator("modo_acesso")
    @classmethod
    def _modo(cls, v):
        if v not in MODOS_ACESSO:
            raise ValueError(f"Modo de acesso deve ser um de {MODOS_ACESSO}")
        return v


class EmpresaUpdate(BaseModel):
    razao_social: str | None = None
    municipio: str | None = None
    uf: str | None = None
    regime: str | None = None
    regime_apuracao_sn: str | None = None
    regime_especial: str | None = None
    cep: str | None = None
    logradouro: str | None = None
    numero: str | None = None
    complemento: str | None = None
    bairro: str | None = None
    telefone: str | None = None
    email: str | None = None
    modo_acesso: str | None = None
    sincronizacao_ativa: bool | None = None
    documentos_controlados: list[str] | None = None
    pode_emitir: bool | None = None
    codigo_municipio: str | None = None
    inscricao_municipal: str | None = None
    informar_im: bool | None = None
    serie_dps: str | None = None
    emissao_simulada: bool | None = None
    ativo: bool | None = None

    _regime = field_validator("regime")(EmpresaIn._regime.__func__)
    _modo = field_validator("modo_acesso")(EmpresaIn._modo.__func__)
    _zip = field_validator("cep")(EmpresaIn._zip.__func__)
    _end = field_validator("logradouro", "numero", "complemento",
                           "bairro")(EmpresaIn._end.__func__)
    _fone = field_validator("telefone")(EmpresaIn._fone.__func__)
    _mail = field_validator("email")(EmpresaIn._mail.__func__)
    _documentos = field_validator("documentos_controlados")(EmpresaIn._documentos.__func__)

    @field_validator("regime_apuracao_sn")
    @classmethod
    def _reg_ap(cls, v):
        v = (v or "").strip() or None
        if v is not None and v not in REGIMES_APURACAO_SN:
            raise ValueError("Regime de apuração do SN deve ser 1, 2 ou 3")
        return v

    @field_validator("regime_especial")
    @classmethod
    def _reg_esp(cls, v):
        v = (v or "").strip() or "0"
        if v not in REGIMES_ESPECIAIS:
            raise ValueError(f"Regime especial deve ser um de {REGIMES_ESPECIAIS}")
        return v


class AmbienteIn(BaseModel):
    ambiente: str
    confirmo_emissao_real: bool = False
    senha_atual: str


class ServicoIn(BaseModel):
    codigo_tributacao_nacional: str
    codigo_tributacao_municipal: str | None = None
    descricao: str | None = None


def _ultima_sincronizacao(db: Session, empresa_id: int, cursor: CursorFiscal | None) -> dict | None:
    ultima = db.scalar(select(LogSync).where(LogSync.empresa_id == empresa_id)
                       .order_by(func.coalesce(LogSync.fim, LogSync.inicio).desc(), LogSync.id.desc()).limit(1))
    if cursor is not None and cursor.ultima_consulta_em is None:
        cursor = None
    if cursor is not None and (ultima is None or cursor.ultima_consulta_em > (ultima.fim or ultima.inicio)):
        codigo = cursor.ultimo_codigo
        aguardando = codigo in {"656", "em_envio"} or (codigo == "137" and not cursor.ultimo_erro)
        if (cursor.controle_consulta or {}).get("estado") == "revisao":
            aguardando = False
        sucesso = codigo in ("137", "138") and not cursor.ultimo_erro
        if sucesso and codigo == "138":
            completos = select(CapturaFiscal.dfe_id).where(
                CapturaFiscal.empresa_id == empresa_id, CapturaFiscal.fonte == "sefaz_nfe",
                CapturaFiscal.ambiente == cursor.ambiente, CapturaFiscal.status == "processada",
                CapturaFiscal.dfe_id.is_not(None),
                CapturaFiscal.schema.in_(["procNFe_v4.00.xsd", "nfeProc_v4.00.xsd"]))
            resumo_pendente = db.scalar(select(CapturaFiscal.id).where(
                CapturaFiscal.empresa_id == empresa_id, CapturaFiscal.fonte == "sefaz_nfe",
                CapturaFiscal.ambiente == cursor.ambiente, CapturaFiscal.status == "processada",
                CapturaFiscal.dfe_id.is_not(None),
                CapturaFiscal.schema.in_(["resNFe_v1.00.xsd", "resNFe_v1.01.xsd"]),
                CapturaFiscal.dfe_id.not_in(completos)).limit(1))
            aguardando = resumo_pendente is not None
        return {"fim": cursor.ultima_consulta_em, "sucesso": sucesso,
                "notas_novas": None, "erro": cursor.ultimo_erro, "familia": "nfe",
                "status": "aguardando" if aguardando else "concluida" if sucesso else "erro",
                "proxima_consulta_em": cursor.proxima_consulta_em}
    return None if ultima is None else {
        "fim": ultima.fim, "sucesso": ultima.sucesso, "notas_novas": ultima.notas_novas,
        "erro": ultima.erro, "familia": "nfse",
        "status": "concluida" if ultima.sucesso else "erro"}


def _serializar(db: Session, e: Empresa) -> dict:
    cert = e.certificado
    total = db.scalar(select(func.count(Nfse.id)).where(Nfse.empresa_id == e.id)) or 0
    cursor_nfe = db.scalar(select(CursorFiscal).where(
        CursorFiscal.empresa_id == e.id, CursorFiscal.fonte == "sefaz_nfe",
        CursorFiscal.ambiente == "producao", CursorFiscal.documento_consultado == e.cnpj))
    return {
        "id": e.id, "cnpj": e.cnpj, "razao_social": e.razao_social, "municipio": e.municipio,
        "uf": e.uf, "regime": e.regime, "regime_apuracao_sn": e.regime_apuracao_sn,
        "cep": e.cep, "logradouro": e.logradouro, "numero": e.numero,
        "complemento": e.complemento, "bairro": e.bairro,
        "regime_especial": e.regime_especial or "0", "telefone": e.telefone, "email": e.email,
        "modo_acesso": e.modo_acesso, "sincronizacao_ativa": e.sincronizacao_ativa,
        "documentos_controlados": tipos_controlados(db, e.id),
        "catalogo_documentos": catalogo_tipos(),
        "status_onboarding": e.status_onboarding, "pode_emitir": e.pode_emitir,
        "codigo_municipio": e.codigo_municipio, "inscricao_municipal": e.inscricao_municipal,
        "informar_im": e.informar_im,
        "ambiente_emissao": e.ambiente_emissao, "emissao_simulada": e.emissao_simulada,
        "serie_dps": e.serie_dps, "ativo": e.ativo,
        "certificado": None if cert is None else {
            "validade": cert.validade.isoformat(), "dias_para_vencer": cert.dias_para_vencer,
            "vencido": cert.dias_para_vencer < 0, "alerta": 0 <= cert.dias_para_vencer <= 30,
            "uso": cert.uso, "titular": cert.titular, "emitido_para_cnpj": cert.emitido_para_cnpj,
            "assinatura_perfil": cert.assinatura_perfil},
        "total_notas": total,
        "ultima_sync": _ultima_sincronizacao(db, e.id, cursor_nfe),
        "controle_nfe": serializar_controle(cursor_nfe, e),
        "servicos": [{"id": s.id, "codigo_tributacao_nacional": s.codigo_tributacao_nacional,
                      "codigo_tributacao_municipal": s.codigo_tributacao_municipal,
                      "descricao": s.descricao} for s in e.servicos],
    }


def _obter(db: Session, empresa_id: int, u: Usuario) -> Empresa:
    e = db.get(Empresa, empresa_id)
    if e is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Empresa não encontrada")
    empresa_autorizada(u, e.id)
    return e


@router.get("")
def listar(q: str = Query("", max_length=120), limite: int = Query(25, ge=1, le=100),
           offset: int = Query(0, ge=0), com_total: bool = False,
           db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    sel = select(Empresa).order_by(Empresa.razao_social, Empresa.id)
    if u.empresa_id is not None:
        sel = sel.where(Empresa.id == u.empresa_id)
    if q.strip():
        termo = f"%{q.strip()}%"
        condicoes = [Empresa.razao_social.ilike(termo), Empresa.cnpj.ilike(termo)]
        digitos = _digitos(q)
        if digitos and all(c.isdigit() or c in "./- " for c in q.strip()):
            condicoes.append(Empresa.cnpj.contains(digitos))
        sel = sel.where(or_(*condicoes))
    if not com_total:
        return [_serializar(db, e) for e in db.scalars(sel)]
    total = db.scalar(select(func.count()).select_from(sel.order_by(None).subquery())) or 0
    itens = [_serializar(db, e) for e in db.scalars(sel.limit(limite).offset(offset))]
    return {"total": total, "limite": limite, "offset": offset, "itens": itens}


@router.get("/{empresa_id}")
def detalhar(empresa_id: int, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    return _serializar(db, _obter(db, empresa_id, u))


@router.post("", status_code=status.HTTP_201_CREATED)
def criar(dados: EmpresaIn, request: Request, db: Session = Depends(get_db),
          u: Usuario = Depends(exige_papel("admin", "operador"))):
    if u.empresa_id is not None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Usuário do portal não pode cadastrar outros emitentes")
    if db.scalar(select(Empresa).where(Empresa.cnpj == dados.cnpj)):
        raise HTTPException(status.HTTP_409_CONFLICT, "CNPJ já cadastrado")
    campos = dados.model_dump()
    documentos = campos.pop("documentos_controlados")
    e = Empresa(**campos)
    db.add(e)
    db.flush()
    configurar_tipos(db, e.id, documentos)
    auditoria.registrar(db, "empresa.criar", usuario_id=u.id, empresa_id=e.id, entidade="empresa",
                        entidade_id=e.id, depois={**auditoria.snapshot(e, CAMPOS_AUDITADOS),
                                                 "documentos_controlados": documentos},
                        ip=ip_de(request))
    return _serializar(db, e)


@router.put("/{empresa_id}")
def atualizar(empresa_id: int, dados: EmpresaUpdate, request: Request,
              db: Session = Depends(get_db), u: Usuario = Depends(exige_papel("admin", "operador"))):
    e = _obter(db, empresa_id, u)
    antes = auditoria.snapshot(e, CAMPOS_AUDITADOS)
    antes["documentos_controlados"] = tipos_controlados(db, e.id)
    novos = dados.model_dump(exclude_unset=True)
    documentos = novos.pop("documentos_controlados", None)

    if novos.get("codigo_municipio") is not None:
        novos["codigo_municipio"] = _digitos(novos["codigo_municipio"]) or None
        if novos["codigo_municipio"] and len(novos["codigo_municipio"]) != 7:
            raise HTTPException(422, "Código IBGE do município deve ter 7 dígitos")
    if novos.get("serie_dps") is not None:
        s = _digitos(novos["serie_dps"])
        if not s or len(s) > 5:
            raise HTTPException(422, "Série da DPS: 1 a 5 dígitos")
        novos["serie_dps"] = s
    if novos.get("sincronizacao_ativa") and e.status_onboarding != "ok":
        raise HTTPException(422, "Sincronização exige certificado e-CNPJ A1 no cofre (RF02a)")

    for k, v in novos.items():
        setattr(e, k, v)

    # guarda de emissão: só com certificado do próprio prestador, município e regime coberto
    if e.pode_emitir:
        cert = e.certificado
        problemas = []
        if cert is None or cert.uso != "consulta_e_emissao":
            problemas.append("certificado do PRÓPRIO prestador no cofre (procuração não emite)")
        if not e.codigo_municipio or len(e.codigo_municipio) != 7:
            problemas.append("código IBGE do município (7 dígitos)")
        if (e.regime or "") not in ("simples", "mei"):
            problemas.append("regime Simples Nacional/MEI (Presumido/Real entram na fase F6)")
        if problemas:
            db.rollback()
            raise HTTPException(422, "Para habilitar emissão falta: " + "; ".join(problemas))

    db.flush()
    if documentos is not None:
        configurar_tipos(db, e.id, documentos)
    auditoria.registrar(db, "empresa.editar", usuario_id=u.id, empresa_id=e.id, entidade="empresa",
                        entidade_id=e.id, antes=antes,
                        depois={**auditoria.snapshot(e, CAMPOS_AUDITADOS),
                                "documentos_controlados": tipos_controlados(db, e.id)},
                        ip=ip_de(request))
    return _serializar(db, e)


@router.put("/{empresa_id}/ambiente-emissao")
def trocar_ambiente(empresa_id: int, dados: AmbienteIn, request: Request,
                    db: Session = Depends(get_db), u: Usuario = Depends(exige_papel("admin"))):
    e = _obter(db, empresa_id, u)
    if dados.ambiente not in AMBIENTES_EMISSAO:
        raise HTTPException(422, f"Ambiente deve ser um de {AMBIENTES_EMISSAO}")
    if not auth.verificar_senha(u.senha_hash, dados.senha_atual):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Senha atual incorreta")
    if dados.ambiente == "producao" and not dados.confirmo_emissao_real:
        raise HTTPException(422, "Confirme explicitamente que a empresa passará a emitir NFS-e REAIS")
    antes = e.ambiente_emissao
    e.ambiente_emissao = dados.ambiente
    db.flush()
    auditoria.registrar(db, "ambiente.trocar", usuario_id=u.id, empresa_id=e.id, entidade="empresa",
                        entidade_id=e.id, antes={"ambiente_emissao": antes},
                        depois={"ambiente_emissao": e.ambiente_emissao}, ip=ip_de(request))
    return _serializar(db, e)


@router.delete("/{empresa_id}")
def excluir(empresa_id: int, request: Request, confirmar_notas: bool = False,
            db: Session = Depends(get_db), u: Usuario = Depends(exige_papel("admin"))):
    e = _obter(db, empresa_id, u)
    total = db.scalar(select(func.count(Nfse.id)).where(Nfse.empresa_id == e.id)) or 0
    if total and not confirmar_notas:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"Empresa tem {total} nota(s) indexada(s); confirme a desativação")
    # guarda fiscal: nunca apaga notas/XMLs — a empresa é desativada
    e.ativo = False
    e.sincronizacao_ativa = False
    e.pode_emitir = False
    db.flush()
    auditoria.registrar(db, "empresa.desativar", usuario_id=u.id, empresa_id=e.id,
                        entidade="empresa", entidade_id=e.id, quantidade=total, ip=ip_de(request))
    return {"ok": True, "notas_preservadas": total}


# --- serviços autorizados -------------------------------------------------
@router.get("/{empresa_id}/servicos")
def listar_servicos(empresa_id: int, db: Session = Depends(get_db),
                    u: Usuario = Depends(usuario_atual)):
    e = _obter(db, empresa_id, u)
    return _serializar(db, e)["servicos"]


@router.post("/{empresa_id}/servicos", status_code=status.HTTP_201_CREATED)
def adicionar_servico(empresa_id: int, dados: ServicoIn, request: Request,
                      db: Session = Depends(get_db),
                      u: Usuario = Depends(exige_papel("admin", "operador"))):
    e = _obter(db, empresa_id, u)
    codigo = _digitos(dados.codigo_tributacao_nacional)
    if len(codigo) != 6:
        raise HTTPException(422, "Código de tributação nacional deve ter 6 dígitos (ex.: 010101)")
    # consulta o banco (não a coleção em memória, que pode estar desatualizada na sessão)
    ja_existe = db.scalar(select(ServicoAutorizado.id).where(
        ServicoAutorizado.empresa_id == e.id,
        ServicoAutorizado.codigo_tributacao_nacional == codigo))
    if ja_existe:
        raise HTTPException(status.HTTP_409_CONFLICT, "Serviço já autorizado para esta empresa")
    s = ServicoAutorizado(empresa_id=e.id, codigo_tributacao_nacional=codigo,
                          codigo_tributacao_municipal=(dados.codigo_tributacao_municipal or "").strip() or None,
                          descricao=(dados.descricao or "").strip() or None)
    db.add(s)
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError:
        # corrida entre dois operadores: a unique do banco é a palavra final
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Serviço já autorizado para esta empresa") from None
    auditoria.registrar(db, "servico.adicionar", usuario_id=u.id, empresa_id=e.id,
                        entidade="servico_autorizado", entidade_id=s.id,
                        depois={"codigo": codigo, "municipal": s.codigo_tributacao_municipal},
                        ip=ip_de(request))
    return {"id": s.id, "codigo_tributacao_nacional": s.codigo_tributacao_nacional,
            "codigo_tributacao_municipal": s.codigo_tributacao_municipal, "descricao": s.descricao}


@router.delete("/{empresa_id}/servicos/{servico_id}")
def remover_servico(empresa_id: int, servico_id: int, request: Request,
                    db: Session = Depends(get_db),
                    u: Usuario = Depends(exige_papel("admin", "operador"))):
    e = _obter(db, empresa_id, u)
    s = db.get(ServicoAutorizado, servico_id)
    if s is None or s.empresa_id != e.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Serviço não encontrado")
    db.delete(s)
    db.flush()
    auditoria.registrar(db, "servico.remover", usuario_id=u.id, empresa_id=e.id,
                        entidade="servico_autorizado", entidade_id=servico_id,
                        antes={"codigo": s.codigo_tributacao_nacional}, ip=ip_de(request))
    return {"ok": True}


# --- numeração da DPS -----------------------------------------------------
class NumeracaoIn(BaseModel):
    """Último número JÁ EMITIDO pela empresa na série/ambiente — a próxima DPS
    sai com o número seguinte. Serve para quem já emitia por outro sistema."""
    ultimo_numero: int = Field(ge=0, le=999_999_999_999_999)
    serie: str | None = None
    ambiente: str | None = None


def _numeracao(db: Session, e: Empresa) -> dict:
    return {"serie": e.serie_dps, "ambiente": e.ambiente_emissao,
            "ultimo_numero": numeracao.ultimo_numero(db, e.id, e.serie_dps, e.ambiente_emissao),
            "proximo_numero": numeracao.ultimo_numero(db, e.id, e.serie_dps, e.ambiente_emissao) + 1}


@router.get("/{empresa_id}/numeracao")
def ver_numeracao(empresa_id: int, db: Session = Depends(get_db),
                  u: Usuario = Depends(usuario_atual)):
    return _numeracao(db, _obter(db, empresa_id, u))


@router.put("/{empresa_id}/numeracao")
def ajustar_numeracao(empresa_id: int, dados: NumeracaoIn, request: Request,
                      db: Session = Depends(get_db),
                      u: Usuario = Depends(exige_papel("admin", "operador"))):
    """Reposiciona o sequencial. Só avança: recuar reemitiria um número já
    usado, que o SEFIN recusa como duplicidade."""
    e = _obter(db, empresa_id, u)
    serie = _digitos(dados.serie or e.serie_dps) or e.serie_dps
    ambiente = dados.ambiente or e.ambiente_emissao
    if ambiente not in AMBIENTES_EMISSAO:
        raise HTTPException(422, f"Ambiente deve ser um de {AMBIENTES_EMISSAO}")
    atual = numeracao.ultimo_numero(db, e.id, serie, ambiente)
    if dados.ultimo_numero < atual:
        raise HTTPException(422, f"A série {serie} em {ambiente} já chegou ao nº {atual}. "
                                 "A numeração só avança — recuar reemitiria um número já usado.")
    numeracao.ajustar(db, e.id, serie, ambiente, dados.ultimo_numero)
    auditoria.registrar(db, "numeracao.ajustar", usuario_id=u.id, empresa_id=e.id,
                        entidade="dps_sequencial", entidade_id=e.id,
                        antes={"ultimo_numero": atual, "serie": serie, "ambiente": ambiente},
                        depois={"ultimo_numero": dados.ultimo_numero}, ip=ip_de(request))
    return {"serie": serie, "ambiente": ambiente, "ultimo_numero": dados.ultimo_numero,
            "proximo_numero": dados.ultimo_numero + 1}


# --- diagnóstico do cadastro ----------------------------------------------
def _achados(db: Session, e: Empresa) -> list[dict]:
    """Confere o cadastro contra o que a emissão exige. Só lê — nunca altera
    nada e nunca impede salvar a empresa."""
    cert = e.certificado
    achados: list[dict] = []

    def item(nivel: str, campo: str, mensagem: str) -> None:
        achados.append({"nivel": nivel, "campo": campo, "mensagem": mensagem})

    if cert is None:
        item("impede", "certificado", "Sem e-CNPJ A1 no cofre: não sincroniza nem emite.")
    else:
        if cert.dias_para_vencer < 0:
            item("impede", "certificado",
                 f"Certificado vencido em {cert.validade.isoformat()}. Substitua.")
        elif cert.dias_para_vencer <= 30:
            item("atencao", "certificado",
                 f"Certificado vence em {cert.dias_para_vencer} dia(s) ({cert.validade.isoformat()}).")
        if cert.uso != "consulta_e_emissao":
            item("impede", "certificado",
                 "O certificado no cofre é de procuração: serve para consulta, não para emitir. "
                 "A assinatura da DPS tem de ser feita com o e-CNPJ do próprio prestador.")
        elif cert.emitido_para_cnpj and cert.emitido_para_cnpj != e.cnpj:
            item("impede", "certificado",
                 f"O certificado é do CNPJ {cert.emitido_para_cnpj}, e a empresa é {e.cnpj}.")

    if not e.codigo_municipio or len(e.codigo_municipio) != 7:
        item("impede", "codigo_municipio",
             "Código IBGE do município (7 dígitos) ausente: é o cLocEmi da DPS.")
    if (e.regime or "") not in ("simples", "mei"):
        rotulo = e.regime or "não informado"
        item("impede", "regime",
             f"Regime {rotulo}: a emissão hoje cobre Simples Nacional e MEI (Presumido e Real entram na F6).")
    if e.regime == "simples" and not e.regime_apuracao_sn:
        item("atencao", "regime_apuracao_sn",
             "Simples sem regime de apuração (regApTribSN): a DPS sai com o padrão 1.")
    if not e.servicos:
        item("impede", "servicos",
             "Nenhum serviço autorizado (cTribNac): a emissão não tem o que informar em cServ.")

    if e.codigo_municipio == BELO_HORIZONTE:
        sem_municipal = [s.codigo_tributacao_nacional for s in e.servicos
                         if not s.codigo_tributacao_municipal]
        if sem_municipal:
            item("atencao", "servicos",
                 "Belo Horizonte exige cTribMun (3 dígitos) quando o ISS é devido ao município. "
                 "Sem código municipal: " + ", ".join(sem_municipal[:8]) + ".")

    if e.informar_im and not e.inscricao_municipal:
        item("impede", "inscricao_municipal",
             "\"Informar IM na DPS\" está ligado, mas não há inscrição municipal cadastrada.")
    elif e.informar_im:
        item("atencao", "inscricao_municipal",
             "A DPS vai levar prest/IM. O SEFIN recusa com E0120 quando o município emissor não "
             "tem informações complementares no CNC NFS-e — se der E0120, desligue esta opção.")
    if not e.telefone:
        item("atencao", "telefone", "Sem telefone: a NFS-e sai sem prest/fone.")
    if not e.email:
        item("atencao", "email", "Sem e-mail: a NFS-e sai sem prest/email.")

    faltando = [rotulo for campo, rotulo in (("cep", "CEP"), ("logradouro", "logradouro"),
                                             ("numero", "número"), ("bairro", "bairro"),
                                             ("municipio", "município"), ("uf", "UF"))
                if not getattr(e, campo)]
    if faltando:
        item("atencao", "endereco", "Endereço incompleto (falta " + ", ".join(faltando) +
             "). Não vai na DPS, mas é o que identifica a empresa no painel e no DANFSe.")

    if not e.pode_emitir:
        item("atencao", "pode_emitir", "Emissão desabilitada para esta empresa.")
    if e.emissao_simulada:
        item("atencao", "emissao_simulada",
             "Modo simulado ligado: a DPS é gerada e assinada, mas não é transmitida.")
    if e.ambiente_emissao == "producao":
        item("atencao", "ambiente_emissao",
             "Ambiente de PRODUÇÃO: as notas emitidas são reais, com valor fiscal.")
    return achados


@router.get("/{empresa_id}/diagnostico")
def diagnostico(empresa_id: int, db: Session = Depends(get_db),
                u: Usuario = Depends(usuario_atual)):
    """Conferência do cadastro para emissão. Só leitura: não altera nem bloqueia
    nada — o operador salva a empresa incompleta e resolve as pendências depois."""
    e = _obter(db, empresa_id, u)
    achados = _achados(db, e)
    impedimentos = [a for a in achados if a["nivel"] == "impede"]
    return {"empresa_id": e.id, "razao_social": e.razao_social,
            "pode_emitir_agora": not impedimentos,
            "impedimentos": len(impedimentos),
            "alertas": len(achados) - len(impedimentos),
            "achados": achados,
            "numeracao": _numeracao(db, e)}
