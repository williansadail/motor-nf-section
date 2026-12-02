"""Health-check por empresa (inspirado no nfse-doctor, MIT):

  1. abre o e-CNPJ do cofre e confere validade, CNPJ do titular e perfil de assinatura;
  2. faz o handshake mTLS com o ADN (produção) — `GET /DFe/{nsu alto}`: 404 = fim da
     fila (autenticou), 403 = certificado/procuração recusados;
  3. (F3) testa as duas variantes de URL do SEFIN em produção restrita.

    python -m scripts.doctor [--empresa ID] [--json]
"""
import argparse
import json
from datetime import date

from sqlalchemy import select

from plataforma.core import cofre
from plataforma.core.config import get_settings
from plataforma.core.db import session_scope
from plataforma.core.modelos import Empresa
from plataforma.core.mtls import sessao_mtls


def _checar_adn(pfx: bytes, senha: str, cnpj_consulta: str | None) -> dict:
    base = get_settings().adn_url("producao")
    url = f"{base}/DFe/999999999999"
    if cnpj_consulta:
        url += f"?cnpjConsulta={cnpj_consulta}"
    try:
        with sessao_mtls(pfx, senha) as s:
            r = s.get(url, timeout=30)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "detalhe": f"falha de rede/TLS: {e}"}
    if r.status_code in (200, 404):
        return {"ok": True, "detalhe": f"HTTP {r.status_code} — mTLS aceito pelo ADN"}
    if r.status_code == 403:
        return {"ok": False, "detalhe": "403 — certificado não autorizado para este CNPJ "
                                        "(procuração e-CAC ausente/expirada?)"}
    return {"ok": False, "detalhe": f"HTTP {r.status_code}: {r.text[:200]}"}


def checar_empresa(db, e: Empresa) -> dict:
    rel: dict = {"empresa_id": e.id, "cnpj": e.cnpj, "razao_social": e.razao_social, "itens": []}
    cert = e.certificado
    if cert is None:
        rel["itens"].append({"item": "certificado", "ok": False, "detalhe": "sem certificado no cofre"})
        return rel
    try:
        pfx, senha = cofre.ler_certificado(cert.vault_ref)
        d = cofre.dados_certificado(pfx, senha)
    except cofre.CertificadoInvalido as ex:
        rel["itens"].append({"item": "certificado", "ok": False, "detalhe": str(ex)})
        return rel
    dias = (d.validade - date.today()).days
    rel["itens"].append({"item": "certificado", "ok": dias >= 0,
                         "detalhe": f"{d.titular} · vence {d.validade} ({dias} d) · {d.algoritmo_assinatura}"})
    proprio = d.documento == e.cnpj
    rel["itens"].append({"item": "titularidade", "ok": True,
                         "detalhe": ("certificado do próprio CNPJ — pode emitir" if proprio
                                     else f"certificado de {d.documento} — só consulta (procuração)")})
    perfil = "sha1" if "sha1" in d.algoritmo_assinatura.lower() else "sha256"
    if cert.assinatura_perfil != perfil:
        cert.assinatura_perfil = perfil
    cnpj_consulta = e.cnpj if e.modo_acesso == "procuracao_escritorio" else None
    adn = _checar_adn(pfx, senha, cnpj_consulta)
    rel["itens"].append({"item": "adn_mtls", **adn})
    if e.pode_emitir and not (e.codigo_municipio and len(e.codigo_municipio) == 7):
        rel["itens"].append({"item": "municipio", "ok": False, "detalhe": "código IBGE ausente"})
    rel["ok"] = all(i["ok"] for i in rel["itens"])
    return rel


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--empresa", type=int)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    with session_scope() as db:
        q = select(Empresa).where(Empresa.ativo)
        if args.empresa:
            q = q.where(Empresa.id == args.empresa)
        relatorios = [checar_empresa(db, e) for e in db.scalars(q)]
    if args.json:
        print(json.dumps(relatorios, ensure_ascii=False, indent=2, default=str))
        return
    for r in relatorios:
        print(f"\n== {r['razao_social']} ({r['cnpj']}) — {'OK' if r.get('ok') else 'PROBLEMAS'}")
        for i in r["itens"]:
            print(f"  [{'ok' if i['ok'] else 'X '}] {i['item']}: {i['detalhe']}")


if __name__ == "__main__":
    main()
