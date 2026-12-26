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
