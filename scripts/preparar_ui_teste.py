"""Prepara SOMENTE o banco nfse_ui do Compose de aceite, com dados sintéticos.

Não importa XMLs, certificados, segredos nem cadastros da instância de uso.
Idempotente: reiniciar o ambiente preserva os dados e o feedback do teste.
"""
import os
import secrets
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.engine import make_url

from plataforma.core import auth
from plataforma.core.config import get_settings
from plataforma.core.db import session_scope
from plataforma.core.modelos import (
    Auditoria,
    Configuracao,
    Emissao,
    EmissaoLog,
    Empresa,
    EventoNfse,
    Nfse,
    Pessoa,
    SolicitacaoEmissao,
    Tarefa,
    Usuario,
)

EMAIL_TESTE = "teste-ui@section.com.br"
SENHA_TESTE = "Teste-UI-2026!"  # Conta demonstrativa, exclusivamente na base sintética isolada.


def main() -> None:
    s = get_settings()
    url = make_url(s.database_url)
    if not s.ui_teste or url.database != "nfse_ui" or url.host != "postgres":
        raise RuntimeError("Preparação permitida apenas no banco nfse_ui do Compose de teste")
    s.criar_diretorios()
    chave = Path(s.master_key_file)
    if not chave.exists():
        chave.write_bytes(Fernet.generate_key())
        os.chmod(chave, 0o600)
    command.upgrade(Config("alembic.ini"), "head")
    with session_scope() as db:
        if db.scalar(select(Usuario).where(Usuario.email == EMAIL_TESTE)) is None:
            auth.criar_usuario(db, EMAIL_TESTE, "Avaliador de UI", SENHA_TESTE, "operador")
        if db.scalar(select(Empresa.id).limit(1)) is not None:
            print("Ambiente de UI já preparado; dados preservados")
            return
        empresas = [
            Empresa(cnpj="00000000000100", razao_social="Empresa Fictícia Aurora", municipio="Belo Horizonte", uf="MG", codigo_municipio="3106200", regime="simples"),
            Empresa(cnpj="00000000000200", razao_social="Empresa Fictícia Horizonte", municipio="São Paulo", uf="SP", codigo_municipio="3550308", regime="simples"),
        ]
        db.add_all(empresas)
        db.flush()
        for i in range(1, 241):
            e = empresas[(i-1) % 2]
            valor = Decimal(100+i*7)
            db.add(Nfse(
                chave_acesso=str(i).zfill(50), empresa_id=e.id, numero=str(1000+i),
                situacao=("autorizada", "cancelada", "substituida")[i % 3],
                ambiente="producao_restrita" if i % 10 == 0 else "producao",
                data_emissao=date(2026, 10, 16)-timedelta(days=i % 60),
                data_competencia=date(2026, 9 if i % 2 else 10, 1),
                prestador_cnpj=e.cnpj, prestador_nome=e.razao_social,
                tomador_doc=str(i).zfill(11), tomador_nome=f"Cliente Fictício {i:03d}",
                ator="prestador", origem="reindex", xml_versao="1.01",
                discriminacao=f"Consultoria demonstrativa {i:03d}. Registro fictício para avaliação da interface, sem validade fiscal.",
                valor_servico=valor, valor_iss=valor*Decimal("0.02"),
                valor_liquido=valor, base_calculo=valor, aliquota_iss=Decimal("2"),
                municipio_incidencia=e.codigo_municipio,
            ))
    print("Ambiente de UI preparado: 2 empresas e 240 notas fictícias; sem arquivos fiscais")


def completar_listagens() -> None:
    s = get_settings()
    url = make_url(s.database_url)
    if not s.ui_teste or url.database != "nfse_ui" or url.host != "postgres":
        raise RuntimeError("Complemento permitido apenas no banco nfse_ui do Compose de teste")
    with session_scope() as db:
        if db.get(Configuracao, "ui_listagens_seed_v1"):
            return
        avaliador = db.scalar(select(Usuario).where(Usuario.email == EMAIL_TESTE))
        avaliador.papel = "admin"  # A conta demonstrativa também avalia a listagem de usuários.
        empresas = list(db.scalars(select(Empresa).order_by(Empresa.id)))
        for i in range(1, 61):
            db.add(Empresa(cnpj=f"{90000000000000+i:014d}", razao_social=f"Emitente Fictício {i:03d}", regime="simples"))
        hash_inativos = auth.hash_senha(secrets.token_urlsafe(32))
        agora = datetime.now(UTC)
        notas = list(db.scalars(select(Nfse).order_by(Nfse.id)))
        resultados = [{"empresa_id": i, "empresa": f"Emitente Fictício {i:03d}", "cnpj": f"{90000000000000+i:014d}", "sucesso": True, "novas": i, "eventos": 0} for i in range(1,61)]
        for i in range(1, 81):
            for e in empresas[:2]:
                db.add(Pessoa(empresa_id=e.id, chave=f"{i:011d}", documento=f"{i:011d}", nome=f"Pessoa Fictícia {i:03d}", tomador=True, ativo=True, origem="manual"))
        for i in range(1, 61):
            db.add(Usuario(email=f"usuario-ficticio-{i:03d}@example.com", nome=f"Usuário Fictício {i:03d}", senha_hash=hash_inativos, papel="operador", ativo=False))
            db.add(Tarefa(tipo="sync_carteira", status="concluida", progresso={"fase": f"Demonstração {i:03d}: consulta fictícia concluída"}, parametros={}, resultado={"empresas": resultados}, iniciado_em=agora-timedelta(minutes=i), fim_em=agora-timedelta(minutes=i-1)))
            nota = notas[0] if i <= 35 else notas[i]
            db.add(EventoNfse(chave_acesso=nota.chave_acesso, empresa_id=nota.empresa_id, tipo_evento="101101", n_seq_evento=i, origem="reindex", status="ignorado", detalhe={"motivo":f"Evento fictício {i:03d} para teste da listagem"}))
            db.add(Auditoria(acao="ui_teste.listagem", usuario_id=avaliador.id, entidade="demonstracao", entidade_id=str(i), depois={"mensagem":f"Registro sintético {i:03d}"}))
            payload = {"competencia":"2026-10-01", "tomador":{"documento":f"{i:011d}","nome":f"Cliente Fictício {i:03d}"}, "servico":{"codigo_tributacao_nacional":"010101","descricao":"Serviço fictício para teste"},"valores":{"valor_servico":100+i}}
            em = Emissao(empresa_id=empresas[0].id, numero_dps=i, ambiente="simulado", status="simulada", payload=payload)
            db.add(em)
            db.flush()
            db.add(SolicitacaoEmissao(empresa_id=empresas[0].id, usuario_id=avaliador.id, emissao_id=em.id, payload=payload, status="simulada", canal="teste"))
            if i == 1:
                for etapa in range(1,41):
                    db.add(EmissaoLog(emissao_id=em.id, fase="simulada", detalhe=f"Etapa fictícia {etapa:03d}"))
        db.add(Configuracao(chave="ui_listagens_seed_v1", valor={"dados":"fictícios"}))
    print("Listagens de aceite ampliadas com dados sintéticos; conta de teste com perfil administrador")


def completar_resultados() -> None:
    s = get_settings()
    url = make_url(s.database_url)
    if not s.ui_teste or url.database != "nfse_ui" or url.host != "postgres":
        raise RuntimeError("Resultados demonstrativos permitidos apenas no banco nfse_ui")
    with session_scope() as db:
        if db.get(Configuracao, "ui_resultados_seed_v1"):
            return
        empresas = list(db.scalars(select(Empresa).order_by(Empresa.id).limit(2)))
        def item(e, sucesso):
            return {"empresa_id": e.id, "empresa": e.razao_social, "cnpj": e.cnpj,
                    "sucesso": sucesso, "novas": 3 if sucesso else 0, "eventos": 0,
                    "erro": None if sucesso else "Conexão fictícia indisponível. Verifique a conexão e tente novamente."}
        agora = datetime.now(UTC)
        cenarios = [
            ("concluida", [item(e, True) for e in empresas]),
            ("cancelada", [item(empresas[0], True)]),
            ("concluida", [item(e, False) for e in empresas]),
            ("concluida", [item(empresas[0], True), item(empresas[1], False)]),
        ]
        for status, resultados in cenarios:
            db.add(Tarefa(tipo="sync_carteira", status=status, parametros={"demonstracao":"ciclo2"},
                          progresso={"fase":"Falhou", "total_empresas":2}, resultado={"empresas":resultados},
                          iniciado_em=agora, fim_em=agora))
        db.add(Configuracao(chave="ui_resultados_seed_v1", valor={"dados":"fictícios"}))
    print("Cenários de sucesso, interrupção, falha e resultado parcial preparados")


def completar_recuperacao() -> None:
    s = get_settings()
    url = make_url(s.database_url)
    if not s.ui_teste or url.database != "nfse_ui" or url.host != "postgres":
        raise RuntimeError("Recuperação demonstrativa permitida apenas no banco nfse_ui")
    from plataforma.core import cofre
    from plataforma.core.modelos import Certificado
    from tests.certs import gerar_pfx

    with session_scope() as db:
        if db.get(Configuracao, "ui_recuperacao_seed_v1"):
            return
        e = Empresa(cnpj="00000000009900", razao_social="Recuperação Fictícia — Teste de Nova Tentativa",
                    sincronizacao_ativa=True, ativo=True)
        db.add(e)
        db.flush()
        senha = secrets.token_urlsafe(24)
        pfx = gerar_pfx(cnpj=e.cnpj, senha=senha, nome="CERTIFICADO AUTOASSINADO SEM VALIDADE FISCAL")
        dados = cofre.dados_certificado(pfx, senha)
        db.add(Certificado(empresa_id=e.id, validade=dados.validade, titular=dados.titular,
                           vault_ref=cofre.guardar_certificado(pfx, senha)))
        anteriores = list(db.scalars(select(Empresa).where(Empresa.id != e.id).order_by(Empresa.id).limit(2)))
        resultados = [{"empresa_id": e.id, "empresa": e.razao_social, "cnpj": e.cnpj, "sucesso":False,
                       "novas":0, "eventos":0, "erro":"Falha de rede após 3 tentativas: conexão fictícia"}]
        resultados.extend({"empresa_id": a.id, "empresa":a.razao_social, "cnpj":a.cnpj,
                           "sucesso":i == 0, "novas":0, "eventos":0,
                           "erro":None if i == 0 else "Empresa sem e-CNPJ A1 no cofre — onboarding pendente"}
                          for i, a in enumerate(anteriores))
        agora = datetime.now(UTC)
        db.add(Tarefa(tipo="sync_carteira", status="concluida", parametros={"demonstracao":"recuperacao-ciclo2.3"},
                      resultado={"empresas":resultados}, progresso={"total_empresas":len(resultados)},
                      iniciado_em=agora, fim_em=agora))
        db.add(Configuracao(chave="ui_recuperacao_seed_v1", valor={"dados":"fictícios", "certificado":"autoassinado local"}))
    print("Recuperação preparada com certificado autoassinado fictício; ambiente sem worker e sem conexão ao ADN")


def completar_aceite_recuperacao() -> None:
    """Reserva um cenário independente do usado na verificação do navegador."""
    s = get_settings()
    url = make_url(s.database_url)
    if not s.ui_teste or url.database != "nfse_ui" or url.host != "postgres":
        raise RuntimeError("Aceite permitido apenas no banco nfse_ui")
    with session_scope() as db:
        if db.get(Configuracao, "ui_recuperacao_aceite_v1"):
            return
        original = db.scalar(select(Tarefa).where(
            Tarefa.parametros["demonstracao"].as_string() == "recuperacao-ciclo2.3").order_by(Tarefa.id))
        if original is None:
            raise RuntimeError("Cenário de recuperação não preparado")
        agora = datetime.now(UTC)
        t = Tarefa(tipo="sync_carteira", status="concluida", parametros={"demonstracao":"aceite-humano-ciclo2.3"},
                   resultado=original.resultado, progresso=original.progresso, iniciado_em=agora, fim_em=agora)
        db.add(t)
        db.flush()
        db.add(Configuracao(chave="ui_recuperacao_aceite_v1",valor={"tarefa_id":t.id,"dados":"fictícios"}))
    print("Cenário independente de recuperação reservado para aceite humano")


def completar_rascunhos() -> None:
    s = get_settings()
    url = make_url(s.database_url)
    if not s.ui_teste or url.database != "nfse_ui" or url.host != "postgres":
        raise RuntimeError("Rascunhos fictícios permitidos apenas no banco nfse_ui")
    from uuid import uuid4

    from plataforma.core.modelos import RascunhoEmissao

    with session_scope() as db:
        if db.get(Configuracao,"ui_rascunhos_seed_v1"):
            return
        usuario=db.scalar(select(Usuario).where(Usuario.email == EMAIL_TESTE))
        empresas=list(db.scalars(select(Empresa).order_by(Empresa.id).limit(2)))
        for i in range(1,34):
            e=empresas[i % len(empresas)]
            db.add(RascunhoEmissao(usuario_id=usuario.id,empresa_id=e.id,chave_cliente=uuid4(),
                                  titulo=f"Rascunho Fictício {i:03d}",
                                  conteudo={"p":{"competencia":"2026-09-15","servico":{"descricao":f"Serviço fictício em preparação {i:03d}"},"valores":{"valor_servico":"125,50"}},"comEndereco":True},
                                  arquivado_em=datetime.now(UTC) if i>30 else None))
        db.add(Configuracao(chave="ui_rascunhos_seed_v1",valor={"dados":"fictícios","formato":1}))
    print("30 rascunhos e 3 arquivados fictícios preparados para aceite humano")


def completar_conferencia() -> None:
    s = get_settings()
    url = make_url(s.database_url)
    if not s.ui_teste or url.database != "nfse_ui" or url.host != "postgres":
        raise RuntimeError("Conferência fictícia permitida apenas no banco nfse_ui")
    from uuid import uuid4

    from plataforma.core.modelos import RascunhoEmissao, ServicoAutorizado

    with session_scope() as db:
        if db.get(Configuracao, "ui_conferencia_seed_v1"):
            return
        usuario = db.scalar(select(Usuario).where(Usuario.email == EMAIL_TESTE))
        empresa = Empresa(cnpj="00000000008800", razao_social="Conferência Fictícia — Somente Simulação",
                          codigo_municipio="3106200", municipio="Belo Horizonte", uf="MG", regime="simples",
                          pode_emitir=True, emissao_simulada=True, sincronizacao_ativa=False)
        db.add(empresa)
        db.flush()
        servico = ServicoAutorizado(empresa_id=empresa.id, codigo_tributacao_nacional="010101",
                                   descricao="Serviço fictício para conferência")
        db.add(servico)
        db.flush()
        db.add(RascunhoEmissao(usuario_id=usuario.id, empresa_id=empresa.id, chave_cliente=uuid4(),
                              titulo="Conferência fictícia — preenchimento completo",
                              conteudo={"servicoId": str(servico.id), "p": {
                                  "servico": {"codigo_tributacao_nacional": "010101", "descricao": "Serviço fictício para conferir a interface, sem transmissão fiscal."},
                                  "valores": {"valor_servico": "250.00"},
                                  "total_tributos": {"modo": "percentual_sn", "percentual_sn": "6"}}}))
        db.add(Configuracao(chave="ui_conferencia_seed_v1", valor={"dados": "fictícios", "empresa_id": empresa.id}))
    print("Preenchimento completo de conferência preparado, exclusivamente simulado")


if __name__ == "__main__":
    main()
    completar_listagens()
    completar_resultados()
    completar_recuperacao()
    completar_aceite_recuperacao()
    completar_rascunhos()
    completar_conferencia()
