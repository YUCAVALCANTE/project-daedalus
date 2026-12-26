# benchmarks

Benchmarks de processamento, grafo, previsão e simulação, com ambiente registrado (E10).

## E01 e E02: atraso de partida (v0.4)

Resultado **observado** em 2024, com treino em 2019–2023 sem o período de mar/2020 a dez/2021. O teste final (2025) não foi lido.
MAE em minutos e PR-AUC do evento "atraso ≥ 15 min" (20,7% dos voos):

| Horizonte | Mediana histórica | Regressão linear | XGBoost |
|---|---|---|---|
| 30 min | 18,65 · 0,321 | 17,75 · 0,520 | **16,75 · 0,573** |
| 60 min | 18,65 · 0,321 | 17,85 · 0,501 | **17,06 · 0,545** |
| 120 min | 18,65 · 0,321 | 18,09 · 0,472 | **17,57 · 0,504** |
| 180 min | 18,65 · 0,321 | 18,24 · 0,445 | **17,90 · 0,466** |

- **E01:** a regressão supera a mediana em todos os horizontes. **E02:** o XGBoost supera a regressão em todos. Nenhum intervalo de
  95% da diferença inclui zero.
- O ganho em minutos é pequeno: em 60 minutos, o XGBoost baixa o MAE em 9% ante a mediana. A maioria dos voos sai perto do
  horário e o erro se concentra nos grandes atrasos, que os três modelos subestimam (viés de −9 a −14 min, esperado de quem prevê a
  mediana de uma distribuição com cauda longa). Separar voos que vão atrasar melhora bem mais do que acertar os minutos.
- Quanto mais cedo a previsão, menor a vantagem sobre a mediana.
- Treinar também com a pandemia muda o MAE em 0,05 min ou menos em todos os casos.

**Limites.** O treino é uma amostra determinística de 20% dos voos. Nos horizontes de 30 e 60 minutos o XGBoost parou perto do
teto de 300 rodadas, então ainda há uma pequena margem de melhora. O horário em que cada dado ficou disponível é suposto (evento
mais 5 minutos). Os intervalos cobrem a variação entre semanas de 2024, não entre anos. O modelo não sabe qual aeronave fará o
voo; o ganho da rotação será medido no E08.

Arquivos em [`resultados/e01-e02/`](resultados/e01-e02/): relatório completo com intervalos, métricas, resultados por companhia
e mês e a proveniência da execução. Para refazer, com os dados de [`data/README.md`](../data/README.md):

```bash
pip install -e ".[ml]"
daedalus experimento e01-e02
```

## E03, E04, E05 e E08: redes em grafo, tempo e rotação (v0.5)

Resultado **observado** em 2024, nos mesmos voos de E01 e E02. Protocolo escrito antes no
[ADR 0011](../docs/adr/0011-comparacao-gnn-baselines.md); o teste final (2025) não foi lido. MAE em minutos e PR-AUC do evento
"atraso ≥ 15 min":

| Horizonte | XGBoost (v0.4) | XGBoost com grafo | GAT |
|---|---|---|---|
| 30 min | 16,73 · 0,576 | 15,03 · 0,676 | **14,84 · 0,680** |
| 60 min | 17,04 · 0,548 | 15,56 · 0,641 | **15,36 · 0,645** |
| 120 min | 17,54 · 0,505 | 16,37 · 0,598 | **16,11 · 0,605** |
| 180 min | 17,92 · 0,470 | 17,19 · 0,537 | **16,92 · 0,544** |

- **E04, grafo:** com a mesma informação, a rede com atenção (GAT) erra menos que o XGBoost nos quatro horizontes, por 0,19 a
  0,27 min, e nenhum intervalo de 95% inclui zero. É uma vantagem pequena: a 60 minutos, quase 90% do ganho sobre a v0.4 aparece
  também no XGBoost quando ele recebe os vizinhos em colunas. A 60 minutos, a GAT empata ou
  ganha em todas as 15 companhias e nos 12 meses. GCN e GraphSAGE ganham no MAE por 0,05 e 0,10 min e perdem na PR-AUC.
- **E08, rotação:** saber qual voo a aeronave fez antes é o que mais ajuda. A 60 minutos, a rotação inferida baixa o MAE do
  XGBoost em 1,13 min e o da GAT em 0,50. É evidência a favor da hipótese H1.
- **Teto da rotação:** com a ligação real, que só se confirma na partida, o MAE cairia para cerca de 13 min e a PR-AUC subiria
  para 0,75. A rotação inferida acerta 56,9% dos voos em 2024; quem conhecer a escala de aeronaves tem até 2,4 min a ganhar.
- **E05, tempo:** informar à rede quando cada evento ocorreu não ajudou (MAE 0,02 min pior, com mais 7% de memória).
- **E03, sequência:** a LSTM supera o XGBoost da v0.4 em 0,17 a 0,25 min de MAE, sem ganho relevante na PR-AUC. A rede sem
  vizinhos (MLP) chega quase ao mesmo resultado, então a vantagem vem da rede, não da sequência de partidas.
- **Quantis:** o intervalo P10–P90, nominal de 80%, cobre de 76,8% a 77,8% dos voos. Todos os modelos são um pouco
  confiantes demais e precisariam de recalibração antes de qualquer uso.

**Limites.** As redes são pequenas (64 unidades, 4 épocas) e o ajuste testou poucas combinações; o resultado não diz o que redes
maiores fariam. Só o horizonte de 60 minutos tem três sementes. A rotação observada pode embutir trocas de aeronave feitas por
causa do próprio atraso, por isso é teto e não desempenho. Continuam valendo os limites de E01 e E02: amostra de 20% no treino,
latência suposta de 5 minutos e intervalos que cobrem a variação entre semanas de 2024, não entre anos. São voos domésticos dos EUA.

Arquivos em [`resultados/e03-e08/`](resultados/e03-e08/). Para refazer, com os dados de [`data/README.md`](../data/README.md)
(cerca de 11 horas em 4 núcleos, sem GPU):

```bash
pip install -e ".[ml,gnn]"
daedalus malha bts
daedalus experimento e03-e08
```
