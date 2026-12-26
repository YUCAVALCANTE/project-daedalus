# ADR 0012: Protocolo da transferência EUA–Brasil

- **Status:** aceita (v0.5.1, etapa 3)
- **Data:** 2026-12-26

## Contexto

A RQ08 pergunta se a arquitetura pode ser transferida dos EUA para o Brasil. São três perguntas diferentes: o modelo americano
funciona aqui sem ajuste? A mesma receita, treinada aqui, funciona? E o treino americano poupa dados brasileiros? O risco é
confundir a diferença entre os países com diferença de período, de cobertura ou de definição das colunas. Este ADR foi escrito
**antes** de qualquer previsão sobre voos brasileiros. O alvo, o corte, os horizontes, os voos avaliados e o bootstrap por
semanas continuam os do [ADR 0010](0010-divisao-temporal-e-corte.md); o grafo, os do [ADR 0011](0011-comparacao-gnn-baselines.md).

## Decisão

1. **Mesma janela nos dois países.** Treino de mai/2022 a dez/2023 e validação em 2024. Abr/2022 só alimenta o histórico das
   features, porque mar/2022 está fora do recorte do [ADR 0009](0009-cobertura-minima-anac.md). 2025 continua bloqueado.
2. **Mesma definição de voo.** O BTS só traz voos domésticos, então no Brasil as features, o grafo e a avaliação também só veem
   voos entre aeroportos brasileiros. Aeroportos são identificados pelo ICAO, porque nem todos têm código IATA. As companhias e
   origens com cobertura de matrícula abaixo de 90% em 2024 (lista do ADR 0009) contam como contexto, mas não entram como alvo.
3. **Companhia escondida.** Nenhuma companhia existe nos dois países, então os modelos comparados não recebem o código dela; as
   médias recentes da companhia continuam. Uma versão brasileira com o código mede quanto isso custa.
4. **Versões:**
   - **EUA:** treinada só nos EUA e aplicada no Brasil sem mudar nada, nem a escala das entradas.
   - **Ajustada:** parte do modelo americano e continua o treino com voos brasileiros. No XGBoost, árvores novas somam-se às
     americanas; na rede, os pesos americanos são o ponto de partida.
   - **Brasil:** a mesma receita treinada só com voos brasileiros.
5. **Modelos:** regressão (só EUA e Brasil) e XGBoost da v0.4, XGBoost com grafo e GAT, a rede representante da v0.5. A mediana
   histórica treinada no Brasil é o piso. A GAT usa três sementes a 60 minutos. Nos outros horizontes entram XGBoost, XGBoost com
   grafo e GAT, com uma semente. Os modelos americanos também são medidos nos EUA em 2024, como referência.
6. **Hiperparâmetros** são os da v0.5. Só são escolhidos de novo, no 2º semestre de 2023 e com treino brasileiro até junho, o
   número de épocas da GAT brasileira (há menos voos por época) e a taxa de aprendizado do ajuste. 2024 só mede.
7. **Quantos dados brasileiros são precisos:** o XGBoost com grafo a 60 minutos é treinado e ajustado com o último mês, os últimos
   3 e os últimos 6 meses de 2023, além do treino inteiro.
8. **Como a resposta é lida**, a 60 minutos, com intervalo de 95% da diferença pareada:
   - o modelo americano **transfere direto** se superar a mediana brasileira no MAE e na PR-AUC; a distância até a versão
     brasileira é publicada junto;
   - a **arquitetura transfere** se, treinada no Brasil, repetir a ordem da v0.5: o grafo ajuda o XGBoost;
   - o **treino americano ajuda** se a versão ajustada superar a versão brasileira.
9. **DPE:** `T_min` é calibrado de mai/2022 a dez/2023 e o atraso residual é comparado, em 2024, com o atraso de partida observado
   da etapa seguinte, nos dois países. No Brasil também se mede o `T_min` americano. O atraso observado inclui causas novas, então
   o DPE só pode explicar uma parte dele: a comparação é com supor que nada passa adiante e com supor que tudo passa.

## Consequências

A PR-AUC depende da parcela de voos atrasados, que muda entre países; para comparar países, publicam-se também a ROC-AUC e o
ganho sobre a mediana de cada um. O treino americano é menor que o da v0.5, então os números dos EUA aqui não substituem os de
lá. Voos desviados entram como realizados no Brasil e não nos EUA. O resultado vale para voos domésticos e para estes 32 meses.
