"""Importa todos os modelos para que Base.metadata esteja completa
(Alembic autogenerate, create_all em testes)."""
from ..db import Base
from .cadastro import (
    AMBIENTES_EMISSAO,
    MODOS_ACESSO,
    ORIGENS_PESSOA,
    PAPEIS_PESSOA,
    REGIMES,
    Certificado,
    Empresa,
    ParametroMunicipio,
    Pessoa,
    ServicoAutorizado,
)
from .documentos import (
    CapturaFiscal,
    ConsultaFiscal,
    CursorFiscal,
    Dfe,
    DfeEmpresa,
    DfeEvento,
    EmpresaDocumentosControlados,
)
from .emissao import (
    STATUS_EMISSAO,
    STATUS_PEDIDO_EVENTO,
    STATUS_SOLICITACAO,
    DpsSequencial,
    Emissao,
    EmissaoLog,
    PedidoEvento,
    RascunhoEmissao,
    SolicitacaoEmissao,
)
from .fiscal import ORIGENS, SITUACOES, DocumentoFiscal, EventoNfse, MonitorEvento, Nfse
from .operacao import (
    STATUS_TAREFA,
    TIPOS_TAREFA,
    Configuracao,
    LogSync,
    NsuCursor,
    Tarefa,
    WorkerHeartbeat,
)
from .seguranca import ApiKey, Auditoria, Notificacao, Sessao, Usuario

__all__ = [
    "Base",
    # constantes
    "AMBIENTES_EMISSAO", "MODOS_ACESSO", "REGIMES", "PAPEIS_PESSOA", "ORIGENS_PESSOA",
    "STATUS_EMISSAO", "STATUS_PEDIDO_EVENTO", "STATUS_SOLICITACAO",
    "ORIGENS", "SITUACOES", "STATUS_TAREFA", "TIPOS_TAREFA",
    # cadastro
    "Empresa", "Certificado", "ServicoAutorizado", "ParametroMunicipio", "Pessoa",
    # fiscal
    "Nfse", "EventoNfse", "DocumentoFiscal", "MonitorEvento",
    "Dfe", "DfeEmpresa", "DfeEvento", "CapturaFiscal", "CursorFiscal", "ConsultaFiscal", "EmpresaDocumentosControlados",
    # emissão
    "DpsSequencial", "SolicitacaoEmissao", "Emissao", "EmissaoLog", "PedidoEvento", "RascunhoEmissao",
    # operação
    "Tarefa", "LogSync", "NsuCursor", "WorkerHeartbeat", "Configuracao",
    # segurança
    "Usuario", "Sessao", "ApiKey", "Auditoria", "Notificacao",
]
