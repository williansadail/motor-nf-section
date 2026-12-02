"""Exportações (RF14–RF17): planilha CSV, ZIP de XMLs e relatório HTML
imprimível. CSV e ZIP trabalham sobre iteradores (streaming) para não
carregar a carteira inteira em memória."""
import csv
import io
import tempfile
import zipfile
from collections.abc import Iterable, Iterator
from datetime import datetime
from html import escape
from pathlib import Path

from ..core.modelos import Nfse
from . import catalogo


def csv_linhas(notas: Iterable[Nfse], campos: list[str] | None = None) -> Iterator[bytes]:
    """Gera o CSV (;) em pedaços — BOM na frente para abrir direto no Excel."""
    sel = catalogo.campos_validos(campos)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow([catalogo.LABELS[c] for c in sel])
    yield ("﻿" + buf.getvalue()).encode("utf-8")
    buf.seek(0)
    buf.truncate()
    for i, n in enumerate(notas, 1):
        w.writerow([catalogo.formatar_campo(n, c) for c in sel])
        if i % 200 == 0:
            yield buf.getvalue().encode("utf-8")
            buf.seek(0)
            buf.truncate()
    resto = buf.getvalue()
    if resto:
        yield resto.encode("utf-8")


def zip_xml(notas: Iterable[Nfse]) -> tuple[tempfile.SpooledTemporaryFile, int]:
    """ZIP com os XMLs originais em `AAAA-MM/<chave>.xml` (mês da competência).
    Devolve (arquivo posicionado no início, quantidade incluída)."""
    tmp = tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024)
    n_inc = 0
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for n in notas:
            if n.xml_path and Path(n.xml_path).exists():
                pasta = n.data_competencia.strftime("%Y-%m") if n.data_competencia else "sem-competencia"
                z.write(n.xml_path, arcname=f"{pasta}/{n.chave_acesso}.xml")
                n_inc += 1
    tmp.seek(0)
    return tmp, n_inc


def iterar_arquivo(f, tamanho: int = 64 * 1024) -> Iterator[bytes]:
    while True:
        pedaco = f.read(tamanho)
        if not pedaco:
            f.close()
            return
        yield pedaco


def relatorio_html(notas: list[Nfse], filtros: dict, campos: list[str] | None = None) -> str:
    """RF14: relatório detalhado. Até 12 campos → tabela paisagem; acima disso
    cada nota vira uma ficha vertical (rótulo: valor) para nada ficar cortado."""
    sel = catalogo.campos_validos(campos)
    ficha = len(sel) > 12
    f_desc = "; ".join(f"{k}: {v}" for k, v in filtros.items() if v)
    cab = f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<title>Relatório detalhado de NFS-e</title>
<style>
 @page{{size:A4 {'portrait' if ficha else 'landscape'};margin:8mm}}
 body{{font-family:ui-monospace,"Cascadia Mono",Consolas,"JetBrains Mono",monospace;font-variant-numeric:tabular-nums;margin:28px;color:#1c1c1c}}
 h1{{color:#ef2e5f;font-size:19px;margin:0 0 4px}}
 .sub{{color:#9ba2ae;font-size:11.5px;margin-bottom:16px}}
 table{{border-collapse:collapse;width:100%;font-size:10.5px}}
 th{{background:#1c1c1c;color:#fff;padding:5px 7px;text-align:left;white-space:nowrap}}
 td{{border-bottom:1px solid #dfdfdf;padding:4px 7px;vertical-align:top}}
 td.num{{text-align:right;white-space:nowrap}}
 tfoot td{{font-weight:400;border-top:2px solid #1c1c1c}}
 .ficha{{border:1px solid #dfdfdf;border-radius:6px;padding:12px 14px;margin-bottom:12px;page-break-inside:avoid}}
 .ficha h3{{margin:0 0 8px;font-size:13px;color:#ef2e5f}}
 .ficha .grupo{{font-size:10px;text-transform:uppercase;letter-spacing:.04em;color:#9ba2ae;margin:8px 0 3px;border-bottom:1px solid #eee}}
 .ficha dl{{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:2px 14px;margin:0}}
 .ficha .item{{font-size:11px;padding:2px 0}}
 .ficha .rot{{color:#9ba2ae}} .ficha .val{{font-weight:400}}
 .sit-cancelada,.sit-substituida{{color:#b00020}}
 table th,table b,table strong,.ficha b,.ficha strong,.ficha h3,.tot b{{font-weight:400}}
 .tot{{margin-top:14px;border-top:2px solid #1c1c1c;padding-top:8px;font-size:12px}}
 .tot b{{display:inline-block;min-width:230px}}
 @media print{{.noprint{{display:none}}}}
</style></head><body>
<button class="noprint" onclick="window.print()" style="float:right">Imprimir / PDF</button>
<h1>Section Contabilidade — Relatório detalhado de NFS-e</h1>
<div class="sub">Gerado em {datetime.now().strftime('%d-%m-%Y %H:%M')} · Filtros: {escape(f_desc) or 'nenhum'} · {len(notas)} nota(s) · {len(sel)} campo(s)</div>
"""
    num = catalogo.CAMPOS_VALOR | catalogo.CAMPOS_ALIQ

    def _cel(n: Nfse, c: str) -> str:
        v = escape(catalogo.formatar_campo(n, c)) or "-"
        cls = " class=\"num\"" if c in num else (f" class=\"sit-{n.situacao}\"" if c == "situacao" else "")
        return f"<td{cls}>{v}</td>"

    if not ficha:
        ths = "".join(f"<th>{escape(catalogo.LABELS[c])}</th>" for c in sel)
        linhas = ["<tr>" + "".join(_cel(n, c) for c in sel) + "</tr>" for n in notas]
        tf = ""
        if any(c in catalogo.CAMPOS_VALOR for c in sel):
            cels = []
            for i, c in enumerate(sel):
                if c in catalogo.CAMPOS_VALOR:
                    tot = sum(float(getattr(n, c) or 0) for n in notas)
                    cels.append(f'<td class="num">{catalogo.fmt_moeda(tot)}</td>')
                else:
                    cels.append(f"<td>Totais ({len(notas)} nota(s))</td>" if i == 0 else "<td></td>")
            tf = "<tfoot><tr>" + "".join(cels) + "</tr></tfoot>"
        corpo = f"<table><thead><tr>{ths}</tr></thead><tbody>" + "".join(linhas) + f"</tbody>{tf}</table>"
    else:
        grupos_ordem: list[str] = []
        for c in sel:
            g = catalogo.GRUPOS[c]
            if g not in grupos_ordem:
                grupos_ordem.append(g)
        blocos = []
        for n in notas:
            titulo = f"NFS-e nº {n.numero or '—'}"
            if n.data_emissao:
                titulo += f" · emitida em {catalogo.fmt_data(n.data_emissao)}"
            if n.data_competencia:
                titulo += f" · competência {catalogo.fmt_competencia(n.data_competencia)}"
            if n.situacao != "autorizada":
                titulo += f" · <span class='sit-{n.situacao}'>{n.situacao.upper()}</span>"
            partes = [f"<h3>{titulo}</h3>"]
            for g in grupos_ordem:
                itens = []
                for c in sel:
                    if catalogo.GRUPOS[c] != g:
                        continue
                    tag = catalogo.TAGS[c]
                    rot = escape(catalogo.LABELS[c]) + (f" <span style='opacity:.6'>({escape(tag)})</span>"
                                                        if tag != "—" else "")
                    itens.append(f'<div class="item"><span class="rot">{rot}:</span> '
                                 f'<span class="val">{escape(catalogo.formatar_campo(n, c)) or "—"}</span></div>')
                if itens:
                    partes.append(f'<div class="grupo">{escape(g)}</div><dl>' + "".join(itens) + "</dl>")
            blocos.append('<div class="ficha">' + "".join(partes) + "</div>")
        tot_html = ""
        valores_sel = [c for c in sel if c in catalogo.CAMPOS_VALOR]
        if valores_sel:
            linhas_tot = [f"<div><b>{escape(catalogo.LABELS[c])}:</b> "
                          f"{catalogo.fmt_moeda(sum(float(getattr(n, c) or 0) for n in notas))}</div>"
                          for c in valores_sel]
            tot_html = f'<div class="tot"><b>Totais de {len(notas)} nota(s)</b>' + "".join(linhas_tot) + "</div>"
        corpo = "".join(blocos) + tot_html
    return cab + corpo + "</body></html>"
