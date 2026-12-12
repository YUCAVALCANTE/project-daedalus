"""Gera a página do projeto em português, inglês e espanhol.

O HTML fica em site/modelo.html, com marcadores {{chave}}; os textos de cada idioma ficam em
site/textos/<idioma>.json. Este script junta os dois e grava docs/index.html (pt-BR),
docs/en/index.html e docs/es/index.html. As três páginas saem do mesmo modelo, então nunca ficam
com estrutura diferente.

Uso:
    python ferramentas/gerar_site.py              # grava as páginas
    python ferramentas/gerar_site.py --verificar  # só confere (usado no CI); falha se algo estiver fora de dia
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
MODELO = RAIZ / "site" / "modelo.html"
TEXTOS = RAIZ / "site" / "textos"
BASE_URL = "https://yucavalcante.com/project-daedalus/"

# idioma -> (pasta de saída relativa a docs/, prefixo até a raiz do site)
IDIOMAS = {
    "pt-BR": ("", ""),
    "en": ("en/", "../"),
    "es": ("es/", "../"),
}

MARCADOR = re.compile(r"\{\{([a-z0-9_]+)\}\}")
AUTOMATICAS = {"raiz", "url", "atual_pt", "atual_en", "atual_es"}


def carregar_textos() -> dict[str, dict[str, str]]:
    return {idioma: json.loads((TEXTOS / f"{idioma}.json").read_text(encoding="utf-8")) for idioma in IDIOMAS}


def problemas_de_traducao(modelo: str, textos: dict[str, dict[str, str]]) -> list[str]:
    usadas = set(MARCADOR.findall(modelo)) - AUTOMATICAS
    erros = []
    for idioma, t in textos.items():
        faltam = sorted(usadas - t.keys())
        sobram = sorted(t.keys() - usadas)
        vazias = sorted(k for k, v in t.items() if not str(v).strip())
        if faltam:
            erros.append(f"{idioma}: faltam {faltam}")
        if sobram:
            erros.append(f"{idioma}: chaves sem uso {sobram}")
        if vazias:
            erros.append(f"{idioma}: textos vazios {vazias}")
    return erros


def renderizar(modelo: str, idioma: str, textos: dict[str, str]) -> str:
    pasta, raiz = IDIOMAS[idioma]
    valores = dict(textos)
    valores["raiz"] = raiz or "./"
    valores["url"] = BASE_URL + pasta
    for codigo, chave in (("pt-BR", "atual_pt"), ("en", "atual_en"), ("es", "atual_es")):
        valores[chave] = ' aria-current="page"' if codigo == idioma else ""

    def trocar(m: re.Match[str]) -> str:
        return valores[m.group(1)]

    html = MARCADOR.sub(trocar, modelo)
    # na página em pt-BR, "./assets/..." vira "assets/..."; o link do seletor de idioma continua "./"
    return html.replace('"./assets/', '"assets/').replace('"./fontes/', '"fontes/').replace('"./figuras/', '"figuras/')


def paginas() -> dict[Path, str]:
    modelo = MODELO.read_text(encoding="utf-8")
    textos = carregar_textos()
    erros = problemas_de_traducao(modelo, textos)
    if erros:
        raise SystemExit("Traduções incompletas:\n  " + "\n  ".join(erros))
    return {
        RAIZ / "docs" / pasta / "index.html": renderizar(modelo, idioma, textos[idioma]) for idioma, (pasta, _) in IDIOMAS.items()
    }


def main(argv: list[str]) -> int:
    verificar = "--verificar" in argv
    desatualizadas = []
    for caminho, html in paginas().items():
        atual = caminho.read_text(encoding="utf-8") if caminho.exists() else None
        if atual == html:
            continue
        if verificar:
            desatualizadas.append(str(caminho.relative_to(RAIZ)))
        else:
            caminho.parent.mkdir(parents=True, exist_ok=True)
            caminho.write_text(html, encoding="utf-8")
            print(f"gravado {caminho.relative_to(RAIZ)}")
    if desatualizadas:
        print("Páginas fora de dia com site/ (rode python ferramentas/gerar_site.py):", *desatualizadas, sep="\n  ")
        return 1
    if verificar:
        print("Páginas em dia com site/.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
