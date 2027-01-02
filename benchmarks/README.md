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

## E11: transferência EUA–Brasil (v0.5.1)

Resultado **observado** nos 776.399 voos domésticos brasileiros de 2024, com a mesma janela de treino nos dois países (mai/2022 a
dez/2023). Protocolo escrito antes no [ADR 0012](../docs/adr/0012-transferencia-eua-brasil.md); o teste final (2025) não foi lido.
60 minutos antes da partida, MAE em minutos e PR-AUC do evento "atraso ≥ 15 min" (17,0% dos voos):

| Modelo | Treino nos EUA | EUA + ajuste no Brasil | Treino no Brasil |
|---|---|---|---|
| Mediana histórica | — | — | 12,74 · 0,237 |
| Regressão linear | 12,17 · 0,426 | — | 11,78 · 0,445 |
| XGBoost (v0.4) | 11,63 · 0,466 | 11,24 · 0,498 | 11,24 · 0,499 |
| XGBoost com grafo | 10,68 · 0,561 | 10,26 · 0,594 | 10,23 · 0,596 |
| GAT | 10,77 · 0,564 | 10,13 · 0,603 | **10,12 · 0,603** |

**Resposta à RQ08, pelos critérios do ADR 0012:**

- **O modelo americano transfere direto: sim, com perda.** Sem ver nenhum voo brasileiro, os quatro modelos superam a mediana
  brasileira no MAE e na PR-AUC. Treinar aqui ainda baixa o MAE em 0,39 a 0,65 min.
- **A arquitetura transfere: sim.** Treinada no Brasil, repete a ordem da v0.5 nos quatro horizontes: o grafo baixa o MAE do XGBoost
  em 1,00 min a 60 minutos, e a GAT, em mais 0,11. Nenhum desses intervalos de 95% inclui zero.
- **O treino americano ajuda: não, com os 20 meses brasileiros.** A 60 minutos, a versão ajustada empata com a brasileira no
  XGBoost e na GAT e fica 0,02 min pior no XGBoost com grafo. Nos outros horizontes as diferenças também não passam de 0,02 min.
- **Bastam poucos dados daqui.** Treinado só com dez/2023, o XGBoost com grafo brasileiro já supera o americano (0,05 min de MAE e
  0,010 de PR-AUC). O ajuste só teve ganho relevante nesse caso de um mês (0,10 min); com três ou seis meses, treinar do zero foi melhor.

**Outros achados:**

- A GAT perde mais na mudança de país: nos EUA ela erra menos que o XGBoost com grafo, e no Brasil a versão americana erra mais que
  ele, em minutos, nos quatro horizontes.
- O código da companhia, escondido para permitir a transferência, não faz falta: devolvê-lo muda o MAE em 0,01 min ou menos.
- O erro menor no Brasil não significa modelo melhor: os atrasos daqui são menores (média de 5,6 min, contra 12,7). Sobre a mediana
  de cada país, a GAT treinada em casa baixa o MAE em 21% no Brasil e 18% nos EUA. A ROC-AUC é 0,831 e 0,819.
- **DPE:** com `T_min` brasileiro, o erro contra o atraso observado na etapa seguinte é de 5,30 min, contra 8,56 supondo que nada
  passa adiante (nos EUA, 7,89 e 14,30). Com o `T_min` americano, 5,45. Quando o DPE prevê atraso residual, 63,0% das etapas seguintes
  saem com 15 min ou mais de atraso; quando não prevê, 7,5%.

**Limites.** O treino americano é uma amostra de 20% dos voos (2,25 milhões) e o brasileiro usa todos (1,28 milhão). As épocas da
GAT brasileira (16) e a taxa do ajuste (0,01) saíram no maior valor testado, então ainda pode haver margem. A GAT só tem três
sementes a 60 minutos. O efeito do número de meses foi medido uma vez, com os meses finais de 2023, e só no XGBoost com grafo. Voos
desviados contam como realizados no Brasil e não nos EUA. Os intervalos cobrem a variação entre semanas de 2024, não entre anos.

Arquivos em [`resultados/e11/`](resultados/e11/). Para refazer (cerca de 5 horas em 4 núcleos, sem GPU), com os dados de
[`data/README.md`](../data/README.md):

```bash
pip install -e ".[ml,gnn]"
daedalus experimento e11
```
