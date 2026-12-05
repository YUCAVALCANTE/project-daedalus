# ADR 0005: Código compilado só com perfil de desempenho e benchmark

- **Status:** aceita (concepção, v0.1)
- **Data:** 2026-12-05

## Contexto

Reescrever em Rust ou Go antes de saber onde está o gargalo gasta tempo e aumenta a superfície de erro.

## Decisão

Qualquer migração exige perfil (profiler), benchmark reprodutível (E10) e testes de equivalência com a versão Python.

## Consequências

Otimização guiada por medida; a versão Python continua como referência.
