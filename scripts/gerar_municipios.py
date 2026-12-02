"""Gera ``plataforma/fiscal/municipios.py`` a partir da lista de municípios do IBGE
(API de localidades, guardada em ``docs/oficial/municipios-ibge.json``).

    curl -sSL "https://servicodados.ibge.gov.br/api/v1/localidades/municipios" -o docs/oficial/municipios-ibge.json
    ./scripts/dev.sh sh <<< "python -m scripts.gerar_municipios"

A tabela serve para pesquisar o município pelo nome nos formulários de endereço, para
validar o código IBGE e para imprimir o nome no DANFSe. Fica versionada, como ``nbs.py``.
"""
import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ORIGEM = RAIZ / "docs/oficial/municipios-ibge.json"
DESTINO = RAIZ / "plataforma/fiscal/municipios.py"

# os dois primeiros dígitos do código IBGE identificam a UF (para itens sem microrregião)
UF_POR_PREFIXO = {
    "11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO",
    "21": "MA", "22": "PI", "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL", "28": "SE", "29": "BA",
    "31": "MG", "32": "ES", "33": "RJ", "35": "SP",
    "41": "PR", "42": "SC", "43": "RS",
    "50": "MS", "51": "MT", "52": "GO", "53": "DF",
}


def main() -> None:
    itens = json.loads(ORIGEM.read_text(encoding="utf-8"))
    municipios: dict[str, tuple[str, str]] = {}
    for m in itens:
        codigo = str(m["id"]).zfill(7)
        uf = None
        try:
            uf = m["microrregiao"]["mesorregiao"]["UF"]["sigla"]
        except (KeyError, TypeError):
            try:
                uf = m["regiao-imediata"]["regiao-intermediaria"]["UF"]["sigla"]
            except (KeyError, TypeError):
                uf = UF_POR_PREFIXO.get(codigo[:2])
        assert uf and len(uf) == 2, m
        municipios[codigo] = (" ".join(str(m["nome"]).split()), uf)
    assert len(municipios) >= 5500, len(municipios)

    linhas = [
        '"""Municípios do IBGE (código de 7 dígitos → nome e UF) — gerado por',
        "``scripts/gerar_municipios.py`` a partir de ``docs/oficial/municipios-ibge.json``",
        "(API de localidades do IBGE). Não editar à mão.",
        '"""',
        "import re",
        "import unicodedata",
        "",
        "MUNICIPIOS: dict[str, tuple[str, str]] = {",
    ]
    for cod in sorted(municipios):
        linhas.append(f"    {cod!r}: {municipios[cod]!r},")
    linhas += [
        "}",
        "",
        "",
        "def _sem_acento(s: str) -> str:",
        '    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")',
        "",
        "",
        "_BUSCA = [(c, _sem_acento(n), n, uf) for c, (n, uf) in MUNICIPIOS.items()]",
        "",
        "",
        "def existe(codigo: str) -> bool:",
        '    return re.sub(r"\\D", "", codigo or "") in MUNICIPIOS',
        "",
        "",
        "def nome(codigo: str) -> str | None:",
        '    m = MUNICIPIOS.get(re.sub(r"\\D", "", codigo or ""))',
        "    return m[0] if m else None",
        "",
        "",
        "def rotulo(codigo: str) -> str | None:",
        '    """``3106200`` → ``Belo Horizonte / MG``."""',
        '    m = MUNICIPIOS.get(re.sub(r"\\D", "", codigo or ""))',
        '    return f"{m[0]} / {m[1]}" if m else None',
        "",
        "",
        "def _item(codigo: str) -> dict:",
        "    n, uf = MUNICIPIOS[codigo]",
        '    return {"codigo": codigo, "nome": n, "uf": uf, "rotulo": f"{n} / {uf}"}',
        "",
        "",
        "def buscar(termo: str, limite: int = 20, uf: str | None = None) -> list[dict]:",
        '    """Municípios que casam com ``termo``: um código de 7 dígitos (mesmo dentro do rótulo',
        '    ``Nome / UF · código`` que a tela devolve) é busca exata; só dígitos é prefixo do código;',
        '    texto é comparado sem acento, cada palavra como prefixo de uma palavra do nome, e um',
        '    sufixo ``/ UF`` (ou ``- UF``) vira filtro de UF. Nomes que começam pelo termo vêm antes."""',
        '    termo = (termo or "").strip()',
        '    uf = (uf or "").strip().upper() or None',
        '    exato = re.search(r"\\d{7}", termo)',
        "    if exato:",
        '        cod = exato.group(0)',
        "        return [_item(cod)] if cod in MUNICIPIOS else []",
        '    if termo and re.fullmatch(r"[\\d.\\s]+", termo):',
        '        d = re.sub(r"\\D", "", termo)',
        "        return [_item(c) for c, *_ in _BUSCA if c.startswith(d)][:limite]",
        '    m = re.fullmatch(r"(.*?)\\s*[/-]\\s*([A-Za-z]{2})", termo)',
        "    if m and uf is None:",
        "        termo, uf = m.group(1).strip(), m.group(2).upper()",
        "    texto = _sem_acento(termo)",
        "    palavras = [p for p in texto.split() if p]",
        "    if not palavras and uf is None:",
        "        return []",
        "    casados = []",
        "    for c, n_sem, n, u in _BUSCA:",
        "        if uf and u != uf:",
        "            continue",
        '        if palavras and not all((" " + n_sem).find(" " + p) >= 0 for p in palavras):',
        "            continue",
        "        casados.append((0 if n_sem.startswith(texto) else 1, n, c))",
        "    casados.sort()",
        "    return [_item(c) for _, _, c in casados[:limite]]",
        "",
    ]
    DESTINO.write_text("\n".join(linhas), encoding="utf-8", newline="\n")
    print(f"{len(municipios)} municípios → {DESTINO.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
