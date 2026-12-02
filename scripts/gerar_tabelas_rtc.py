"""Gera ``plataforma/fiscal/tabelas_rtc.py`` (só dados) a partir das fontes oficiais em
``docs/oficial/``:

- Anexo VII v1.02.00 (NT 009): códigos indicadores da operação (``cIndOp``);
- ``cst-cclasstrib-ibscbs.csv``: tabela nacional de CST e cClassTrib do IBS/CBS;
- Anexo VIII v1.01.00: correlação subitem LC 116 → cIndOp (sugestão);
- Anexo VI v1.04.00 (NT 009), aba MUN.INCID_INFO.SERV.: local de incidência do ISSQN por
  subitem (EP / LP / ET) e obrigatoriedade dos grupos ``obra`` e ``atvEvento``.

    ./scripts/dev.sh sh <<< "python -m scripts.gerar_tabelas_rtc"
"""
import csv
import re
from pathlib import Path

import openpyxl

RAIZ = Path(__file__).resolve().parent.parent
OFICIAL = RAIZ / "docs/oficial"
DESTINO = RAIZ / "plataforma/fiscal/tabelas_rtc.py"
ANEXO_VII = OFICIAL / "anexovii-indop_ibscbs_v1-02-00.xlsx"
ANEXO_VIII = OFICIAL / "anexoviii-correlacaoitemnbsindopcclasstrib_ibscbs_v1-01-00.xlsx"
ANEXO_VI = OFICIAL / "anexovi-leiautesrn_rtc_ibscbs-v1-04-00-nt009.xlsx"
CSV_CST = OFICIAL / "cst-cclasstrib-ibscbs.csv"


def _limpo(v) -> str:
    return " ".join(str(v).split()) if v is not None else ""


def ind_op() -> list[tuple[str, str, str, str]]:
    ws = openpyxl.load_workbook(ANEXO_VII, read_only=True).worksheets[0]
    out = []
    for row in ws.iter_rows(values_only=True):
        if row and row[0] and re.fullmatch(r"\d{6}", str(row[0]).strip()):
            out.append((str(row[0]).strip(), _limpo(row[1]), _limpo(row[2]), _limpo(row[3])))
    assert len(out) >= 30, len(out)
    return out


def cst_e_classes() -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    cst, classes = [], []
    with open(CSV_CST, encoding="utf-8") as f:
        for linha in csv.reader((ln for ln in f if not ln.startswith("#")), delimiter=";"):
            if not linha or linha[0] == "codigo":
                continue
            (cst if len(linha[0]) == 3 else classes).append((linha[0], linha[1]))
    assert len(cst) >= 18 and len(classes) >= 150, (len(cst), len(classes))
    validos = {c for c, _ in cst}
    assert all(cc[:3] in validos for cc, _ in classes)
    return cst, classes


def ind_op_por_subitem(codigos_validos: set[str]) -> dict[str, str]:
    ws = openpyxl.load_workbook(ANEXO_VIII, read_only=True)["tabela geral"]
    out: dict[str, str] = {}
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if i == 0 or not row[0]:
            continue
        sub = re.sub(r"\D", "", str(row[0]))[:4]
        ind = re.sub(r"\D", "", str(row[6] or ""))
        if sub and len(ind) == 6 and ind in codigos_validos and sub not in out:
            out[sub] = ind
    return out


def incidencia() -> dict[str, list[str]]:
    """Colunas da aba: código, descrição, EP, LP, ET, EDEmit, grupo obrigatório
    ('obra' | 'atvEvento' | '-'), infoCompl."""
    ws = openpyxl.load_workbook(ANEXO_VI, read_only=True)["MUN.INCID_INFO.SERV."]
    out = {"local": [], "tomador": [], "obra": [], "atv_evento": []}
    for row in ws.iter_rows(values_only=True):
        if not row or not row[0] or not re.fullmatch(r"\d{5,6}", str(row[0]).strip()):
            continue
        cod = str(row[0]).strip().zfill(6)
        marca = [(_limpo(c).upper() == "X") for c in row[2:6]]
        marca += [False] * (4 - len(marca))
        _ep, lp, et, _edemit = marca
        grupo = _limpo(row[6] if len(row) > 6 else "").lower()
        obra, atv = grupo == "obra", grupo == "atvevento"
        if lp:
            out["local"].append(cod)
        if et:
            out["tomador"].append(cod)
        if obra:
            out["obra"].append(cod)
        if atv:
            out["atv_evento"].append(cod)
    assert out["local"] and out["tomador"] and out["obra"]
    return out


def main() -> None:
    ops = ind_op()
    cst, classes = cst_e_classes()
    por_sub = ind_op_por_subitem({c for c, *_ in ops})
    inc = incidencia()
    L = [
        '"""Tabelas oficiais da reforma tributária (RTC) e de incidência do ISSQN — gerado por',
        "``scripts/gerar_tabelas_rtc.py``; não editar à mão. Fontes em ``docs/oficial/``:",
        "Anexo VII v1.02.00 e Anexo VI v1.04.00 (NT 009), Anexo VIII v1.01.00 e",
        "``cst-cclasstrib-ibscbs.csv`` (tabela nacional de CST/cClassTrib).",
        '"""',
        "",
        "# (cIndOp, tipo de operação, característica do fornecimento, local do fornecimento) — Anexo VII v1.02",
        "IND_OP: tuple[tuple[str, str, str, str], ...] = (",
        *[f"    {t!r}," for t in ops],
        ")",
        "",
        "# (CST, descrição) — tabela nacional",
        "CST: tuple[tuple[str, str], ...] = (",
        *[f"    {t!r}," for t in cst],
        ")",
        "",
        "# (cClassTrib, descrição) — os 3 primeiros dígitos são o CST",
        "CLASSES: tuple[tuple[str, str], ...] = (",
        *[f"    {t!r}," for t in classes],
        ")",
        "",
        "# subitem da LC 116 (4 dígitos) → cIndOp sugerido — Anexo VIII (em desenvolvimento), só códigos do Anexo VII",
        "IND_OP_POR_SUBITEM: dict[str, str] = {",
        *[f"    {k!r}: {v!r}," for k, v in sorted(por_sub.items())],
        "}",
        "",
        "# Anexo VI v1.04, aba MUN.INCID_INFO.SERV. — cTribNac (6 dígitos)",
        f"SUBITENS_INCIDENCIA_LOCAL = frozenset({sorted(inc['local'])!r})",
        f"SUBITENS_INCIDENCIA_TOMADOR = frozenset({sorted(inc['tomador'])!r})",
        f"SUBITENS_OBRA = frozenset({sorted(inc['obra'])!r})",
        f"SUBITENS_ATV_EVENTO = frozenset({sorted(inc['atv_evento'])!r})",
        "",
    ]
    DESTINO.write_text("\n".join(L), encoding="utf-8", newline="\n")
    print(f"{len(ops)} cIndOp, {len(cst)} CST, {len(classes)} classes, {len(por_sub)} subitens com sugestão, "
          f"incidência LP={len(inc['local'])} ET={len(inc['tomador'])} obra={len(inc['obra'])} "
          f"atvEvento={len(inc['atv_evento'])} → {DESTINO.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
