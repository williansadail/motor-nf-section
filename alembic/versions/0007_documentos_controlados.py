"""Configuração por CNPJ e captura persistente de DF-e.

Revision ID: 0007
Revises: 0006
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def _empresa():
    return sa.Column("empresa_id", sa.Integer(), sa.ForeignKey("empresas.id"), nullable=False)


def _criado(nome="criado_em"):
    return sa.Column(nome, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.create_table(
        "empresa_documentos_controlados",
        sa.Column("empresa_id", sa.Integer(), sa.ForeignKey("empresas.id"), primary_key=True),
        sa.Column("tipos", postgresql.JSONB(), nullable=False),
        _criado("atualizado_em"),
    )
    # Registra o padrão legado sem modificar sincronizacao_ativa nem pode_emitir.
    op.execute("INSERT INTO empresa_documentos_controlados (empresa_id, tipos) "
               "SELECT id, '[\"nfse\"]'::jsonb FROM empresas")
    op.create_table(
        "dfes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("familia", sa.String(10), nullable=False),
        sa.Column("ambiente", sa.String(20), nullable=False),
        sa.Column("chave_acesso", sa.String(60), nullable=False),
        sa.Column("numero", sa.String(20)),
        sa.Column("serie", sa.String(10)),
        sa.Column("data_emissao", sa.DateTime(timezone=True)),
        sa.Column("emitente_documento", sa.String(14)),
        sa.Column("emitente_nome", sa.String(300)),
        sa.Column("destinatario_documento", sa.String(14)),
        sa.Column("destinatario_nome", sa.String(300)),
        sa.Column("valor_total", sa.Numeric(18, 2)),
        sa.Column("situacao", sa.String(30), nullable=False),
        sa.Column("nivel_informacao", sa.String(15), nullable=False),
        sa.Column("versao_layout", sa.String(15)),
        _criado(), _criado("atualizado_em"),
        sa.UniqueConstraint("familia", "ambiente", "chave_acesso", name="uq_dfe_identidade"),
    )
    op.create_index("ix_dfes_familia_emissao", "dfes", ["familia", "data_emissao"])
    op.create_table(
        "dfe_empresas",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("dfe_id", sa.Integer(), sa.ForeignKey("dfes.id"), nullable=False),
        _empresa(),
        sa.Column("papel", sa.String(30), nullable=False),
        sa.UniqueConstraint("dfe_id", "empresa_id", "papel", name="uq_dfe_empresa_papel"),
    )
    op.create_index("ix_dfe_empresas_dfe_id", "dfe_empresas", ["dfe_id"])
    op.create_index("ix_dfe_empresas_empresa_id", "dfe_empresas", ["empresa_id"])
    op.create_table(
        "dfe_eventos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("dfe_id", sa.Integer(), sa.ForeignKey("dfes.id")),
        _empresa(),
        sa.Column("familia", sa.String(10), nullable=False),
        sa.Column("ambiente", sa.String(20), nullable=False),
        sa.Column("chave_acesso", sa.String(60), nullable=False),
        sa.Column("tipo", sa.String(10), nullable=False),
        sa.Column("sequencia", sa.Integer(), nullable=False),
        sa.Column("protocolo", sa.String(30)),
        sa.Column("data_evento", sa.DateTime(timezone=True)),
        sa.Column("detalhe", postgresql.JSONB()), _criado(),
        sa.UniqueConstraint("empresa_id", "familia", "ambiente", "chave_acesso", "tipo", "sequencia", name="uq_dfe_evento_empresa_identidade"),
    )
    for coluna in ("dfe_id", "empresa_id", "chave_acesso"):
        op.create_index(f"ix_dfe_eventos_{coluna}", "dfe_eventos", [coluna])
    op.create_table(
        "capturas_fiscais",
        sa.Column("id", sa.Integer(), primary_key=True), _empresa(),
        sa.Column("fonte", sa.String(40), nullable=False),
        sa.Column("familia", sa.String(10), nullable=False),
        sa.Column("ambiente", sa.String(20), nullable=False),
        sa.Column("nsu", sa.BigInteger()),
        sa.Column("schema", sa.String(150)),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("conteudo", sa.LargeBinary(), nullable=False),
        sa.Column("codificacao", sa.String(30), nullable=False),
        _criado("capturado_em"),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("erro", sa.Text()),
        sa.Column("dfe_id", sa.Integer(), sa.ForeignKey("dfes.id")),
        sa.Column("evento_id", sa.Integer(), sa.ForeignKey("dfe_eventos.id")),
        sa.UniqueConstraint("empresa_id", "fonte", "ambiente", "nsu", name="uq_captura_empresa_fonte_nsu"),
    )
    op.create_index("ix_capturas_fiscais_empresa_status", "capturas_fiscais", ["empresa_id", "status"])
    op.create_index("ix_captura_empresa_fonte_hash", "capturas_fiscais", ["empresa_id", "fonte", "ambiente", "sha256"])
    op.create_index("ix_capturas_fiscais_dfe_id", "capturas_fiscais", ["dfe_id"])
    op.create_table(
        "cursores_fiscais",
        sa.Column("id", sa.Integer(), primary_key=True), _empresa(),
        sa.Column("fonte", sa.String(40), nullable=False),
        sa.Column("ambiente", sa.String(20), nullable=False),
        sa.Column("documento_consultado", sa.String(14), nullable=False),
        sa.Column("ultimo_nsu", sa.BigInteger(), nullable=False),
        sa.Column("max_nsu", sa.BigInteger(), nullable=False),
        sa.Column("proxima_consulta_em", sa.DateTime(timezone=True)),
        sa.Column("ultimo_codigo", sa.String(10)),
        sa.Column("ultimo_erro", sa.Text()),
        sa.Column("ultima_consulta_em", sa.DateTime(timezone=True)),
        sa.Column("lease_token", sa.String(64)),
        sa.Column("lease_ate", sa.DateTime(timezone=True)),
        _criado("atualizado_em"),
        sa.UniqueConstraint("empresa_id", "fonte", "ambiente", "documento_consultado", name="uq_cursor_fiscal_fluxo"),
    )
    op.create_index("ix_cursores_fiscais_empresa_id", "cursores_fiscais", ["empresa_id"])


def downgrade() -> None:
    # O downgrade remove apenas as estruturas novas; o acervo NFS-e é preservado.
    op.drop_table("cursores_fiscais")
    op.drop_table("capturas_fiscais")
    op.drop_table("dfe_eventos")
    op.drop_table("dfe_empresas")
    op.drop_table("dfes")
    op.drop_table("empresa_documentos_controlados")
