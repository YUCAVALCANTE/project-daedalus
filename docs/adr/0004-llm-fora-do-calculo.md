# ADR 0004: A LLM não participa do cálculo operacional

- **Status:** aceita (concepção, v0.1)
- **Data:** 2026-12-05

## Contexto

Modelos de linguagem podem inventar números e são vulneráveis a prompt injection.

## Decisão

A LLM só interpreta perguntas e chama ferramentas somente leitura (MCP, SQL em views permitidas). Toda resposta numérica aponta para `run_id`, `dataset_version` e um resultado estruturado.

## Consequências

Respostas verificáveis; a camada de IA generativa é opcional e pode ser removida sem afetar o Core.
