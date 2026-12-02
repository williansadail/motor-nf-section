"""Importa o banco SQLite e o cofre do motor-emissor/buscador (v0.x) para a
plataforma.

    python -m scripts.importar_legado --sqlite <data/nfse.db> --vault-antigo <data/vault> \
        [--master-key-antiga <data/vault/.master_key>] [--storage-origem <data/storage>]

- clientes -> empresas, com IDs preservados; certificados são re-encriptados com a
  master key nova; nsu_cursor, servicos_autorizados, dps_sequencial (ambiente
  'producao'), emissoes/emissao_log/solicitacoes/log_sync copiados.
- nfse e eventos NÃO são copiados: os XMLs do storage são copiados para o
  volume e a reindexação (fase F2) reconstrói o índice com o parser novo.
"""
import argparse
import json
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from cryptography.fernet import Fernet
from sqlalchemy import text

from plataforma.core import cofre
from plataforma.core.config import get_settings
from plataforma.core.db import session_scope
from plataforma.core.modelos import (
    Certificado,
    DpsSequencial,
    Emissao,
    EmissaoLog,
    Empresa,
    LogSync,
    NsuCursor,
    ServicoAutorizado,
    SolicitacaoEmissao,
)


def _linhas(con: sqlite3.Connection, tabela: str) -> list[dict]:
    try:
        cur = con.execute(f"SELECT * FROM {tabela}")
    except sqlite3.OperationalError:
        return []
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def _ts(v: str | None):
    """Timestamps do SQLite antigo eram UTC naive (datetime.utcnow)."""
    if not v:
        return None
    return datetime.fromisoformat(v).replace(tzinfo=UTC)


def _regime(v: str | None) -> str | None:
    if not v:
        return None
    v = v.strip().lower()
    return {"mei": "mei", "simples": "simples", "presumido": "presumido", "real": "real"}.get(v, v)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sqlite", required=True, type=Path)
    ap.add_argument("--vault-antigo", required=True, type=Path)
    ap.add_argument("--master-key-antiga", type=Path,
                    help="arquivo .master_key do cofre antigo (padrão: <vault-antigo>/.master_key)")
    ap.add_argument("--storage-origem", type=Path, help="copia data/storage/** para o storage novo")
    args = ap.parse_args()

    arq_chave = args.master_key_antiga or (args.vault_antigo / ".master_key")
    f_antigo = Fernet(arq_chave.read_bytes().strip()) if arq_chave.exists() else None
    con = sqlite3.connect(str(args.sqlite))
    resumo: dict[str, int] = {}
    avisos: list[str] = []

    with session_scope() as db:
        for c in _linhas(con, "clientes"):
            db.add(Empresa(id=c["id"], cnpj=c["cnpj"], razao_social=c["razao_social"],
                           municipio=c.get("municipio"), uf=c.get("uf"), regime=_regime(c.get("regime")),
                           modo_acesso=c.get("modo_acesso") or "certificado_proprio",
                           sincronizacao_ativa=bool(c.get("sincronizacao_ativa")),
                           status_onboarding=c.get("status_onboarding") or "pendente_certificado",
                           pode_emitir=bool(c.get("pode_emitir")),
                           codigo_municipio=c.get("codigo_municipio"),
                           inscricao_municipal=c.get("inscricao_municipal"),
                           ambiente_emissao="producao_restrita"))
            resumo["empresas"] = resumo.get("empresas", 0) + 1
        db.flush()

        for c in _linhas(con, "certificados"):
            ref = c["vault_ref"]
            arq_pfx, arq_pwd = args.vault_antigo / f"{ref}.pfx.enc", args.vault_antigo / f"{ref}.pwd.enc"
            if f_antigo is None or not (arq_pfx.exists() and arq_pwd.exists()):
                avisos.append(f"certificado da empresa {c['cliente_id']} (vault_ref {ref}) não está no cofre "
                              f"antigo — reenvie o .pfx pelo painel (Empresas → certificado)")
                continue
            pfx = f_antigo.decrypt(arq_pfx.read_bytes())
            pwd = f_antigo.decrypt(arq_pwd.read_bytes()).decode()
            d = cofre.dados_certificado(pfx, pwd)
            novo_ref = cofre.guardar_certificado(pfx, pwd)
            db.add(Certificado(id=c["id"], empresa_id=c["cliente_id"], tipo=c.get("tipo") or "e-CNPJ A1",
                               titular=d.titular, titular_cnpj=c.get("titular_cnpj"),
                               emitido_para_cnpj=d.documento or None, validade=d.validade,
                               vault_ref=novo_ref, uso=c.get("uso") or "consulta",
                               impressao_digital=d.impressao_digital,
                               assinatura_perfil="sha1" if "sha1" in d.algoritmo_assinatura.lower() else "sha256"))
            resumo["certificados"] = resumo.get("certificados", 0) + 1

        for c in _linhas(con, "nsu_cursor"):
            db.add(NsuCursor(id=c["id"], empresa_id=c["cliente_id"], ultimo_nsu=c["ultimo_nsu"] or 0))
            resumo["nsu_cursor"] = resumo.get("nsu_cursor", 0) + 1

        for s in _linhas(con, "servicos_autorizados"):
            db.add(ServicoAutorizado(id=s["id"], empresa_id=s["cliente_id"],
                                     codigo_tributacao_nacional=s["codigo_tributacao_nacional"],
                                     codigo_tributacao_municipal=s.get("codigo_tributacao_municipal"),
                                     descricao=s.get("descricao")))
            resumo["servicos"] = resumo.get("servicos", 0) + 1

        for s in _linhas(con, "dps_sequencial"):
            db.add(DpsSequencial(id=s["id"], empresa_id=s["cliente_id"], serie=s.get("serie") or "1",
                                 ambiente="producao", ultimo_numero=s["ultimo_numero"] or 0))
            resumo["dps_sequencial"] = resumo.get("dps_sequencial", 0) + 1

        for e in _linhas(con, "emissoes"):
            db.add(Emissao(id=e["id"], empresa_id=e["cliente_id"], serie_dps=e.get("serie_dps") or "1",
                           numero_dps=e["numero_dps"], id_dps=e.get("id_dps"),
                           idempotency_key=e.get("idempotency_key"), status=e.get("status") or "erro",
                           payload=json.loads(e["payload"]) if e.get("payload") else None,
                           xml_dps_path=e.get("xml_dps_path"), xml_nfse_path=e.get("xml_nfse_path"),
                           chave_acesso=e.get("chave_acesso"), ambiente=e.get("ambiente") or "producao",
                           mensagem_erro=e.get("mensagem_erro"), tentativas=e.get("tentativas") or 0))
            resumo["emissoes"] = resumo.get("emissoes", 0) + 1
        db.flush()
        for l_ in _linhas(con, "emissao_log"):
            db.add(EmissaoLog(id=l_["id"], emissao_id=l_["emissao_id"], fase=l_.get("fase") or "",
                              detalhe=l_.get("detalhe")))
        for s in _linhas(con, "solicitacoes_emissao"):
            mapa = {"pendente": "na_fila", "processando": "na_fila", "concluida": "autorizada", "erro": "erro"}
            db.add(SolicitacaoEmissao(id=s["id"], canal=s.get("canal") or "painel", empresa_id=s["cliente_id"],
                                      payload=json.loads(s["payload"]) if s.get("payload") else {},
                                      status=mapa.get(s.get("status"), "erro"), erro=s.get("erro"),
                                      emissao_id=s.get("emissao_id")))
        for l_ in _linhas(con, "log_sync"):
            db.add(LogSync(id=l_["id"], empresa_id=l_["cliente_id"], notas_novas=l_.get("notas_novas") or 0,
                           sucesso=bool(l_.get("sucesso")), erro=l_.get("erro"),
                           inicio=_ts(l_.get("inicio")), fim=_ts(l_.get("fim"))))
            resumo["log_sync"] = resumo.get("log_sync", 0) + 1
        db.flush()

        for tabela in ("empresas", "certificados", "nsu_cursor", "servicos_autorizados",
                       "dps_sequencial", "emissoes", "emissao_log", "solicitacoes_emissao", "log_sync"):
            db.execute(text(f"SELECT setval(pg_get_serial_sequence('{tabela}','id'), "
                            f"COALESCE((SELECT MAX(id) FROM {tabela}), 0) + 1, false)"))

    if args.storage_origem:
        destino = get_settings().storage_dir
        n = 0
        for xml in args.storage_origem.glob("*/*/*/*.xml"):
            rel = xml.relative_to(args.storage_origem)
            alvo = destino / rel
            alvo.parent.mkdir(parents=True, exist_ok=True)
            if not alvo.exists():
                shutil.copy2(xml, alvo)
                n += 1
        resumo["xmls_copiados"] = n

    print("Importação concluída:", json.dumps(resumo, ensure_ascii=False))
    for a in avisos:
        print("AVISO:", a)
    print("Próximo passo: rodar a reindexação (F2) para reconstruir a tabela nfse a partir do storage.")


if __name__ == "__main__":
    main()
