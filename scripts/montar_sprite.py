"""Monta plataforma/web/static/vendor/lucide.svg a partir de SVGs do Lucide.

    python -m scripts.montar_sprite <pasta-com-svgs-do-lucide> nome1 nome2 ...

Baixe os ícones de https://raw.githubusercontent.com/lucide-icons/lucide/main/icons/<nome>.svg
(licença ISC em vendor/LICENSE-lucide.txt). Só roda em desenvolvimento; o sprite é versionado.
"""
import re
import sys
from pathlib import Path

DESTINO = Path(__file__).resolve().parent.parent / "plataforma" / "web" / "static" / "vendor" / "lucide.svg"


def montar(pasta: Path, nomes: list[str]) -> str:
    partes = ['<svg xmlns="http://www.w3.org/2000/svg" style="display:none">']
    for n in sorted(set(nomes)):
        s = (pasta / f"{n}.svg").read_text(encoding="utf-8")
        inner = re.sub(r"^\s*<svg[^>]*>", "", s, flags=re.S).replace("</svg>", "").strip()
        inner = re.sub(r"\s+", " ", inner).replace("> <", "><")
        partes.append(f'<symbol id="icon-{n}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
                      f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{inner}</symbol>')
    partes.append("</svg>")
    return "\n".join(partes) + "\n"


if __name__ == "__main__":
    pasta, *nomes = sys.argv[1:]
    if not nomes:
        nomes = [p.stem for p in Path(pasta).glob("*.svg")]
    DESTINO.write_text(montar(Path(pasta), nomes), encoding="utf-8", newline="\n")
    print(f"{len(set(nomes))} ícones em {DESTINO}")
