"""Cadastro: empresas (ex-clientes do buscador), certificados, serviços
autorizados e parâmetros municipais."""
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    false,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..db import Base
from ._base import AtualizadoEm, CriadoEm, TimestampOpc

REGIMES = ("mei", "simples", "presumido", "real")
MODOS_ACESSO = ("certificado_proprio", "procuracao_escritorio")
AMBIENTES_EMISSAO = ("producao", "producao_restrita")
PAPEIS_PESSOA = ("tomador", "intermediario", "destinatario", "fornecedor")
ORIGENS_PESSOA = ("manual", "emissao", "nota", "importacao", "cartao_cnpj")


class Empresa(Base):
    __tablename__ = "empresas"

    id: Mapped[int] = mapped_column(primary_key=True)
    cnpj: Mapped[str] = mapped_column(String(14), unique=True, index=True)
    razao_social: Mapped[str] = mapped_column(String(255))
    municipio: Mapped[str | None] = mapped_column(String(120))
    uf: Mapped[str | None] = mapped_column(String(2))
    # endereço como no cartão CNPJ (município/UF acima completam o conjunto)
    cep: Mapped[str | None] = mapped_column(String(8))
    logradouro: Mapped[str | None] = mapped_column(String(255))
    numero: Mapped[str | None] = mapped_column(String(60))
    complemento: Mapped[str | None] = mapped_column(String(156))
    bairro: Mapped[str | None] = mapped_column(String(120))
    regime: Mapped[str | None] = mapped_column(String(30))            # mei|simples|presumido|real
    regime_apuracao_sn: Mapped[str | None] = mapped_column(String(1))  # regApTribSN: 1 tudo pelo SN, 2 ISS fora, 3 tudo fora
    regime_especial: Mapped[str] = mapped_column(String(1), default="0")  # regEspTrib: 0 nenhum, 1 coop, 4 notário, 5 autônomo, 9 outros
    telefone: Mapped[str | None] = mapped_column(String(20))            # prest/fone (DDD+número, só dígitos)
    email: Mapped[str | None] = mapped_column(String(80))               # prest/email
    modo_acesso: Mapped[str] = mapped_column(String(30), default="certificado_proprio")
    sincronizacao_ativa: Mapped[bool] = mapped_column(Boolean, default=False)
    status_onboarding: Mapped[str] = mapped_column(String(30), default="pendente_certificado")
    # emissão: opt-in explícito; ambiente é POR EMPRESA (restrita até homologar)
    pode_emitir: Mapped[bool] = mapped_column(Boolean, default=False)
    codigo_municipio: Mapped[str | None] = mapped_column(String(7))
    inscricao_municipal: Mapped[str | None] = mapped_column(String(20))
    # prest/IM só vai na DPS quando o município tem informações complementares no
    # CNC NFS-e; informar sem isso é rejeição E0120. Padrão: não enviar.
    informar_im: Mapped[bool] = mapped_column(Boolean, default=False)
    ambiente_emissao: Mapped[str] = mapped_column(String(20), default="producao_restrita")
    emissao_simulada: Mapped[bool] = mapped_column(Boolean, default=False)
    serie_dps: Mapped[str] = mapped_column(String(5), default="1")
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[CriadoEm]
    atualizado_em: Mapped[AtualizadoEm]

    certificado: Mapped["Certificado | None"] = relationship(back_populates="empresa", uselist=False)
    servicos: Mapped[list["ServicoAutorizado"]] = relationship(back_populates="empresa",
                                                               cascade="all, delete-orphan")
    pessoas: Mapped[list["Pessoa"]] = relationship(back_populates="empresa",
                                                   cascade="all, delete-orphan")


class Pessoa(Base):
    """Cadastro de pessoas da empresa emitente: tomadores, intermediários,
    destinatários (IBS/CBS) e fornecedores (dedução/reembolso). Uma linha por
    CPF/CNPJ ou NIF (`chave`), com vários papéis. Alimentado à mão, pela emissão
    (upsert ao enfileirar) e pela importação do histórico. Quem só tem
    `cNaoNIF` não tem identidade e não entra no cadastro."""
    __tablename__ = "pessoas"
    __table_args__ = (UniqueConstraint("empresa_id", "chave", name="uq_pessoa_empresa_chave"),
                      Index("ix_pessoas_empresa_nome", "empresa_id", "nome"))

    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    chave: Mapped[str] = mapped_column(String(60))          # documento (dígitos) ou "NIF:<nif>"
    documento: Mapped[str | None] = mapped_column(String(14))
    nif: Mapped[str | None] = mapped_column(String(40))
    nome: Mapped[str] = mapped_column(String(300))
    nome_fantasia: Mapped[str | None] = mapped_column(String(300))
    inscricao_municipal: Mapped[str | None] = mapped_column(String(15))
    email: Mapped[str | None] = mapped_column(String(80))
    telefone: Mapped[str | None] = mapped_column(String(20))
    # endereço (mesmo desenho de emissor.payload.Endereco: nacional ou exterior)
    logradouro: Mapped[str | None] = mapped_column(String(255))
    numero: Mapped[str | None] = mapped_column(String(60))
    complemento: Mapped[str | None] = mapped_column(String(156))
    bairro: Mapped[str | None] = mapped_column(String(60))
    codigo_municipio: Mapped[str | None] = mapped_column(String(7))
    cep: Mapped[str | None] = mapped_column(String(8))
    pais: Mapped[str | None] = mapped_column(String(2))
    codigo_postal: Mapped[str | None] = mapped_column(String(11))
    cidade: Mapped[str | None] = mapped_column(String(60))
    estado: Mapped[str | None] = mapped_column(String(60))
    # papéis (uma pessoa pode ter vários)
    tomador: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    intermediario: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    destinatario: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    fornecedor: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    observacoes: Mapped[str | None] = mapped_column(Text)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true(), nullable=False)
    origem: Mapped[str] = mapped_column(String(15), default="manual")
    ultima_utilizacao: Mapped[TimestampOpc]
    criado_em: Mapped[CriadoEm]
    atualizado_em: Mapped[AtualizadoEm]

    empresa: Mapped[Empresa] = relationship(back_populates="pessoas")

    @property
    def tipo_pessoa(self) -> str:
        if self.nif:
            return "exterior"
        return "PJ" if len(self.documento or "") == 14 else "PF"

    @property
    def papeis(self) -> list[str]:
        return [p for p in PAPEIS_PESSOA if getattr(self, p)]


class Certificado(Base):
    __tablename__ = "certificados"

    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), unique=True)
    tipo: Mapped[str] = mapped_column(String(20), default="e-CNPJ A1")
    titular: Mapped[str | None] = mapped_column(String(255))        # CN do certificado
    titular_cnpj: Mapped[str | None] = mapped_column(String(14))    # informado no cadastro
    emitido_para_cnpj: Mapped[str | None] = mapped_column(String(14))  # extraído do X.509
    validade: Mapped[date] = mapped_column(Date)
    vault_ref: Mapped[str] = mapped_column(String(80))
    uso: Mapped[str] = mapped_column(String(30), default="consulta")  # consulta | consulta_e_emissao
    impressao_digital: Mapped[str | None] = mapped_column(String(64))
    assinatura_perfil: Mapped[str | None] = mapped_column(String(10))  # sha256 | sha1 (doctor)
    criado_em: Mapped[CriadoEm]

    empresa: Mapped[Empresa] = relationship(back_populates="certificado")

    @property
    def dias_para_vencer(self) -> int:
        return (self.validade - date.today()).days


class ServicoAutorizado(Base):
    __tablename__ = "servicos_autorizados"
    __table_args__ = (UniqueConstraint("empresa_id", "codigo_tributacao_nacional",
                                       name="uq_servico_empresa_codigo"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    codigo_tributacao_nacional: Mapped[str] = mapped_column(String(6))     # cTribNac
    codigo_tributacao_municipal: Mapped[str | None] = mapped_column(String(20))  # cTribMun
    descricao: Mapped[str | None] = mapped_column(String(255))
    criado_em: Mapped[CriadoEm]

    empresa: Mapped[Empresa] = relationship(back_populates="servicos")


class ParametroMunicipio(Base):
    """Convênio e regras do município (prazos de cancelamento/substituição,
    exigência de cTribMun) — preenchido pelo health-check (doctor)."""
    __tablename__ = "parametros_municipio"

    codigo_municipio: Mapped[str] = mapped_column(String(7), primary_key=True)
    nome: Mapped[str | None] = mapped_column(String(120))
    uf: Mapped[str | None] = mapped_column(String(2))
    conveniado: Mapped[bool | None] = mapped_column(Boolean)
    data_convenio: Mapped[date | None] = mapped_column(Date)
    prazo_cancelamento_dias: Mapped[int | None]
    prazo_substituicao_dias: Mapped[int | None]
    exige_ctrib_mun: Mapped[bool | None] = mapped_column(Boolean)
    perfil_assinatura: Mapped[str | None] = mapped_column(String(10))
    dados_brutos: Mapped[dict | None] = mapped_column(JSONB)
    consultado_em: Mapped[TimestampOpc]
    atualizado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
