# ADR 0003: Regras, modelos probabilísticos e simulador separados

- **Status:** aceita (concepção, v0.1)
- **Data:** 2026-12-05

## Contexto

Misturar regra determinística de propagação, modelo aprendido e simulador num só componente impede comparar cada um e saber de onde vem o erro.

## Decisão

DPE (regras), AGI (modelos) e DESE (simulação) são módulos independentes, que conversam por contratos. A combinação híbrida é um experimento, não o desenho padrão.

## Consequências

Permite os benchmarks E04 e E06; exige contratos bem definidos entre os módulos.
