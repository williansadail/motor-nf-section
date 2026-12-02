"""Gera ``plataforma/fiscal/nbs.py`` a partir do Anexo VIII (correlação item LC 116 ×
NBS × cIndOp × cClassTrib) guardado em ``docs/oficial/``.

    ./scripts/dev.sh sh <<< "python -m scripts.gerar_nbs"

A planilha lista, para cada subitem da LC 116, os itens da NBS 2.0 que lhe
correspondem, com a descrição oficial. É a fonte de que se dispõe para o código
NBS (a tabela completa ANEXO_B do Manual Integrado não está publicada em formato
aberto); por isso um código fora dela vira **aviso**, não bloqueio.
"""
import re
from pathlib import Path

import openpyxl

RAIZ = Path(__file__).resolve().parent.parent
ORIGEM = RAIZ / "docs/oficial/anexoviii-correlacaoitemnbsindopcclasstrib_ibscbs_v1-01-00.xlsx"
DESTINO = RAIZ / "plataforma/fiscal/nbs.py"


def main() -> None:
    wb = openpyxl.load_workbook(ORIGEM, read_only=True)
    ws = wb["tabela geral"]
    nbs: dict[str, str] = {}
    por_subitem: dict[str, list[str]] = {}
    subitem = None
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if i == 0:
            continue
        item, _desc_item, cod, desc = row[0], row[1], row[2], row[3]
        if item:
            subitem = re.sub(r"\D", "", str(item))[:4]
        if not cod:
            continue
        digitos = re.sub(r"\D", "", str(cod))
        if len(digitos) != 9:
            continue
        descricao = " ".join(str(desc or "").split())
        if digitos not in nbs or (descricao and not nbs[digitos]):
            nbs[digitos] = descricao
        if subitem:
            lista = por_subitem.setdefault(subitem, [])
            if digitos not in lista:
                lista.append(digitos)

    linhas = [
        '"""Itens da NBS 2.0 (Nomenclatura Brasileira de Serviços) correlacionados aos',
        "subitens da LC 116 — gerado por ``scripts/gerar_nbs.py`` a partir do Anexo VIII",
        "(``docs/oficial/anexoviii-…xlsx``). Não editar à mão.",
        "",
        "O SEFIN exige que ``cNBS`` exista na tabela ANEXO_B do Manual Integrado (E0316) e o",
        "torna obrigatório em exportação de serviço (E0318); no leiaute RTC o campo consta",
        "como obrigatório. Esta lista cobre os itens que o Anexo VIII associa a cada subitem;",
        "um código fora dela é tratado como aviso, não como bloqueio.",
        '"""',
        "import re",
        "import unicodedata",
        "",
        "# código (9 dígitos) → descrição oficial",
        "NBS: dict[str, str] = {",
    ]
    for cod in sorted(nbs):
        linhas.append(f"    {cod!r}: {nbs[cod]!r},")
    linhas += ["}", "", "# subitem da LC 116 (4 dígitos) → itens da NBS correlacionados", "POR_SUBITEM: dict[str, tuple[str, ...]] = {"]
    for sub in sorted(por_subitem):
        linhas.append(f"    {sub!r}: {tuple(por_subitem[sub])!r},")
    linhas += [
        "}",
        "",
        "",
        "def formatar(codigo: str) -> str:",
        '    """``115021000`` → ``1.1502.10.00``."""',
        '    d = re.sub(r"\\D", "", codigo or "")',
        '    return f"{d[0]}.{d[1:5]}.{d[5:7]}.{d[7:9]}" if len(d) == 9 else d',
        "",
        "",
        "def _sem_acento(s: str) -> str:",
        '    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")',
        "",
        "",
        "_BUSCA = [(c, _sem_acento(d)) for c, d in NBS.items()]",
        "",
        "",
        "def existe(codigo: str) -> bool:",
        '    return re.sub(r"\\D", "", codigo or "") in NBS',
        "",
        "",
        "def buscar(termo: str, limite: int = 20, subitem: str | None = None) -> list[dict]:",
        '    """Itens que casam com ``termo`` (código com ou sem pontos, ou palavras da',
        "    descrição). Com ``subitem`` (cTribNac ou 4 dígitos), os itens correlacionados",
        '    ao subitem vêm primeiro; sem termo, só eles."""',
        '    termo = (termo or "").strip()',
        '    digitos = re.sub(r"\\D", "", termo)',
        '    sub = re.sub(r"\\D", "", subitem or "")[:4]',
        "    preferidos = list(POR_SUBITEM.get(sub, ()))",
        "    if not termo:",
        "        casados = preferidos or [c for c, _ in _BUSCA]",
        '    elif digitos and not re.sub(r"[\\d.\\s]", "", termo):',
        "        casados = [c for c, _ in _BUSCA if c.startswith(digitos)]",
        "    else:",
        "        palavras = [p for p in _sem_acento(termo).split() if len(p) > 2]",
        "        casados = [c for c, d in _BUSCA if all(p in d for p in palavras)]",
        "    ordenados = [c for c in preferidos if c in casados] + [c for c in casados if c not in preferidos]",
        '    return [{"codigo": c, "codigo_formatado": formatar(c), "descricao": NBS[c],',
        '             "correlacionado": c in preferidos} for c in ordenados[:limite]]',
        "",
    ]
    DESTINO.write_text("\n".join(linhas), encoding="utf-8", newline="\n")
    print(f"{len(nbs)} itens NBS, {len(por_subitem)} subitens → {DESTINO.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
