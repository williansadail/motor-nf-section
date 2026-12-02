"""Consultas de apoio ao cadastro: cartão CNPJ, CEP e lista de serviços da LC 116.

São auxílios de preenchimento. O operador confere e pode sobrescrever tudo, e a
indisponibilidade da fonte externa nunca impede o cadastro manual — por isso as
falhas viram 503 com mensagem legível, não erro genérico.
"""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core import consultas
from ...core.modelos import Nfse, Pessoa, SolicitacaoEmissao, Usuario
from ...emissor import pessoas as pessoas_mod
from ...fiscal import municipios, nbs, servicos_nacionais
from ..deps import empresa_autorizada, get_db, usuario_atual

router = APIRouter(prefix="/consultas", tags=["consultas"])


def _executar(funcao, valor: str) -> dict:
    try:
        return funcao(valor)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except consultas.NaoEncontrado as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from e
    except consultas.ConsultaIndisponivel as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e)) from e


@router.get("/cnpj/{valor}")
def por_cnpj(valor: str, u: Usuario = Depends(usuario_atual)):
    """Dados do cartão CNPJ para preencher o cadastro."""
    return _executar(consultas.cnpj, valor)


@router.get("/cep/{valor}")
def por_cep(valor: str, u: Usuario = Depends(usuario_atual)):
    """Endereço do CEP, com o código IBGE do município."""
    return _executar(consultas.cep, valor)


@router.get("/servicos")
def servicos(q: str = Query("", max_length=120), limite: int = Query(20, ge=1, le=100),
             u: Usuario = Depends(usuario_atual)):
    """Subitens da LC 116 que casam com `q` (código ou texto)."""
    return servicos_nacionais.buscar(q, limite)


@router.get("/nbs")
def itens_nbs(q: str = Query("", max_length=120), servico: str = Query("", max_length=10),
              limite: int = Query(20, ge=1, le=100), u: Usuario = Depends(usuario_atual)):
    """Itens da NBS que casam com `q`; com `servico` (cTribNac), os correlacionados
    ao subitem (Anexo VIII) vêm primeiro."""
    return nbs.buscar(q, limite, servico or None)


@router.get("/tomador/{documento}")
def tomador(documento: str, empresa_id: int = Query(...), db: Session = Depends(get_db),
            u: Usuario = Depends(usuario_atual)):
    """Dados do tomador para preencher a emissão, na ordem: o último pedido de emissão
    da empresa com esse CPF/CNPJ (a "base" de tomadores é o histórico), a nota indexada
    mais recente com esse tomador e, por fim, o cartão CNPJ."""
    empresa_autorizada(u, empresa_id)
    doc = "".join(ch for ch in documento if ch.isdigit())
    if len(doc) not in (11, 14):
        raise HTTPException(422, "informe um CPF (11) ou CNPJ (14 dígitos)")
    pessoa = db.scalar(select(Pessoa).where(Pessoa.empresa_id == empresa_id, Pessoa.chave == doc,
                                            Pessoa.ativo.is_(True)))
    if pessoa is not None:
        return {"origem": "cadastro", "pessoa_id": pessoa.id, "tomador": pessoas_mod.para_payload(pessoa)}
    sol = db.scalars(select(SolicitacaoEmissao)
                     .where(SolicitacaoEmissao.empresa_id == empresa_id,
                            SolicitacaoEmissao.payload["tomador"]["documento"].astext == doc)
                     .order_by(SolicitacaoEmissao.id.desc()).limit(1)).first()
    if sol is not None and sol.payload.get("tomador"):
        return {"origem": "historico", "solicitacao_id": sol.id, "tomador": sol.payload["tomador"]}
    nota = db.scalars(select(Nfse).where(Nfse.empresa_id == empresa_id, Nfse.tomador_doc == doc)
                      .order_by(Nfse.data_emissao.desc(), Nfse.id.desc()).limit(1)).first()
    if nota is not None:
        return {"origem": "nota", "nfse_id": nota.id,
                "tomador": {"documento": doc, "nome": nota.tomador_nome, "inscricao_municipal": nota.tomador_im,
                            "email": nota.tomador_email, "telefone": nota.tomador_fone,
                            "endereco": {"codigo_municipio": nota.tomador_municipio} if nota.tomador_municipio else None}}
    if len(doc) == 14:
        d = _executar(consultas.cnpj, doc)
        end = {k: d.get(k) for k in ("logradouro", "numero", "complemento", "bairro", "codigo_municipio", "cep")}
        return {"origem": "cartao_cnpj", "tomador": {"documento": doc, "nome": d.get("razao_social"),
                                                    "email": d.get("email"), "telefone": d.get("telefone"),
                                                    "endereco": end if end.get("logradouro") else None}}
    raise HTTPException(status.HTTP_404_NOT_FOUND, "CPF sem histórico nesta empresa; preencha os dados")


@router.get("/municipios")
def buscar_municipios(q: str = Query("", max_length=120), uf: str = Query("", max_length=2),
                      limite: int = Query(20, ge=1, le=100), u: Usuario = Depends(usuario_atual)):
    """Municípios do IBGE que casam com `q` (nome sem acento, código ou prefixo do código;
    sufixo "/ UF" filtra a UF)."""
    return municipios.buscar(q, limite, uf or None)


@router.get("/municipios/{codigo}")
def municipio(codigo: str, u: Usuario = Depends(usuario_atual)):
    d = "".join(ch for ch in codigo if ch.isdigit())
    if not municipios.existe(d):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "município não encontrado na tabela do IBGE")
    return municipios.buscar(d, 1)[0]
