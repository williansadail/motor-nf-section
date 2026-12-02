"""Cadastro de pessoas (tomadores, intermediários, destinatários, fornecedores):
conversão entre a linha `Pessoa` e a forma `Tomador` do payload, upsert a partir
de um pedido de emissão e importação do histórico.

Política do upsert ("a última emissão vence, só no que ela trouxe"): nome,
contato e endereço presentes no payload sobrescrevem; o que o payload não traz
fica como está; `observacoes`, `nome_fantasia`, papéis já marcados e `ativo`
nunca são tocados; o papel usado vira True; `ultima_utilizacao` só avança;
`origem` é definida na criação. Fontes pobres (nota indexada) só preenchem vazios.
"""
from datetime import UTC, datetime

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core import tarefas
from ..core.logging import get_logger
from ..core.modelos import PAPEIS_PESSOA, Empresa, Nfse, Pessoa, SolicitacaoEmissao, Tarefa
from .payload import PedidoEmissao, Tomador

log = get_logger("emissor.pessoas")

CAMPOS_ENDERECO = ("logradouro", "numero", "complemento", "bairro", "codigo_municipio", "cep",
                   "pais", "codigo_postal", "cidade", "estado")
CAMPOS_CONTATO = ("nome", "inscricao_municipal", "email", "telefone")


def _agora() -> datetime:
    return datetime.now(UTC)


def chave_de(documento: str | None, nif: str | None) -> str | None:
    """Identidade da pessoa na empresa: o CPF/CNPJ (só dígitos) ou ``NIF:<nif>``.
    Sem nenhum dos dois (só `cNaoNIF`) não há como reconhecer a pessoa depois."""
    d = "".join(ch for ch in (documento or "") if ch.isdigit())
    if d:
        return d
    n = " ".join((nif or "").split()).upper()
    return f"NIF:{n}" if n else None


def _endereco_valido(p: Pessoa) -> bool:
    """`Endereco` do payload exige logradouro, número e bairro, e (município IBGE +
    CEP) ou (país + código postal + cidade + estado)."""
    if not (p.logradouro and p.numero and p.bairro):
        return False
    if p.pais and p.pais != "BR":
        return bool(p.codigo_postal and p.cidade and p.estado)
    return bool(p.codigo_municipio and p.cep)


def para_payload(p: Pessoa) -> dict:
    """Forma de `Tomador` (o que a tela de emissão carrega). Endereço só se
    estiver completo — um município solto, vindo de nota indexada, não vira
    `Endereco` inválido."""
    t: dict = {"nome": p.nome}
    if p.documento:
        t["documento"] = p.documento
    elif p.nif:
        t["nif"] = p.nif
    for k in ("inscricao_municipal", "email", "telefone"):
        if getattr(p, k):
            t[k] = getattr(p, k)
    if _endereco_valido(p):
        end = {k: getattr(p, k) for k in CAMPOS_ENDERECO if getattr(p, k)}
        t["endereco"] = end
    return t


def serializar(p: Pessoa) -> dict:
    d = {c: getattr(p, c) for c in ("id", "empresa_id", "chave", "documento", "nif", "nome", "nome_fantasia",
                                     "inscricao_municipal", "email", "telefone", "observacoes", "ativo",
                                     "origem")}
    d.update({k: getattr(p, k) for k in CAMPOS_ENDERECO})
    d.update({k: getattr(p, k) for k in PAPEIS_PESSOA})
    d["papeis"] = p.papeis
    d["tipo_pessoa"] = p.tipo_pessoa
    for k in ("ultima_utilizacao", "criado_em", "atualizado_em"):
        v = getattr(p, k)
        d[k] = v.isoformat() if v else None
    d["tomador_payload"] = para_payload(p)
    return d


def resumo(p: Pessoa) -> dict:
    """O que os seletores da emissão precisam mostrar."""
    return {"id": p.id, "nome": p.nome, "nome_fantasia": p.nome_fantasia, "documento": p.documento,
            "nif": p.nif, "tipo_pessoa": p.tipo_pessoa, "papeis": p.papeis,
            "codigo_municipio": p.codigo_municipio, "cidade": p.cidade, "pais": p.pais, "ativo": p.ativo}


def _aplicar(p: Pessoa, t: Tomador, *, so_vazios: bool) -> bool:
    """Copia nome/contato/endereço do payload para a linha. Devolve se algo mudou."""
    mudou = False
    valores = {k: getattr(t, k) for k in CAMPOS_CONTATO}
    if t.endereco is not None:
        valores.update({k: getattr(t.endereco, k) for k in CAMPOS_ENDERECO})
        if not t.endereco.exterior:
            valores["pais"] = None
    for k, v in valores.items():
        if v in (None, ""):
            continue
        if so_vazios and getattr(p, k):
            continue
        if getattr(p, k) != v:
            setattr(p, k, v)
            mudou = True
    return mudou


def upsert(db: Session, empresa_id: int, t: Tomador, papel: str, *, origem: str,
           quando: datetime | None = None, so_vazios: bool = False) -> Pessoa | None:
    """Cria ou atualiza a pessoa da empresa com esse CPF/CNPJ ou NIF. Devolve None
    quando o payload não identifica a pessoa (só `cNaoNIF`). Não faz commit."""
    if papel not in PAPEIS_PESSOA:
        raise ValueError(f"papel desconhecido: {papel}")
    chave = chave_de(t.documento, t.nif)
    if chave is None:
        return None
    quando = quando or _agora()
    p = db.scalar(select(Pessoa).where(Pessoa.empresa_id == empresa_id, Pessoa.chave == chave))
    if p is None:
        p = Pessoa(empresa_id=empresa_id, chave=chave, documento=t.documento,
                   nif=(chave[4:] if chave.startswith("NIF:") else None), nome=t.nome, origem=origem)
        _aplicar(p, t, so_vazios=False)
        db.add(p)
    else:
        _aplicar(p, t, so_vazios=so_vazios)
    setattr(p, papel, True)
    if p.ultima_utilizacao is None or quando > p.ultima_utilizacao:
        p.ultima_utilizacao = quando
    db.flush()
    return p


def registrar_do_pedido(db: Session, empresa_id: int, pedido: PedidoEmissao, *, origem: str = "emissao",
                        quando: datetime | None = None) -> list[Pessoa]:
    """Todas as pessoas identificadas num pedido: tomador, intermediário,
    destinatário (IBS/CBS) e fornecedores de dedução e de reembolso."""
    pares: list[tuple[Tomador, str]] = []
    if pedido.tomador is not None:
        pares.append((pedido.tomador, "tomador"))
    if pedido.intermediario is not None:
        pares.append((pedido.intermediario, "intermediario"))
    if pedido.ibscbs is not None:
        if pedido.ibscbs.ind_dest == "1" and pedido.ibscbs.destinatario is not None:
            pares.append((pedido.ibscbs.destinatario, "destinatario"))
        pares.extend((d.fornecedor, "fornecedor") for d in pedido.ibscbs.reembolsos if d.fornecedor is not None)
    pares.extend((d.fornecedor, "fornecedor") for d in pedido.valores.deducao_documentos if d.fornecedor is not None)
    gravadas = []
    for t, papel in pares:
        p = upsert(db, empresa_id, t, papel, origem=origem, quando=quando)
        if p is not None:
            gravadas.append(p)
    return gravadas


# ---------------------------------------------------------------------------
# importação do histórico (tarefa `importar_pessoas`)
# ---------------------------------------------------------------------------
LOTE = 200


def _tomador_de_nota(doc: str | None, nome: str | None, *, im: str | None = None, email: str | None = None,
                     fone: str | None = None) -> Tomador | None:
    d = "".join(ch for ch in (doc or "") if ch.isdigit())
    if len(d) not in (11, 14):
        return None
    try:
        return Tomador(documento=d, nome=(nome or "").strip() or "(sem nome)", inscricao_municipal=im,
                       email=email, telefone=fone)
    except ValidationError:
        return None


def importar_historico(db: Session, tarefa: Tarefa | None, *, empresa_id: int | None = None) -> dict:
    """Povoa o cadastro a partir dos pedidos de emissão (payload completo) e das
    notas indexadas (só documento, nome, IM, contato e município). Idempotente:
    rodar de novo não duplica nem retrocede `ultima_utilizacao`."""
    if empresa_id is not None:
        empresas = [db.get(Empresa, empresa_id)]
        if empresas[0] is None:
            raise RuntimeError(f"Empresa {empresa_id} não existe")
    else:
        empresas = list(db.scalars(select(Empresa).where(Empresa.ativo).order_by(Empresa.id)))
    tot = {"empresas": 0, "solicitacoes": 0, "invalidas": 0, "notas": 0, "pessoas": 0}
    antes = db.scalar(select(Pessoa.id).order_by(Pessoa.id.desc()).limit(1)) or 0
    for i, e in enumerate(empresas, 1):
        tot["empresas"] += 1
        # 1) pedidos de emissão: payload completo, em lotes por id
        ultimo = 0
        while True:
            if tarefas.cancelamento_solicitado(db, tarefa):
                return {**tot, "cancelado": True}
            sols = list(db.scalars(select(SolicitacaoEmissao)
                                   .where(SolicitacaoEmissao.empresa_id == e.id, SolicitacaoEmissao.id > ultimo)
                                   .order_by(SolicitacaoEmissao.id).limit(LOTE)))
            if not sols:
                break
            for sol in sols:
                ultimo = sol.id
                try:
                    pedido = PedidoEmissao.model_validate(sol.payload)
                except ValidationError:
                    tot["invalidas"] += 1
                    continue
                registrar_do_pedido(db, e.id, pedido, origem="importacao", quando=sol.criado_em)
                tot["solicitacoes"] += 1
            db.commit()
            tarefas.atualizar(db, tarefa, fase=f"{e.razao_social}: pedidos de emissão", empresa_atual=e.razao_social,
                              indice=i, total_empresas=len(empresas), **{k: tot[k] for k in ("solicitacoes", "notas")})
        # 2) notas indexadas: só o que a nota traz, sem sobrescrever o que já existe
        ultimo = 0
        while True:
            if tarefas.cancelamento_solicitado(db, tarefa):
                return {**tot, "cancelado": True}
            notas = list(db.scalars(select(Nfse).where(Nfse.empresa_id == e.id, Nfse.id > ultimo)
                                    .order_by(Nfse.id).limit(LOTE)))
            if not notas:
                break
            for n in notas:
                ultimo = n.id
                quando = datetime.combine(n.data_emissao, datetime.min.time(), tzinfo=UTC) if n.data_emissao else None
                t = _tomador_de_nota(n.tomador_doc, n.tomador_nome, im=n.tomador_im, email=n.tomador_email,
                                     fone=n.tomador_fone)
                if t is not None:
                    p = upsert(db, e.id, t, "tomador", origem="nota", quando=quando, so_vazios=True)
                    if p is not None and not p.codigo_municipio and n.tomador_municipio:
                        p.codigo_municipio = n.tomador_municipio
                ti = _tomador_de_nota(n.interm_doc, n.interm_nome)
                if ti is not None:
                    upsert(db, e.id, ti, "intermediario", origem="nota", quando=quando, so_vazios=True)
                tot["notas"] += 1
            db.commit()
            tarefas.atualizar(db, tarefa, fase=f"{e.razao_social}: notas indexadas", notas=tot["notas"])
    tot["pessoas"] = int(db.scalar(select(func.count()).select_from(Pessoa).where(Pessoa.id > antes)) or 0)
    tarefas.atualizar(db, tarefa, fase="Concluído", criadas=tot["pessoas"])
    return tot
