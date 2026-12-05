# ADR 0006: Sem Kafka, Spark ou Kubernetes até haver necessidade medida

- **Status:** aceita (concepção, v0.1)
- **Data:** 2026-12-05

## Contexto

Os dados são históricos e publicados mensalmente pelo BTS; não há fluxo em tempo real no escopo.

## Decisão

Processamento em lote, incremental, numa máquina. Infraestrutura distribuída só com medida que mostre necessidade.

## Consequências

Simplicidade operacional; o projeto não pretende ser sistema operacional em tempo real.
