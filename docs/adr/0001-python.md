# ADR 0001: Python como linguagem principal

- **Status:** aceita (concepção, v0.1)
- **Data:** 2026-12-05

## Contexto

O projeto é de pesquisa e precisa de iteração rápida, ecossistema de dados (Polars, DuckDB, PyArrow), grafos (NetworkX, PyTorch Geometric) e ML.

## Decisão

Python 3.11+ em todo o Core. Trechos críticos podem ganhar núcleo compilado (Rust via PyO3) depois de medidos (ver ADR 0005).

## Consequências

Desenvolvimento rápido e testes simples; desempenho bruto menor, compensado por processamento colunar.
