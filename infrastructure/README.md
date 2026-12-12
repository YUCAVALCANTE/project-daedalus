# infrastructure

Docker e monitoramento (OpenTelemetry), quando houver necessidade.

O back-end online da v0.8–0.9 (API, MCP e simulação) vai para o Google Cloud Run, com os dados em Parquet num bucket do
Cloud Storage ([ADR 0008](../docs/adr/0008-hospedagem-do-back-end.md)). A configuração (projeto, bucket, contas de serviço
e federação com o GitHub, sem chave guardada) entra aqui quando a v0.8 começar.
