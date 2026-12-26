# Arquitetura

<p align="center"><img src="docs/figuras/arquitetura.png" alt="Arquitetura lógica" width="80%"></p>

O desenho inicial é um **monólito modular em Python**, com fronteiras de domínio e interfaces explícitas. Cada módulo depende de
contratos, não de detalhes de infraestrutura. Dados e resultados ficam em Parquet/DuckDB; PostgreSQL/PostGIS só entra se houver
necessidade de metadados ou consultas espaciais. Migrar trechos para Rust ou Go só com perfil de desempenho e benchmark.

## Camadas de dados

<p align="center"><img src="docs/figuras/lakehouse.png" alt="Bronze, silver, gold e experimentos" width="60%"></p>

| Camada | Conteúdo |
|---|---|
| **Bronze** | Bytes originais, metadados, SHA-256, URL e data de aquisição |
| **Silver** | Modelo canônico em Parquet, horários em UTC, dimensões historizadas e flags de qualidade |
| **Gold** | Rotações, grafos, features point-in-time, previsões e resultados versionados |

O modelo é **bitemporal**: `event_time` (quando aconteceu), `available_at` (quando a informação estaria disponível) e
`ingested_at` (quando entrou no sistema). É isso que impede usar o futuro numa previsão.

## Módulos (`src/daedalus/`)

| Módulo | Responsabilidade |
|---|---|
| `domain` | Entidades e contratos: aeroporto, companhia, aeronave, etapa de voo, evento, observação meteorológica |
| `ingestion` | Download com manifesto e hash; reexecução idempotente |
| `data_quality` | Validação (Pandera), quarentena, relatórios de completude |
| `storage` | Leitura e escrita Parquet/DuckDB, catálogo e versões |
| `temporal_graph` | **TAGE**: grafo heterogêneo temporal e reconstrução de rotações |
| `propagation` | **DPE**: margem de solo, atraso residual, turnaround mínimo |
| `machine_learning` | **AGI**: baselines, modelos tabulares, sequenciais e GNN, quantis |
| `simulation` | **DESE**: fila de eventos, replay, simulação preditiva e contrafactual |
| `resilience` | **NRAE**: atraso reacional, DAR, recuperação, cascata |
| `explainability` | Evidências e limitações de cada previsão |
| `evaluation` | Divisão temporal, métricas, benchmarks, intervalos de confiança |
| `api` · `cli` · `mcp` | Interfaces: FastAPI, linha de comando e ferramentas MCP somente leitura |

## Decisões (ADRs)

| ADR | Decisão |
|---|---|
| [001](docs/adr/0001-python.md) | Python como linguagem principal |
| [002](docs/adr/0002-persistencia-colunar.md) | Persistência colunar (Parquet/DuckDB), sem servidor distribuído no MVP |
| [003](docs/adr/0003-regras-modelos-simulador-separados.md) | Regras, modelos probabilísticos e simulador separados |
| [004](docs/adr/0004-llm-fora-do-calculo.md) | A LLM não participa do cálculo; só consulta ferramentas autorizadas |
| [005](docs/adr/0005-codigo-compilado-so-com-benchmark.md) | Código compilado só com perfil de desempenho e benchmark |
| [006](docs/adr/0006-sem-infra-distribuida-no-mvp.md) | Sem Kafka, Spark ou Kubernetes até haver necessidade medida |
| [007](docs/adr/0007-treino-gnn-na-gpu-do-colab.md) | Treino das GNN na GPU do Colab, disparado pela pessoa e nunca pelo CI |
| [008](docs/adr/0008-hospedagem-do-back-end.md) | Back-end online (API, MCP e simulação) no Cloud Run, dados em Parquet num bucket |
| [010](docs/adr/0010-divisao-temporal-e-corte.md) | Divisão temporal, pandemia à parte e o que se sabe no instante da previsão |
| [011](docs/adr/0011-comparacao-gnn-baselines.md) | Protocolo da comparação entre redes em grafo e XGBoost, com a rotação inferida |

## Superfícies de produto

| Superfície | Para quem | Quando |
|---|---|---|
| **Daedalus Core** (biblioteca) | Pesquisadores e desenvolvedores | v0.2 em diante |
| **CLI** | Ingestão e experimentos em lote, com `run_id` | v0.2 em diante |
| **API / SDK** | Integrações | v0.8–0.9 |
| **Control Tower** | Exploração histórica, em modo pesquisa | v0.8–0.9 |

<p align="center"><img src="docs/figuras/control-tower-conceitual.png" alt="Mockup conceitual da Control Tower, com indicadores fictícios" width="75%"><br>
<sub>Mockup conceitual: números e rede fictícios, não são resultados do Daedalus.</sub></p>

### SDK pretendido (ainda não existe)

```python
from daedalus import AviationNetwork
from daedalus.simulation import HistoricalReplay
from daedalus.analytics import ResilienceReport

network = AviationNetwork.from_bts(start_date="2024-01-01", end_date="2024-12-31", operations="domestic")
network.validate()
results = HistoricalReplay(network=network, date="2024-06-15").run()
ResilienceReport.from_results(results).export(format="parquet", path="./outputs/")
```

### Contrato de resultado

Todo resultado declara de onde vem e o que é:

```json
{
  "run_id": "<identificador>",
  "mode": "historical_replay | predictive | counterfactual",
  "data_version": "<manifest_hash>",
  "cutoff_utc": "<timestamp>",
  "metrics": {"<metric>": "<value>"},
  "coverage": {"eligible": "<n>", "excluded": "<n>"},
  "evidence_type": "observed | estimated | simulated",
  "limitations": ["<quality_flag>"],
  "artifacts": ["<reference>"]
}
```

## LLM, RAG e MCP

<p align="center"><img src="docs/figuras/assistente-llm.png" alt="Assistente separado do motor de cálculo" width="65%"></p>

A LLM é uma interface explicativa. Ela escolhe ferramentas de leitura (`query_flight_history`, `get_aircraft_rotation`,
`forecast_delay`, `run_simulation`, `explain_prediction`, `get_model_metrics`), mas o número vem sempre do Core, com `run_id` e
versão dos dados. Documentos e saídas de ferramentas são dados não confiáveis; nenhum agente altera sistemas externos.
