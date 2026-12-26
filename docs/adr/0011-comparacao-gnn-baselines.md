# ADR 0011: Protocolo da comparação entre redes em grafo e XGBoost

- **Status:** aceita (v0.5)
- **Data:** 2026-12-26

## Contexto

A v0.5 responde à RQ03 (grafos melhoram a previsão ante modelos tabulares fortes?) e à H1 (o que a rotação acrescenta?). O
risco é comparar mal: dar à rede uma informação que o XGBoost não teve, usar uma ligação que só se conhece depois da partida, ou
escolher a melhor rede olhando 2024. Este ADR foi escrito **antes** de qualquer resultado de 2024 das redes. A divisão temporal, o
alvo, o corte, os voos avaliados e o bootstrap por semanas continuam os do [ADR 0010](0010-divisao-temporal-e-corte.md).

## Decisão

1. **Mesmos voos e mesma informação.** Todos os modelos usam as linhas da v0.4 (amostra de 20% no treino sem pandemia, 2024
   completo). No E04, o XGBoost recebe em resumos os mesmos vizinhos que a rede recebe um a um.
2. **Grafo por voo, no corte.** Os vizinhos do voo previsto são: as últimas partidas noticiadas na origem, as chegadas à origem e
   as partidas da origem programadas pela mesma companhia, e o voo anterior da aeronave, cada um com o seu próprio voo anterior.
   O estado de cada vizinho (partiu, chegou, atraso, tempo vencido) é o que se sabia no corte do voo previsto. Cancelamento nunca
   é informado: o voo aparece como "não partiu".
3. **Rotação sem matrícula futura.** O voo anterior é **inferido**: repete-se a ligação observada nas últimas quatro semanas para
   o mesmo número de voo, conhecida pelo menos 24 horas antes da partida programada; sem histórico, usa-se a última chegada
   programada da companhia que caiba no solo mínimo. A taxa de acerto da inferência é publicada.
4. **Rotação observada é teto, não resultado.** Usar a ligação real (só confirmada na partida) mede quanto valeria conhecer a escala
   de aeronaves. Ela pode embutir trocas feitas por causa do próprio atraso, e nunca entra como desempenho do modelo.
5. **Benchmarks:**
   - **E03:** XGBoost da v0.4 × LSTM sobre a sequência das últimas partidas da origem.
   - **E04:** XGBoost com features de grafo × GCN, GraphSAGE e GAT. A representante das redes é escolhida no 2º semestre de 2023;
     as três são publicadas.
   - **E05:** GAT × a mesma atenção com codificação do tempo de cada evento (temporal), com MAE e memória.
   - **E08:** sem rotação, com rotação inferida e com rotação observada, no XGBoost e na rede representante.
   - Uma rede densa sem vizinhos (MLP) serve de controle: separa o efeito do grafo do efeito de trocar árvores por rede.
6. **Hiperparâmetros** saem do 2º semestre de 2023, com treino até junho. 2024 só mede. As redes têm número fixo de épocas; o
   XGBoost mantém a parada antecipada da v0.4, com teto de rodadas maior, porque na v0.4 ele parava perto do teto.
7. **Sementes.** Cada rede é treinada com três sementes no horizonte principal, de 60 minutos. O erro de cada voo é a média dos
   erros das sementes (desempenho esperado de um treino, não de um conjunto de modelos).
8. **Quantis.** As redes, e no horizonte principal também o XGBoost com e sem grafo, preveem P10, P50 e P90 com perda
   pinball. Publicam-se a perda, a cobertura e a largura do intervalo de 80%, medidas em 2024 sem recalibrar.

## Consequências

Uma vitória do XGBoost é um resultado válido e será publicada como tal. O resultado vale para esta forma de grafo e estes tamanhos
de rede; não prova que nenhuma rede possa vencer. A rotação inferida erra parte das ligações, então o E08 mede o ganho possível com
dados públicos, e a diferença até a rotação observada mostra o espaço que resta.
