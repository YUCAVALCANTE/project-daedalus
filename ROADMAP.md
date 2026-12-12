# Roadmap

Plano de desenvolvimento individual em tempo parcial, de **janeiro a junho de 2027**. Os prazos são estimativas de esforço, não
promessa de entrega: as etapas se sobrepõem e podem ser replanejadas. Uma release só fecha quando cumpre o critério de aceite;
mudanças de pergunta, dados, divisão temporal, métricas ou arquitetura são registradas em ADR/RFC antes de olhar o teste final.

<p align="center"><img src="docs/figuras/roadmap.png" alt="Cronograma de 12 meses" width="85%"></p>

| Mês do projeto | Calendário |
|---|---|
| 1 | jan 2027 |
| 2–3 | fev – mar 2027 |
| 3–5 | mar – mai 2027 |
| 5–6 | mai – jun 2027 |

## Releases

### v0.1 Foundation · jan 2027

**Critério de aceite:** Fontes, revisão de literatura, contratos de dados e recorte aprovados.

- [x] README, escopo, licença e ADRs iniciais
- [ ] Matriz de evidências da literatura
- [x] Catálogo de fontes com condições de uso ([catálogo](docs/data_dictionary/catalogo-de-fontes.md))
- [x] Contratos de dados (modelo canônico) em JSON Schema ([schemas](src/daedalus/domain/schemas))

### v0.2 Data Engine · jan – fev 2027

**Critério de aceite:** Pipeline idempotente e qualidade documentada.

- [ ] Ingestão BTS 2024 (12 meses + meses vizinhos) com manifesto e SHA-256 (código pronto; falta rodar e versionar os manifestos)
- [x] Camadas bronze/silver em Parquet, UTC
- [ ] Relatório de completude (matrícula ausente, nulos por companhia e aeroporto) (código pronto; falta gerar com os dados reais)
- [x] CLI `daedalus ingest` ([como usar](data/README.md))

### v0.3 Temporal Network · fev – mar 2027

**Critério de aceite:** Rotações reconstruídas e inconsistências auditáveis.

- [ ] Reconstrução de rotações por matrícula com códigos de motivo
- [ ] Tabela de arestas com `available_at` e confiança
- [ ] Auditoria estratificada por companhia, aeroporto e época
- [ ] Baseline DPE comparado com `LateAircraftDelay`

### v0.4 Predictive · fev – mar 2027

**Critério de aceite:** Baselines e divisão temporal reproduzíveis.

- [ ] Divisão 2019–2023 / 2024 / 2025 bloqueado
- [ ] Features point-in-time com as-of joins
- [ ] Baselines E01–E02 (mediana, regressão, XGBoost)
- [ ] Testes de vazamento temporal

### v0.5 Graph Intelligence · mar – abr 2027

**Critério de aceite:** Comparação justa entre GNN e baselines fortes.

- [ ] Features de grafo para modelos tabulares
- [ ] GCN, GraphSAGE, GAT e modelo temporal
- [ ] Previsão por quantis (P10/P50/P90) e cobertura
- [ ] Benchmarks E03–E05 e E08 com intervalo de confiança

### v0.6 Simulation · mar – mai 2027

**Critério de aceite:** Invariantes do simulador e avaliação fora da calibração.

- [ ] Simulador de eventos discretos (SimPy)
- [ ] Modos replay, preditivo e contrafactual
- [ ] Testes de invariantes e de propriedade
- [ ] Benchmark E06 (simulação × híbrido)

### v0.7 Resilience · abr – jun 2027

**Critério de aceite:** Métricas de resiliência sem dupla contagem.

- [ ] Atraso reacional, DAR, tempo de recuperação e tamanho da cascata
- [ ] Atribuição por simulações pareadas
- [ ] Relatório de resiliência por aeroporto e companhia, normalizado por exposição

### v0.8–0.9 Platform · mai – jun 2027

**Critério de aceite:** API, SDK, CLI e interface com evidências.

- [ ] SDK Python e API FastAPI versionada
- [ ] Control Tower (React + MapLibre) em modo pesquisa
- [ ] Servidor MCP somente leitura
- [ ] Benchmark E10 (desempenho)

### v1.0 Research Release · jun 2027

**Critério de aceite:** Reprodução completa, artigo, documentação e licença.

- [ ] Teste final em 2025
- [ ] Artigo e relatório reproduzível
- [ ] Release no PyPI e documentação de uso

## Research Sprint 01 (jan 2027)

**Pergunta:** é possível reconstruir rotações históricas com consistência mensurável e estimar a parcela de atraso transmitida
aos voos seguintes?

| ID | Atividade | Evidência de conclusão |
|---|---|---|
| S01 | Criar repositório e documentação | README, escopo, licença, ADRs ✅ |
| S02 | Catalogar literatura | Matriz de evidências e referências |
| S03 | Baixar 12 meses do BTS | Manifestos, hashes, contagem por partição |
| S04 | Definir dicionário e qualidade | Schema e relatório de dados ausentes |
| S05 | Normalizar horários e identificadores | Testes de fuso horário e identidade |
| S06 | Reconstruir rotações | Tabela de arestas e motivos de exclusão |
| S07 | Analisar margens e inconsistências | Distribuições reais e auditoria estratificada |
| S08 | Implementar baseline DPE | Código, testes e parâmetros versionados |
| S09 | Comparar com `LateAircraftDelay` | Relatório de erros, cobertura e limitações |
| S10 | Publicar release de pesquisa | Código, instruções e resultados reproduzíveis |

**Entregável mínimo independente:** biblioteca de ingestão, normalização, reconstrução de rotações e cálculo de margem, com
notebook de exploração, relatório e CLI. A próxima fase depende da qualidade observada dos vínculos; se os dados não permitirem
uma avaliação, a pergunta é restringida em vez de fabricar dados.

## Publicações previstas

Cada motor pode virar um artigo técnico: a geometria das redes aéreas · engenharia de dados aeroportuários · grafos temporais ·
matemática da propagação · GNN aplicadas à aviação · ML tradicional × DL (incluindo resultados negativos) · simulação de eventos
discretos · previsão probabilística · engenharia de contexto (RAG e MCP) · Daedalus como infraestrutura aberta.

## Riscos principais

| Risco | Prob. / impacto | Mitigação |
|---|---|---|
| Cobertura insuficiente de VRA/RIMA | alta / alto | Começar pelo BTS; medir a junção antes de expandir |
| Matrículas ausentes e trocas de aeronave | média / alto | Flags, validade e abstenção |
| Vazamento temporal | alta / crítico | Cutoffs, as-of joins, testes e protocolo bloqueado |
| GNN não supera o baseline | média / médio | Publicar o resultado e manter o modelo simples |
| Simulação mal calibrada | média / alto | Avaliar em períodos retidos e testar invariantes |
| Interpretação causal indevida | alta / alto | Separar associação, proxy e causalidade |
| Uso operacional inadequado | média / crítico | Escopo de pesquisa, avisos, sem controle ao vivo |
