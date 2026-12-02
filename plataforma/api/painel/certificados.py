"""Upload e inspeção de certificados e-CNPJ A1 (RF02/RF03/RF04)."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core import auditoria, cofre
from ...core.config import get_settings
from ...core.identificadores import normalizar_cnpj
from ...core.modelos import Certificado, Empresa, Usuario
from ..deps import empresa_autorizada, exige_papel, get_db, ip_de, usuario_atual

router = APIRouter(tags=["certificados"])


def _cnpj_reconhecido(documento: str) -> str | None:
    try:
        return normalizar_cnpj(documento)
    except ValueError:
        return None


def _validar_extensao(arquivo: UploadFile) -> None:
    nome = (arquivo.filename or "").lower()
    if not (nome.endswith(".pfx") or nome.endswith(".p12")):
        raise HTTPException(422, "Envie um certificado A1 (.pfx/.p12). A3/token e e-CPF não são "
                                 "suportados (RF02)")


@router.post("/certificados/inspecionar")
async def inspecionar(arquivo: UploadFile = File(...), senha: str = Form(...),
                      db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    """Abre o .pfx em memória e devolve os dados — nada é gravado. É o 1º passo
    do cadastro: o certificado é que diz qual é o CNPJ e a razão social."""
    _validar_extensao(arquivo)
    conteudo = await arquivo.read()
    try:
        d = cofre.dados_certificado(conteudo, senha)
    except cofre.CertificadoInvalido as e:
        raise HTTPException(422, str(e)) from e
    cnpj = _cnpj_reconhecido(d.documento)
    ja_cadastrada = db.scalar(select(Empresa).where(Empresa.cnpj == cnpj)) if cnpj else None
    return {"titular": d.titular, "documento": d.documento, "validade": d.validade.isoformat(),
            "vencido": d.validade < date.today(), "emissor": d.emissor,
            "algoritmo": d.algoritmo_assinatura, "impressao_digital": d.impressao_digital,
            # dados aproveitáveis no cadastro (o operador confere e pode trocar)
            "cnpj": cnpj, "e_cnpj": cnpj is not None, "razao_social": d.razao_social,
            "municipio": d.municipio, "uf": d.uf,
            "empresa_existente": None if ja_cadastrada is None else {
                "id": ja_cadastrada.id, "razao_social": ja_cadastrada.razao_social}}


@router.post("/empresas/{empresa_id}/certificado", status_code=status.HTTP_201_CREATED)
async def enviar(empresa_id: int, request: Request, arquivo: UploadFile = File(...),
                 senha: str = Form(...), db: Session = Depends(get_db),
                 u: Usuario = Depends(exige_papel("admin", "operador"))):
    e = db.get(Empresa, empresa_id)
    if e is None:
        raise HTTPException(404, "Empresa não encontrada")
    empresa_autorizada(u, e.id)
    _validar_extensao(arquivo)
    conteudo = await arquivo.read()
    try:
        d = cofre.dados_certificado(conteudo, senha)
    except cofre.CertificadoInvalido as ex:
        raise HTTPException(422, str(ex)) from ex
    cnpj_certificado = _cnpj_reconhecido(d.documento)
    if cnpj_certificado is None:
        raise HTTPException(422, "O certificado deve ser e-CNPJ A1 com CNPJ reconhecido; e-CPF não é suportado")
    if d.validade < date.today():
        raise HTTPException(422, f"Certificado vencido em {d.validade.isoformat()}")

    # certificado do próprio prestador assina emissão; qualquer outro (procuração) só consulta
    proprio = cnpj_certificado == _cnpj_reconhecido(e.cnpj)
    if e.modo_acesso == "certificado_proprio" and not proprio:
        raise HTTPException(422, f"O certificado é do CNPJ {d.documento or '?'}, não da empresa "
                                 f"{e.cnpj}. Para procuração, altere o modo de acesso.")
    uso = "consulta_e_emissao" if proprio else "consulta"

    anterior = e.certificado
    if anterior is not None:
        cofre.remover_certificado(anterior.vault_ref)
        db.delete(anterior)
        db.flush()
    ref = cofre.guardar_certificado(conteudo, senha)
    perfil = "sha1" if "sha1" in d.algoritmo_assinatura.lower() else "sha256"
    cert = Certificado(empresa_id=e.id, titular=d.titular, titular_cnpj=e.cnpj,
                       emitido_para_cnpj=cnpj_certificado, validade=d.validade, vault_ref=ref,
                       uso=uso, impressao_digital=d.impressao_digital, assinatura_perfil=perfil)
    db.add(cert)
    e.status_onboarding = "ok"
    e.sincronizacao_ativa = True
    if not proprio:
        e.pode_emitir = False
    db.flush()
    auditoria.registrar(db, "certificado.enviar", usuario_id=u.id, empresa_id=e.id,
                        entidade="certificado", entidade_id=cert.id,
                        depois={"validade": d.validade.isoformat(), "uso": uso,
                                "impressao_digital": d.impressao_digital,
                                "substituiu_anterior": anterior is not None}, ip=ip_de(request))
    return {"validade": d.validade.isoformat(), "uso": uso, "titular": d.titular,
            "emitido_para_cnpj": cnpj_certificado, "assinatura_perfil": perfil}


@router.get("/certificados/alertas")
def alertas(db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    hoje = date.today()
    limite = hoje + timedelta(days=get_settings().alerta_cert_dias)
    q = (select(Certificado, Empresa).join(Empresa, Empresa.id == Certificado.empresa_id)
         .where(Empresa.ativo, Certificado.validade <= limite).order_by(Certificado.validade))
    if u.empresa_id is not None:
        q = q.where(Empresa.id == u.empresa_id)
    return [{"empresa_id": e.id, "razao_social": e.razao_social, "cnpj": e.cnpj,
             "validade": c.validade.isoformat(), "dias": c.dias_para_vencer,
             "vencido": c.dias_para_vencer < 0} for c, e in db.execute(q)]
