<p align="center"><img src="docs/figuras/capa.png" alt="Céu azul com um avião branco e seu rastro sobre as nuvens; em traço fino, uma rede de rotas entre aeroportos com um ponto de atraso irradiando para os vizinhos" width="100%"></p>

<h1 align="center">Project Daedalus</h1>

<p align="center"><b>Open Aviation Network Intelligence &amp; Simulation Engine</b><br>
Infraestrutura aberta para reconstruir, prever e simular a propagação de atrasos na aviação comercial.</p>

<p align="center">
<img alt="status" src="https://img.shields.io/badge/status-proposta%20de%20pesquisa-5856d6">
<img alt="início" src="https://img.shields.io/badge/in%C3%ADcio-jan%2F2027-007aff">
<img alt="v1.0" src="https://img.shields.io/badge/v1.0-jun%2F2027-34c759">
<img alt="licença" src="https://img.shields.io/badge/licen%C3%A7a-Apache%202.0-8e8e93">
</p>

<p align="center"><a href="https://yucavalcante.com/project-daedalus/"><b>Página do projeto</b></a> · <a href="ROADMAP.md">Roadmap</a> · <a href="ARCHITECTURE.md">Arquitetura</a> · <a href="research/proposta/Project_Daedalus_v0.1.docx">Proposta técnica (v0.1)</a></p>

> **Status: proposta de pesquisa (v0.1, 5/12/2026).** O pipeline de dados, as rotações e os primeiros baselines de previsão já rodaram com dados reais do BTS; os resultados estão no [roadmap](ROADMAP.md) e em [benchmarks](benchmarks/README.md), medidos em 2024. As redes em grafo já foram comparadas com o XGBoost (v0.5). Simulação e resiliência ainda são plano, e o teste final (2025) segue bloqueado.

---

## O problema

Um voo atrasado raramente atrasa sozinho. A mesma aeronave faz a etapa seguinte, e se o tempo de solo não absorve o atraso, ele passa adiante: é a **propagação de atrasos** (*delay propagation*). Prever um voo isolado é diferente de entender como o atraso se espalha pela rede.

Nos EUA, de janeiro a setembro de 2026, o BTS registrou 5.298.998 operações domésticas, com **22,92% de chegadas atrasadas** (15 min ou mais), 2,05% de cancelamentos e 0,34% de desvios. Atraso registrado não é atraso propagado: separar os dois é parte da pesquisa.

<p align="center"><img src="docs/figuras/bts-atrasos-2017-2026.png" alt="Percentual de chegadas atrasadas, janeiro a setembro de cada ano, 2017 a 2026" width="85%"><br>
<sub>Chegadas atrasadas, jan–set de cada ano. Fonte: BTS, consulta de 05/12/2026.</sub></p>

## Pergunta central

> Em que medida uma arquitetura híbrida de **grafos temporais**, **simulação de eventos discretos** e **aprendizado de máquina** consegue reconstruir e prever a propagação de atrasos com dados operacionais e meteorológicos públicos?

A primeira hipótese: saber a **rotação da aeronave** (qual voo ela fez antes) melhora a previsão do atraso seguinte, em comparação com modelos que ignoram essa dependência. O projeto **não parte do princípio de que uma GNN é melhor**: ele monta um protocolo para medir se, quando e por que a complexidade extra compensa. Resultado nulo ou negativo é resultado válido.

| Hipótese | Como testar |
|---|---|
| **H1 · topologia** | Modelos com e sem relações de rotação, com as mesmas informações disponíveis |
| **H2 · restrições** | Taxa de previsões fisicamente impossíveis com e sem projeção de restrições |
| **H3 · não linearidade** | Resposta ao atraso inicial em estados diferentes da rede |
| **H4 · híbrido** | Simulação, ML e combinação híbrida em períodos fora da calibração |

As oito perguntas de pesquisa estão em [research/perguntas-e-hipoteses.md](research/perguntas-e-hipoteses.md).

## Os cinco motores

<p align="center"><img src="docs/figuras/arquitetura.png" alt="Arquitetura: fontes BTS/ANAC e METAR, ingestão, lakehouse, grafo temporal, propagação/ML e simulação, resiliência, e as interfaces SDK/CLI, API/MCP e Control Tower" width="80%"></p>

| Motor | O que faz | Pasta |
|---|---|---|
| **TAGE** · Temporal Aviation Graph Engine | Reconstrói o grafo de voos, aeronaves, aeroportos e clima no tempo; cada aresta guarda validade e momento em que a informação ficou disponível | [`temporal_graph/`](src/daedalus/temporal_graph) |
| **DPE** · Delay Propagation Engine | Regra matemática de transmissão: margem de solo `B = S_dep(j) − S_arr(i) − T_min` e atraso residual `P = max(0, D(i) − B)` | [`propagation/`](src/daedalus/propagation) |
| **AGI** · Aviation Graph Intelligence | Compara baselines, modelos tabulares (XGBoost, LightGBM), sequenciais e GNN, com previsão por quantis (P10/P50/P90) | [`machine_learning/`](src/daedalus/machine_learning) |
| **DESE** · Discrete Event Simulation Engine | Simulação de eventos discretos: replay histórico, simulação preditiva e contrafactual | [`simulation/`](src/daedalus/simulation) |
| **NRAE** · Network Resilience &amp; Attribution | Métricas de resiliência e atribuição: atraso reacional, *Delay Amplification Ratio*, tempo de recuperação, tamanho da cascata | [`resilience/`](src/daedalus/resilience) |

A matemática de cada motor está em [docs/mathematical_models/](docs/mathematical_models) e as decisões de arquitetura em [docs/adr/](docs/adr).

## Roadmap e prazos

Desenvolvimento individual em tempo parcial, a partir de **janeiro de 2027**. As etapas se sobrepõem e podem ser replanejadas; cada release só fecha quando passa no seu critério de aceite.

| Período | Release | Critério de aceite |
|---|---|---|
| jan 2027 | **v0.1 Foundation** | Fontes, revisão de literatura, contratos de dados e recorte aprovados |
| jan – fev 2027 | **v0.2 Data Engine** ✅ | Pipeline idempotente (BTS 12 meses) e qualidade documentada |
| fev – mar 2027 | **v0.3 Temporal Network** ✅ | Rotações reconstruídas e inconsistências auditáveis |
| fev – mar 2027 | **v0.4 Predictive** ✅ | Baselines e divisão temporal reproduzíveis |
| mar – abr 2027 | **v0.5 Graph Intelligence** ✅ | Comparação justa entre GNN e baselines fortes |
| abr – mai 2027 | **v0.5.1 Brazil Transfer** ✅ | Cobertura de matrícula medida, rotações brasileiras auditáveis e RQ08 respondida |
| mar – mai 2027 | **v0.6 Simulation** | Invariantes do simulador e avaliação fora da calibração |
| abr – jun 2027 | **v0.7 Resilience** | Métricas de resiliência sem dupla contagem |
| mai – jun 2027 | **v0.8–0.9 Platform** | API, SDK, CLI e interface com evidências |
| jun 2027 | **v1.0 Research Release** | Reprodução completa, artigo, documentação e licença |

Detalhes, entregáveis e o primeiro sprint em [ROADMAP.md](ROADMAP.md). Cada release é um *milestone* no GitHub.

### Primeira entrega (Research Sprint 01, jan 2027)

> É possível reconstruir rotações históricas com consistência mensurável e estimar a parcela de atraso transmitida aos voos seguintes?

Uma biblioteca de ingestão, normalização, reconstrução de rotações e cálculo de margem sobre **12 meses de dados BTS (2024)**, com notebook de exploração, CLI e um relatório que compara o atraso estimado pelo DPE com o campo `LateAircraftDelay` reportado pelas companhias. Não exige GNN, dashboard, agentes nem simulação completa.

### Treino com GPU

[![Abrir no Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/YUCAVALCANTE/project-daedalus/blob/main/notebooks/colab/treino_gnn.ipynb)

As redes da v0.5 couberam na CPU: `daedalus experimento e03-e08` roda inteiro num computador de 4 núcleos e 16 GB, e usa a GPU se
houver uma. O caminho pela GPU gratuita do Google Colab, pelo botão acima ou do terminal
(`python ferramentas/colab/disparar_treino.py`), continua pronto para redes maiores, ainda com um grafo sintético que só valida o
caminho. Veja [notebooks/](notebooks/README.md) e o [ADR 0007](docs/adr/0007-treino-gnn-na-gpu-do-colab.md).

## Dados

| Fonte | Papel |
|---|---|
| [BTS Reporting Carrier On-Time Performance](https://www.transtats.bts.gov/Fields.asp?gnoyr_VQ=FGJ) | Base primária: etapas de voo, **matrícula da aeronave**, horários e causas de atraso |
| [ANAC VRA](https://www.anac.gov.br/acesso-a-informacao/dados-abertos/areas-de-atuacao/voos-e-operacoes-aereas/voo-regular-ativo-vra/62-voo-regular-ativo-vra) e [Movimentação Aeroportuária](https://www.anac.gov.br/acesso-a-informacao/dados-abertos/areas-de-atuacao/operador-aeroportuario/dados-de-movimentacao-aeroportuaria/60-dados-de-movimentacao-aeroportuaria) (RIMA) | Transferência para o Brasil (v0.5.1): o VRA traz horários e cancelamentos; a matrícula vem do RIMA, com [cobertura medida de 2019 a 2024](docs/data_dictionary/viabilidade-anac.md) |
| [Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu/request/download.phtml) (METAR) e DECEA REDEMET | Meteorologia observada e prevista |

O projeto começa pelos EUA porque o BTS identifica a aeronave em cada voo, o que permite reconstruir as rotações. **Só dados reais contam como evidência**: dados artificiais aparecem apenas em testes e na validação do caminho de treino, sempre identificados. Dicionário de dados em [docs/data_dictionary/](docs/data_dictionary).

## Validação

<p align="center"><img src="docs/figuras/protocolo-validacao.png" alt="Treino 2019 a 2023, validação 2024, teste 2025 bloqueado" width="70%"></p>

* **Divisão temporal**: treino 2019–2023, validação 2024, **teste 2025 bloqueado** até o protocolo ser congelado. Anos de pandemia tratados como regime à parte.
* **Sem vazamento**: cada atributo tem `available_at`; *as-of joins*; causas de atraso e matrícula futura nunca entram como entrada de previsão.
* **Comparações justas**: onze benchmarks (E01–E11), do baseline de mediana ao GNN temporal e à transferência EUA–Brasil, com intervalos de confiança por reamostragem em blocos de tempo.

## Princípios

1. **Evidência real e rastreável**: cada arquivo tem URL, data, hash SHA-256 e versão do schema.
2. **Associação não é causa**: uma aresta de rotação é evidência de dependência, não prova de causalidade.
3. **A LLM explica, não calcula** ([ADR 004](docs/adr/0004-llm-fora-do-calculo.md)): o assistente consulta ferramentas somente leitura; todo número aponta para `run_id` e versão dos dados.
4. **Simples antes de complexo**: monólito modular em Python, Parquet e DuckDB. Sem Kafka, Spark ou Kubernetes até haver necessidade medida ([ADR 006](docs/adr/0006-sem-infra-distribuida-no-mvp.md)).
5. **Ferramenta de pesquisa**: não é sistema de controle, despacho ou suporte certificado a decisões operacionais.

## Estrutura

```
project-daedalus/
├── research/          # pergunta, hipóteses, revisão de literatura, proposta técnica
├── docs/              # arquitetura, ADRs, modelos matemáticos, dicionário de dados, página do projeto
├── configs/           # fontes de dados, experimentos, modelos e simulação (declarativo)
├── src/daedalus/      # pacote Python: um subpacote por domínio (ainda só a estrutura)
│   ├── domain/  ingestion/  data_quality/  storage/
│   ├── temporal_graph/  propagation/  machine_learning/  simulation/  resilience/
│   └── explainability/  evaluation/  api/  mcp/  cli/
├── notebooks/  benchmarks/  apps/control_tower/
├── tests/             # unit, integration, regression, property_based, performance
└── data/              # fora do Git; só manifestos
```

## Stack prevista

Python · Polars · DuckDB · PyArrow/Parquet · Pandera · NetworkX · PyTorch Geometric · scikit-learn · XGBoost · LightGBM · PyTorch · SimPy · MLflow · Optuna · FastAPI · React · MapLibre · deck.gl · Ollama · MCP · Docker · GitHub Actions

## Como citar

Veja [CITATION.cff](CITATION.cff). Título científico preliminar: *Daedalus: An Open Data-Driven Framework for Temporal Graph Modeling, Delay Propagation and Resilience Analysis in Commercial Aviation Networks.*

## Referências principais

* Fleurquin, Ramasco e Eguíluz (2013). [Systemic delay propagation in the US airport network](https://doi.org/10.1038/srep01159). *Scientific Reports*.
* Sternberg et al. (2016). [An analysis of Brazilian flight delays based on frequent patterns](https://doi.org/10.1016/j.tre.2016.09.013). *Transportation Research Part E*.
* [Graph-Based Multi-Horizon Forecasting of Airport Delay Propagation](https://doi.org/10.3390/app16147110) (2026). *Applied Sciences*: alerta contra assumir que grafos sempre vencem.

Lista completa e protocolo de revisão em [research/revisao-literatura.md](research/revisao-literatura.md).

---

Apache 2.0 · Yury Cavalcante · [yucavalcante.com](https://yucavalcante.com) · [LinkedIn](https://www.linkedin.com/in/yucavalcante/)
