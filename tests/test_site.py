"""Testes da página do projeto (docs/): três idiomas em dia, CSP presente e nada carregado de fora."""

import re
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PAGINAS = {"pt-BR": RAIZ / "docs/index.html", "en": RAIZ / "docs/en/index.html", "es": RAIZ / "docs/es/index.html"}
CSP = (
    "default-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; "
    "base-uri 'none'; form-action 'none'; object-src 'none'; upgrade-insecure-requests"
)


def test_paginas_em_dia_com_o_modelo():
    r = subprocess.run([sys.executable, str(RAIZ / "ferramentas/gerar_site.py"), "--verificar"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_csp_e_referrer_em_todas_as_paginas():
    for idioma, caminho in PAGINAS.items():
        html = caminho.read_text(encoding="utf-8")
        assert f'<html lang="{idioma}">' in html
        assert f'<meta http-equiv="Content-Security-Policy" content="{CSP}">' in html, idioma
        assert '<meta name="referrer" content="strict-origin-when-cross-origin">' in html, idioma


def test_sem_script_nem_estilo_inline():
    for idioma, caminho in PAGINAS.items():
        html = caminho.read_text(encoding="utf-8")
        assert "<script" not in html.lower(), idioma
        assert "<style" not in html.lower(), idioma
        assert not re.search(r"\sstyle\s*=", html), idioma
        assert not re.search(r"\son[a-z]+\s*=", html), idioma


def test_recursos_so_do_proprio_site():
    # src= e <link rel="stylesheet|icon|preload"> não podem apontar para fora (links de navegação podem)
    for idioma, caminho in PAGINAS.items():
        html = caminho.read_text(encoding="utf-8")
        for url in re.findall(r'\ssrc="([^"]+)"', html):
            assert not url.startswith(("http:", "https:", "//")), (idioma, url)
        for tag in re.findall(r"<link [^>]+>", html):
            if re.search(r'rel="(stylesheet|icon|preload|modulepreload)"', tag):
                assert not re.search(r'href="(https?:)?//', tag), (idioma, tag)


def test_assets_referenciados_existem():
    for caminho in PAGINAS.values():
        html = caminho.read_text(encoding="utf-8")
        for rel in re.findall(r'(?:src|href)="((?:\.\./)?(?:assets|fontes|figuras)/[^"]+)"', html):
            assert (caminho.parent / rel).resolve().is_file(), rel
    css = (RAIZ / "docs/assets/daedalus.css").read_text(encoding="utf-8")
    for rel in re.findall(r'url\("([^"]+)"\)', css):
        assert (RAIZ / "docs/assets" / rel).resolve().is_file(), rel


def test_seletor_de_idioma_marca_a_pagina_atual():
    for idioma, caminho in PAGINAS.items():
        html = caminho.read_text(encoding="utf-8")
        atuais = re.findall(r'<a [^>]*hreflang="([^"]+)" aria-current="page"', html)
        assert atuais == [idioma]
