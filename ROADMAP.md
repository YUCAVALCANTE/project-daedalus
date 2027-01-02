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

### v0.2 Data Engine · jan – fev 2027 · ✅ concluída em 12/12/2026

**Critério de aceite:** Pipeline idempotente e qualidade documentada.

- [x] Ingestão BTS 2024 (12 meses + meses vizinhos) com manifesto e SHA-256
- [x] Camadas bronze/silver em Parquet, UTC
- [x] Relatório de completude (matrícula ausente, nulos por companhia e aeroporto)
- [x] CLI `daedalus ingest` e `daedalus silver` ([como usar](data/README.md))

**Execução com dados reais (observado, 12/12/2026):** 14 meses do BTS, de dez/2023 a jan/2025, baixados e processados numa
máquina local (Windows) com `daedalus ingest bts` e `daedalus silver bts`. Das **8.189.202** linhas do bronze,
**8.118.733** etapas foram para a silver e **70.469 (0,86%)** ficaram em quarentena, entre 0,61% e 1,09% por mês.

| Mês | Linhas no bronze | Etapas na silver | Em quarentena |
|---|---:|---:|---:|
| 2023-12 | 570.394 | 564.767 | 5.627 (0,99%) |
| 2024-01 | 547.271 | 541.453 | 5.818 (1,06%) |
| 2024-02 | 519.221 | 513.585 | 5.636 (1,09%) |
| 2024-03 | 591.767 | 585.486 | 6.281 (1,06%) |
| 2024-04 | 582.185 | 576.649 | 5.536 (0,95%) |
| 2024-05 | 609.743 | 604.907 | 4.836 (0,79%) |
| 2024-06 | 611.132 | 607.107 | 4.025 (0,66%) |
| 2024-07 | 634.613 | 630.501 | 4.112 (0,65%) |
| 2024-08 | 619.025 | 615.137 | 3.888 (0,63%) |
| 2024-09 | 582.622 | 579.046 | 3.576 (0,61%) |
| 2024-10 | 615.497 | 611.244 | 4.253 (0,69%) |
| 2024-11 | 575.404 | 570.345 | 5.059 (0,88%) |
| 2024-12 | 590.581 | 584.645 | 5.936 (1,01%) |
| 2025-01 | 539.747 | 533.861 | 5.886 (1,09%) |

O bronze de cada mês é a soma da silver com a quarentena. Ainda pendente: versionar os manifestos
(`data/manifests/bts/`) e publicar o relatório de completude, que por enquanto só existe na máquina onde rodou. Antes de
usar a silver na v0.3, conferir no relatório os motivos da quarentena e a taxa de matrícula ausente.

### v0.3 Temporal Network · fev – mar 2027 · ✅ concluída em 12/12/2026

**Critério de aceite:** Rotações reconstruídas e inconsistências auditáveis.

- [x] Reconstrução de rotações por matrícula com códigos de motivo
- [x] Tabela de arestas com `available_at` e confiança
- [x] Auditoria estratificada por companhia, aeroporto e época
- [x] Baseline DPE comparado com `LateAircraftDelay`

**Execução com dados reais (observado, 12/12/2026):** BTS de dez/2023 a jan/2025, depois da correção do fuso de PBI (a
quarentena da silver caiu de 70.469 para 6 linhas).

| Etapa | Resultado |
|---|---|
| Etapas elegíveis (com matrícula, não canceladas) | 8.074.261 (114.935 canceladas fora; nenhuma sem matrícula) |
| Pares candidatos → arestas aceitas | 8.068.121 → **7.424.742 (92,0%)**; entre 89,5% e 93,0% por mês |
| Recusas | 643.379: solo acima de 12 h 480.746 · destino ≠ origem 139.378 · anterior desviado 19.770 · sobreposição real 2.790 · partida simultânea 695 |
| Aceitação por companhia | de 84,6% (G4) a 96,1% (WN) |
| DPE × `LateAircraftDelay` (avaliação jul–dez/2024; `T_min` calibrado em dez/2023–jun/2024) | 631.609 arestas elegíveis (19,2%): MAE 11,4 min, viés −1,2 min, correlação 0,76, precisão 88,0%, revocação 83,8% |

O DPE concorda bem com o campo reportado na maioria das companhias (correlação ≥ 0,84 em 9E, AS, B6, DL, G4, HA, MQ, WN,
YX), mas destoa em OO (correlação 0,37, viés +13,6 min, precisão 38,7%) e NK (precisão 55,5%), onde o baseline aponta
propagação que a companhia não reporta, e em AA e UA, que reportam mais atraso da aeronave anterior do que o baseline
explica (viés −11,2 e −6,8 min). São concordâncias com um proxy, não validação causal; entender essas diferenças é
pergunta para a v0.4. Relatórios completos ficam em `data/reports/bts/` na máquina onde rodou.

### v0.4 Predictive · fev – mar 2027 · ✅ concluída em 25/12/2026

**Critério de aceite:** Baselines e divisão temporal reproduzíveis.

- [x] Divisão 2019–2023 / 2024 / 2025 bloqueado ([ADR 0010](docs/adr/0010-divisao-temporal-e-corte.md))
- [x] Features point-in-time com as-of joins
- [x] Baselines E01–E02 (mediana, regressão, XGBoost)
- [x] Testes de vazamento temporal

**Execução com dados reais (observado, 25/12/2026):** 73 meses do BTS, de dez/2018 a dez/2024. Das 39.355.715 linhas do bronze,
39.354.087 etapas foram para a silver e 1.628 ficaram em quarentena (1.390 delas por aeroporto sem fuso conhecido, até out/2019).
A conferência de vazamento passou em quatro meses reais, com cerca de 1,2 milhão de comparações.

| Previsão 60 min antes, medida em 2024 | MAE (min) | PR-AUC ≥ 15 min |
|---|---:|---:|
| Mediana histórica | 18,65 | 0,321 |
| Regressão linear | 17,85 | 0,501 |
| XGBoost | 17,06 | 0,545 |

O XGBoost vence nos quatro horizontes e é o baseline a bater na v0.5. Tabela completa, intervalos e limites em
[`benchmarks/`](benchmarks/README.md). As diferenças de OO, NK, AA e UA no DPE (v0.3) continuam em aberto.

### v0.5 Graph Intelligence · mar – abr 2027 · ✅ concluída em 26/12/2026

**Critério de aceite:** Comparação justa entre GNN e baselines fortes.

- [x] Features de grafo para modelos tabulares
- [x] GCN, GraphSAGE, GAT e modelo temporal
- [x] Previsão por quantis (P10/P50/P90) e cobertura
- [x] Benchmarks E03–E05 e E08 com intervalo de confiança

**Execução com dados reais (observado, 26/12/2026):** mesmos voos da v0.4, com protocolo fixado antes no
[ADR 0011](docs/adr/0011-comparacao-gnn-baselines.md).

| Previsão 60 min antes, medida em 2024 | MAE (min) | PR-AUC ≥ 15 min |
|---|---:|---:|
| XGBoost (v0.4), com mais rodadas | 17,04 | 0,548 |
| XGBoost com vizinhos e rotação inferida | 15,56 | 0,641 |
| Rede em grafo com atenção (GAT) | 15,36 | 0,645 |
| *Teto: GAT com a rotação real, só conhecida na partida* | *13,01* | *0,753* |

A GAT vence o XGBoost nos quatro horizontes, mas por pouco (0,19 a 0,27 min): a maior parte do ganho vem da informação do grafo,
sobretudo do voo anterior da aeronave. O tempo de cada evento não ajudou (E05). O caminho com mais espaço é inferir melhor a rotação,
que hoje acerta 56,9% dos voos. Detalhes e limites em [`benchmarks/`](benchmarks/README.md).

### v0.5.1 Brazil Transfer · abr – mai 2027 · ✅ concluída em 02/01/2027

**Critério de aceite:** Cobertura de matrícula medida, rotações brasileiras auditáveis e resposta à RQ08, mesmo que negativa.

**O que já se sabe (observado, execução de 25/12/2026, [detalhes](docs/data_dictionary/viabilidade-anac.md)):**

- O **VRA** tem horários previstos e reais e cancelamentos, mas **não tem matrícula**. Sozinho, não permite reconstruir rotações.
- A **Movimentação Aeroportuária** (dados do RIMA) tem um registro por pouso ou decolagem, com **matrícula**
  (`NR_AERONAVE_MARCAS`), número do voo, horário previsto, calço e toque ([metadados](https://www.anac.gov.br/acesso-a-informacao/dados-abertos/areas-de-atuacao/operador-aeroportuario/dados-de-movimentacao-aeroportuaria/60-dados-de-movimentacao-aeroportuaria)). Cobre 45 a 60
  aeroportos no recorte, então parte das etapas aparece em uma ponta só.
- Juntando as duas bases, **98,4%** dos 2.164.856 voos domésticos de abr/2022 a dez/2024 têm matrícula (99,3% em 2024). Os 33
  meses passam nos limites do [ADR 0009](docs/adr/0009-cobertura-minima-anac.md); antes disso há falhas demais.
- **Decisão: seguir com o recorte de abr/2022 a dez/2024.** O treino brasileiro fica com abr/2022 a dez/2023 e a validação, com 2024.

**Etapa 1 · Viabilidade** · ✅ concluída em 25/12/2026

- [x] Conferir condições de uso, período disponível e fuso dos horários de cada conjunto, e registrar no catálogo
- [x] Medir em um mês de 2024 a matrícula ausente e a junção Movimentação × VRA
- [x] Fixar em ADR o limite mínimo de cobertura, por companhia e aeroporto, antes de medir os outros meses
- [x] Repetir a medição nos outros meses e decidir entre seguir, restringir o recorte ou parar

**Etapa 2 · Dados e rotações** · ✅ concluída em 26/12/2026

- [x] `daedalus ingest anac` com manifesto e SHA-256
- [x] Silver no mesmo contrato `flight_leg`: decolagem e pouso unidos em uma etapa, horários em UTC, quarentena com motivo
- [x] Rotações por matrícula com as regras da v0.3 e auditoria comparável à dos EUA

**Execução com dados reais (observado):** 2.188.289 arestas aceitas de 2.404.573 pares (91,0%; 95,3% só nos domésticos), contra
92,0% nos EUA. Azul, LATAM e Gol ficam entre 95,3% e 96,9%. Números, regras e cuidados em
[anac.md](docs/data_dictionary/anac.md).

**Etapa 3 · Transferência (RQ08)** · ✅ concluída em 02/01/2027

- [x] DPE calibrado no Brasil e avaliado contra o atraso observado na etapa seguinte
- [x] Modelos da v0.4 e v0.5 em três versões: treinados nos EUA, ajustados com dados brasileiros e treinados só no Brasil
- [x] Relatório EUA × Brasil com intervalo de confiança e as diferenças de cobertura entre as fontes

**Resultado (observado em 2024, 60 minutos antes da partida, [detalhes](benchmarks/README.md)):** a arquitetura transfere. Treinada
no Brasil, a GAT tem MAE de 10,12 min, contra 12,74 da mediana histórica, e repete a ordem vista nos EUA. O modelo americano sem
ajuste também funciona (10,77), mas um mês de dados brasileiros já basta para superar o XGBoost com grafo americano. Com os 20 meses
disponíveis, começar pelo modelo americano não traz ganho relevante.

**Limitação conhecida:** o Brasil não tem um campo equivalente ao `LateAircraftDelay` identificado até aqui, então a comparação
feita na v0.3 não se repete. A validação é a mesma dos EUA (2024), com **2025 bloqueado** também no Brasil, mas o
treino é mais curto e não tem período anterior à pandemia. A comparação precisa usar a mesma janela nos dois países.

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
| Cobertura insuficiente de matrícula no Brasil (VRA/RIMA) | alta / alto | Começar pelo BTS; medir a junção antes de expandir (v0.5.1, etapa 1) |
| Matrículas ausentes e trocas de aeronave | média / alto | Flags, validade e abstenção |
| Vazamento temporal | alta / crítico | Cutoffs, as-of joins, testes e protocolo bloqueado |
| GNN não supera o baseline | média / médio | Publicar o resultado e manter o modelo simples |
| Simulação mal calibrada | média / alto | Avaliar em períodos retidos e testar invariantes |
| Interpretação causal indevida | alta / alto | Separar associação, proxy e causalidade |
| Uso operacional inadequado | média / crítico | Escopo de pesquisa, avisos, sem controle ao vivo |
