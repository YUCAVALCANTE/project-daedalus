# ADR 0002: Persistência colunar, sem servidor distribuído no MVP

- **Status:** aceita (concepção, v0.1)
- **Data:** 2026-12-05

## Contexto

Dezenas de milhões de registros históricos cabem num computador pessoal se armazenados em formato colunar e lidos por partição.

## Decisão

Parquet particionado por mês como armazenamento; DuckDB e Polars para consulta. PostgreSQL/PostGIS só se surgir necessidade de metadados ou consultas espaciais.

## Consequências

Custo de operação zero e reprodutibilidade local; sem concorrência de escrita, o que não é requisito de pesquisa.
