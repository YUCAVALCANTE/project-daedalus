# Experimentos

Configuração declarativa de cada benchmark (E01–E11), validada antes da execução. A divisão temporal não é configurável (ADR 0010).

- `e01-e02.toml`: mediana × regressão × XGBoost para o atraso de partida. Resultado em [`benchmarks/`](../../benchmarks/README.md).
- `e03-e08.toml`: XGBoost × LSTM, redes em grafo e efeito da rotação (E03, E04, E05 e E08). Protocolo no
  [ADR 0011](../../docs/adr/0011-comparacao-gnn-baselines.md).
- `e11.toml`: transferência EUA–Brasil (RQ08). Protocolo no [ADR 0012](../../docs/adr/0012-transferencia-eua-brasil.md).
