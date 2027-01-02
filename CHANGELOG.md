# Changelog

## v0.5.1 Brazil Transfer concluída: E11 (02/01/2027)

- `daedalus experimento e11`: modelos treinados nos EUA, ajustados com voos brasileiros e treinados só no Brasil, avaliados nos voos
  domésticos de 2024. Protocolo no ADR 0012. `features` e `malha` passam a aceitar `anac`.
- Resultado 60 minutos antes da partida: MAE de 12,74 min na mediana brasileira, 10,77 na GAT americana sem ajuste e 10,12 na GAT
  treinada no Brasil. A arquitetura transfere; com 20 meses de dados daqui, o treino americano não traz ganho relevante.
- DPE comparado com o atraso observado na etapa seguinte nos dois países.
- A ingestão da ANAC reconhece arquivos republicados com as mesmas linhas em outra ordem.

## v0.5 Graph Intelligence concluída: E03, E04, E05 e E08 (26/12/2026)

- `daedalus malha bts`: grafo de voos com o estado de cada vizinho no instante da previsão e o voo anterior da aeronave, inferido
  do histórico com 24 horas de antecedência. `--conferir` repete o teste de vazamento em dados reais.
- `daedalus experimento e03-e08`: XGBoost com e sem grafo, MLP, LSTM, GCN, GraphSAGE, GAT e GAT temporal, com quantis e retomada.
- Resultado em 2024, 60 minutos antes da partida: MAE de 17,04 min no XGBoost da v0.4, 15,56 no XGBoost com grafo e 15,36 na GAT.
- ADR 0011 fixa o protocolo da comparação. As redes couberam na CPU; o Colab fica para redes maiores.

## Dados e rotações do Brasil (26/12/2026)

- `daedalus ingest anac`, `silver anac`, `rotacoes anac` e `auditoria anac`: VRA e RIMA viram `flight_leg` em UTC, com
  quarentena por motivo, e passam pelas mesmas regras de rotação dos EUA.
- Primeira execução, de abr/2022 a dez/2024: 2.188.289 arestas aceitas de 2.404.573 pares (91,0%; 95,3% nos domésticos).

## Página do projeto com visual orgânico (26/12/2026)

- Nova cara para a página nos três idiomas: fundo claro, títulos grandes, um céu de alvorada em gradiente sedoso com o
  avião e o rastro, faixas de vento que derivam devagar (paradas com "reduzir movimento") e modo escuro de entardecer.
- O exemplo GRU → BSB → REC → SSA virou um quadro sobre o céu, com a coluna do atraso que passa adiante; os motores
  ganharam destaque para a primeira entrega; fontes de dados aparecem logo abaixo do topo.
- Continua sem script e sem estilo inline (a CSP não mudou). Entram Inter Tight 500 e JetBrains Mono 400, servidas pelo
  próprio site, ambas sob a SIL Open Font License.
- O roadmap da página ganha a fase v0.5.1 Brazil Transfer e marca v0.2, v0.3 e v0.4 como concluídas; o aviso de status
  passa a dizer que a pesquisa está em andamento.

## v0.4 Predictive concluída: E01 e E02 (25/12/2026)

- `daedalus experimento e01-e02`: mediana histórica, regressão linear e XGBoost para o atraso de partida, com intervalos por
  reamostragem de semanas e registro no contrato `experiment_run`.
- Resultado em 2024, 60 minutos antes da partida: MAE de 18,65, 17,85 e 17,06 min; PR-AUC de 0,321, 0,501 e 0,545.
- Manifestos dos 73 meses do BTS (dez/2018 a dez/2024) versionados em `data/manifests/bts/`.

## Divisão temporal e features point-in-time (25/12/2026)

- Divisão do protocolo em código (`daedalus.evaluation.particoes`): treino 2019–2023, validação 2024, 2025 recusado. A
  pandemia (mar/2020 a dez/2021) é um regime à parte (ADR 0010).
- `daedalus features bts`: features conhecidas 30, 60, 120 e 180 minutos antes da partida, com as-of joins por horário de
  disponibilidade. Causas de atraso, matrícula e rotação do voo previsto não entram.
- Testes de vazamento: o futuro é trocado por ruído e nenhuma feature pode mudar. A mesma conferência roda nos dados reais com
  `--conferir`.

## Viabilidade dos dados da ANAC (25/12/2026)

- `daedalus viabilidade anac`: baixa VRA e Movimentação Aeroportuária com manifesto, junta voo a voo e aplica os limites do
  ADR 0009. Resultado: seguir com o recorte de abr/2022 a dez/2024, em que 98,4% dos voos domésticos têm matrícula.
- Correção no download, que vale também para o BTS: uma conexão cortada no meio agora é recusada, em vez de virar arquivo e
  manifesto incompletos.

## Fase do Brasil no roadmap (25/12/2026)

- Nova fase **v0.5.1 Brazil Transfer**: viabilidade, dados e rotações, e transferência EUA–Brasil (RQ08). O VRA não traz
  matrícula; ela vem da Movimentação Aeroportuária (RIMA).

## v0.3 Temporal Network concluída (12/12/2026)

- Primeira execução real das rotações e do DPE: 7.424.742 arestas aceitas de 8.068.121 pares (92,0%); DPE contra
  `LateAircraftDelay` em jul–dez/2024 com MAE 11,4 min, correlação 0,76, precisão 88,0% e revocação 83,8%. Números por
  companhia no ROADMAP.

## Auditoria das rotações e DPE baseline (12/12/2026)

- `daedalus auditoria bts`: aceitação, motivos de recusa, margem negativa e quantis de solo por mês, companhia e aeroporto.
- `daedalus dpe bts`: `T_min` por quantil baixo do solo real (aeroporto × companhia, com recuo), margem `B`, residual
  `P = max(0, D − B)` e incremento herdado, comparados com `LateAircraftDelay` (MAE, viés, correlação, precisão e
  revocação). Calibração e avaliação em meses separados; 2025 é recusado.

## Fuso de Palm Beach (12/12/2026)

- A quarentena real da silver (70.469 linhas, 0,86%) era quase toda um único aeroporto: PBI, que o `airportsdata` passou
  a listar com o código novo (DJT). `FUSOS_HISTORICOS` cobre o código antigo e as regras da silver vão para 0.1.1, então
  `daedalus silver bts` e `daedalus rotacoes bts` refazem os meses e recuperam essas etapas.

## Reconstrução de rotações (12/12/2026)

- `daedalus rotacoes bts`: liga etapas consecutivas da mesma matrícula em `rotation_edge`, com confiança, `available_at` e
  códigos de motivo. Pares incompatíveis (destino ≠ origem, sobreposição real, desvio, partida simultânea, solo acima de
  12 h) vão para a quarentena, nunca são ligados automaticamente. Processamento vetorizado e em blocos.

## v0.2 Data Engine concluída (12/12/2026)

- Primeira execução com dados reais: 14 meses do BTS (dez/2023 a jan/2025), 8.189.202 linhas no bronze, 8.118.733 etapas
  na silver e 70.469 (0,86%) em quarentena. Números por mês no ROADMAP. Manifestos e relatório de completude ainda não
  estão no repositório.

## Silver do BTS e relatório de completude (12/12/2026)

- `daedalus silver bts`: bronze → `flight_leg` em UTC, com fuso IANA por aeroporto, `2400`, virada de dia e horário de
  verão tratados; linhas suspeitas vão para a quarentena com motivo, nunca corrigidas em silêncio.
- Relatório de completude (`data/reports/bts/completude.md` + CSV) com cancelados, desviados, matrícula ausente e outras
  flags por mês, companhia e aeroporto.

## Ingestão do BTS (12/12/2026)

- `daedalus ingest bts`: baixa o ZIP mensal do BTS, grava o manifesto (URL, data, SHA-256, tamanho, licença) e uma cópia
  tipada em Parquet (`data/bronze/bts/parquet/ano=AAAA/mes=MM/`). Reexecução idempotente, escrita atômica, só HTTPS, e
  parada com aviso se o BTS republicar um mês com outro conteúdo. Testes com ZIP sintético, sem rede.

## Contratos de dados e catálogo de fontes (12/12/2026)

- Modelo canônico em JSON Schema (Draft 2020-12), um arquivo por tabela em `src/daedalus/domain/schemas/`, e
  `daedalus.domain.contratos.validar` para conferir registros: horários em UTC, cancelado sem chegada, quantis em ordem e
  `available_at` nunca antes do fato.
- Catálogo de fontes com papel, acesso e condições de uso (`docs/data_dictionary/catalogo-de-fontes.md`).

## Treino na GPU do Colab (12/12/2026)

- Notebook `notebooks/colab/treino_gnn.ipynb` com botão "Abrir no Colab": clona o repositório num commit exato, usa o
  PyTorch do Colab sem instalar nada e grava modelo, métricas e manifesto SHA-256 na sessão ou no Drive.
- Disparo pelo terminal com a CLI oficial do Colab (`ferramentas/colab/disparar_treino.py`): sobe uma T4, treina o commit
  atual, baixa e confere os artefatos e desliga a VM.
- Esqueleto do treino da v0.5 (`daedalus.machine_learning`): GraphSAGE em PyTorch puro com quantis P10/P50/P90, perda
  pinball, comparação com a mediana e carregador Parquet que recusa a partição de teste. Por enquanto só com dados sintéticos.
- ADR 0007: por que o CI não dispara o Colab e quais alternativas usar se um treino sem pessoa na frente for necessário.

## Página nova e segurança (12/12/2026)

- Página do projeto redesenhada (céu, avião, rastro e nuvens em SVG/CSS próprios) e publicada em **português, inglês e
  espanhol** (`/`, `/en/`, `/es/`), com seletor de idioma e `hreflang`. As três saem de `site/` por `ferramentas/gerar_site.py`.
- Segurança: CSP sem JavaScript em todas as páginas, fonte servida pelo próprio site, CI só leitura com actions fixadas por
  hash, Dependabot, CodeQL, ruleset da `main` versionado e `SECURITY.md` ampliado.

## Roadmap revisado (06/12/2026)

- Duração reduzida de 12 para 6 meses: **jan–jun 2027**. Marcos, sprints e página do projeto recalculados proporcionalmente; escopo e critérios de aceite inalterados.

## [0.0.1] · 2026-12-05

- Proposta técnica v0.1, estrutura do repositório, roadmap 2027, ADRs 0001–0006, modelos matemáticos, dicionário de dados e
  esqueleto do pacote `daedalus`. Nenhuma funcionalidade implementada.
