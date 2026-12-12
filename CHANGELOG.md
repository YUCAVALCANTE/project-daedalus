# Changelog

## Página nova e segurança (12/12/2026)

- Página do projeto redesenhada (céu, avião, rastro e nuvens em SVG/CSS próprios) e publicada em **português, inglês e
  espanhol** (`/`, `/en/`, `/es/`), com seletor de idioma e `hreflang`. As três saem de `site/` por `ferramentas/gerar_site.py`.
- Segurança: CSP sem JavaScript em todas as páginas, fonte servida pelo próprio site, CI só leitura com actions fixadas por
  hash, Dependabot, CodeQL, ruleset da `main` versionado e `SECURITY.md` ampliado.

## Roadmap revisado (06/12/2026)

- Duração reduzida de 12 para 6 meses: **jan–jun 2027**. Marcos, sprints e página do projeto recalculados proporcionalmente; escopo e critérios de aceite inalterados.

## [0.0.1] · 2026-12-05

- Proposta técnica v0.1, estrutura do repositório, roadmap 2027, ADRs 0001–0006, modelos matemáticos, dicionário de dados e
  esqueleto do pacote `daedalus`. Nenhuma funcionalidade implementada.
