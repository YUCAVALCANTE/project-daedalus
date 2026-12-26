# E03, E04, E05 e E08: redes em grafo e XGBoost

Resultado observado na validação (2024). Protocolo nos ADR 0010 e 0011; o teste final (2025) não foi lido.
Execução `e03-e08-20261226T021604Z` · código `bb48b4f41d7a` · dados `d5c2742b3846`.

Rede representante, escolhida no fim do treino: **GAT** (GCN 14,321, GraphSAGE 14,282, GAT 14,198 min de MAE).

## 60 minutos antes da partida

| Modelo | MAE (min) | IC 95% | Entre sementes | PR-AUC ≥ 15 min | IC 95% | Pinball | Cobertura P10–P90 | Largura |
|---|---:|---|---|---:|---|---:|---:|---:|
| XGBoost (v0.4) | 17,04 | [15,78; 18,34] | uma só | 0,548 | [0,517; 0,574] | 6,45 | 76,8% | 40,6 |
| LSTM | 16,87 | [15,62; 18,16] | 16,867 a 16,869 | 0,547 | [0,517; 0,574] | 6,42 | 77,4% | 40,9 |
| XGBoost + vizinhos + rotação inferida | 15,56 | [14,43; 16,75] | uma só | 0,641 | [0,616; 0,663] | 5,89 | 76,9% | 36,5 |
| GCN | 15,51 | [14,38; 16,70] | 15,501 a 15,510 | 0,636 | [0,611; 0,658] | 5,88 | 77,2% | 36,8 |
| GraphSAGE | 15,46 | [14,34; 16,64] | 15,447 a 15,469 | 0,638 | [0,613; 0,660] | 5,86 | 77,1% | 36,8 |
| GAT | 15,36 | [14,25; 16,52] | 15,353 a 15,361 | 0,645 | [0,620; 0,666] | 5,82 | 77,4% | 36,7 |
| GAT temporal | 15,38 | [14,26; 16,55] | 15,358 a 15,394 | 0,644 | [0,619; 0,666] | 5,83 | 77,2% | 36,6 |
| XGBoost + vizinhos | 16,69 | [15,46; 17,96] | uma só | 0,581 | [0,553; 0,606] | — | — | — |
| XGBoost + vizinhos + rotação observada (teto) | 13,06 | [12,15; 14,04] | uma só | 0,751 | [0,733; 0,767] | — | — | — |
| GAT sem rotação | 15,85 | [14,69; 17,06] | 15,848 a 15,854 | 0,616 | [0,589; 0,639] | 5,98 | 77,5% | 38,4 |
| GAT com rotação observada (teto) | 13,01 | [12,11; 13,99] | 12,971 a 13,043 | 0,753 | [0,734; 0,768] | 4,90 | 77,8% | 31,3 |
| MLP (sem vizinhos) | 16,89 | [15,64; 18,18] | 16,889 a 16,893 | 0,547 | [0,516; 0,573] | 6,42 | 77,2% | 41,1 |

Diferença pareada nas mesmas semanas (MAE negativo e PR-AUC positiva favorecem o segundo modelo):

| Benchmark | Diferença de MAE | IC 95% | Diferença de PR-AUC | IC 95% |
|---|---:|---|---:|---|
| E03: XGBoost (v0.4) → LSTM | −0,17 | [−0,18; −0,15] | −0,000 | [−0,001; 0,000] |
| E04: XGBoost + vizinhos + rotação inferida → GCN | −0,05 | [−0,07; −0,04] | −0,005 | [−0,006; −0,005] |
| E04: XGBoost + vizinhos + rotação inferida → GraphSAGE | −0,10 | [−0,11; −0,08] | −0,003 | [−0,003; −0,003] |
| E04: XGBoost + vizinhos + rotação inferida → GAT | −0,20 | [−0,22; −0,18] | 0,004 | [0,003; 0,004] |
| E05: GAT → GAT temporal | 0,02 | [0,02; 0,02] | −0,000 | [−0,001; −0,000] |
| E08: XGBoost + vizinhos → XGBoost + vizinhos + rotação inferida | −1,13 | [−1,24; −1,03] | 0,060 | [0,057; 0,064] |
| E08: XGBoost + vizinhos + rotação inferida → XGBoost + vizinhos + rotação observada (teto) | −2,50 | [−2,73; −2,27] | 0,110 | [0,104; 0,117] |
| E08: GAT sem rotação → GAT | −0,50 | [−0,55; −0,45] | 0,029 | [0,027; 0,032] |
| E08: GAT → GAT com rotação observada (teto) | −2,35 | [−2,56; −2,13] | 0,108 | [0,102; 0,115] |
| Grafo no XGBoost: XGBoost (v0.4) → XGBoost + vizinhos + rotação inferida | −1,48 | [−1,62; −1,35] | 0,093 | [0,088; 0,099] |
| Grafo na rede: MLP (sem vizinhos) → GAT | −1,53 | [−1,68; −1,40] | 0,098 | [0,093; 0,104] |
| Rede × árvores, sem grafo: XGBoost (v0.4) → MLP (sem vizinhos) | −0,15 | [−0,16; −0,13] | −0,001 | [−0,001; −0,001] |
| Extra: XGBoost + vizinhos + rotação inferida → GAT temporal | −0,18 | [−0,20; −0,16] | 0,003 | [0,003; 0,004] |

| Rede | Parâmetros | Memória por voo no treino | Tempo de treino |
|---|---:|---:|---:|
| LSTM | 50.352 | 105,4 KiB | 7,3 min |
| GCN | 40.048 | 21,8 KiB | 9,0 min |
| GraphSAGE | 48.240 | 25,1 KiB | 8,8 min |
| GAT | 56.688 | 104,0 KiB | 14,0 min |
| GAT temporal | 58.272 | 111,6 KiB | 16,5 min |
| GAT sem rotação | 56.688 | 104,0 KiB | 17,0 min |
| GAT com rotação observada (teto) | 56.688 | 104,0 KiB | 14,7 min |
| MLP (sem vizinhos) | 26.800 | 3,0 KiB | 0,9 min |

Rotação inferida: acerta 56,9% dos 6.436.272 voos com rotação observada (58,7% quando há ligação repetida, que cobre 92,6% deles).

## 30 minutos antes da partida

| Modelo | MAE (min) | IC 95% | Entre sementes | PR-AUC ≥ 15 min | IC 95% | Pinball | Cobertura P10–P90 | Largura |
|---|---:|---|---|---:|---|---:|---:|---:|
| XGBoost (v0.4) | 16,73 | [15,51; 18,01] | uma só | 0,576 | [0,546; 0,602] | — | — | — |
| LSTM | 16,54 | [15,33; 17,80] | uma só | 0,575 | [0,545; 0,601] | 6,28 | 77,6% | 40,0 |
| XGBoost + vizinhos + rotação inferida | 15,03 | [13,94; 16,18] | uma só | 0,676 | [0,653; 0,697] | — | — | — |
| GAT | 14,84 | [13,77; 15,97] | uma só | 0,680 | [0,657; 0,700] | 5,64 | 77,6% | 35,3 |

Diferença pareada nas mesmas semanas (MAE negativo e PR-AUC positiva favorecem o segundo modelo):

| Benchmark | Diferença de MAE | IC 95% | Diferença de PR-AUC | IC 95% |
|---|---:|---|---:|---|
| E03: XGBoost (v0.4) → LSTM | −0,19 | [−0,21; −0,17] | −0,001 | [−0,001; −0,001] |
| E04: XGBoost + vizinhos + rotação inferida → GAT | −0,19 | [−0,21; −0,17] | 0,004 | [0,004; 0,005] |
| Grafo no XGBoost: XGBoost (v0.4) → XGBoost + vizinhos + rotação inferida | −1,70 | [−1,85; −1,57] | 0,100 | [0,094; 0,107] |

| Rede | Parâmetros | Memória por voo no treino | Tempo de treino |
|---|---:|---:|---:|
| LSTM | 50.352 | 105,4 KiB | 8,9 min |
| GAT | 56.688 | 104,0 KiB | 21,8 min |

Rotação inferida: acerta 56,9% dos 6.435.854 voos com rotação observada (58,7% quando há ligação repetida, que cobre 92,6% deles).

## 120 minutos antes da partida

| Modelo | MAE (min) | IC 95% | Entre sementes | PR-AUC ≥ 15 min | IC 95% | Pinball | Cobertura P10–P90 | Largura |
|---|---:|---|---|---:|---|---:|---:|---:|
| XGBoost (v0.4) | 17,54 | [16,23; 18,90] | uma só | 0,505 | [0,473; 0,533] | — | — | — |
| LSTM | 17,32 | [16,02; 18,67] | uma só | 0,508 | [0,476; 0,536] | 6,61 | 77,3% | 42,3 |
| XGBoost + vizinhos + rotação inferida | 16,37 | [15,17; 17,64] | uma só | 0,598 | [0,571; 0,622] | — | — | — |
| GAT | 16,11 | [14,92; 17,36] | uma só | 0,605 | [0,578; 0,628] | 6,11 | 77,2% | 38,8 |

Diferença pareada nas mesmas semanas (MAE negativo e PR-AUC positiva favorecem o segundo modelo):

| Benchmark | Diferença de MAE | IC 95% | Diferença de PR-AUC | IC 95% |
|---|---:|---|---:|---|
| E03: XGBoost (v0.4) → LSTM | −0,22 | [−0,24; −0,20] | 0,003 | [0,002; 0,003] |
| E04: XGBoost + vizinhos + rotação inferida → GAT | −0,26 | [−0,29; −0,24] | 0,007 | [0,006; 0,007] |
| Grafo no XGBoost: XGBoost (v0.4) → XGBoost + vizinhos + rotação inferida | −1,17 | [−1,28; −1,07] | 0,093 | [0,088; 0,099] |

| Rede | Parâmetros | Memória por voo no treino | Tempo de treino |
|---|---:|---:|---:|
| LSTM | 50.352 | 105,4 KiB | 10,3 min |
| GAT | 56.688 | 104,0 KiB | 17,7 min |

Rotação inferida: acerta 56,9% dos 6.436.277 voos com rotação observada (58,7% quando há ligação repetida, que cobre 92,6% deles).

## 180 minutos antes da partida

| Modelo | MAE (min) | IC 95% | Entre sementes | PR-AUC ≥ 15 min | IC 95% | Pinball | Cobertura P10–P90 | Largura |
|---|---:|---|---|---:|---|---:|---:|---:|
| XGBoost (v0.4) | 17,92 | [16,57; 19,33] | uma só | 0,470 | [0,438; 0,499] | — | — | — |
| LSTM | 17,67 | [16,33; 19,07] | uma só | 0,473 | [0,440; 0,502] | 6,77 | 77,2% | 43,5 |
| XGBoost + vizinhos + rotação inferida | 17,19 | [15,91; 18,54] | uma só | 0,537 | [0,508; 0,563] | — | — | — |
| GAT | 16,92 | [15,65; 18,25] | uma só | 0,544 | [0,515; 0,570] | 6,44 | 77,0% | 41,0 |

Diferença pareada nas mesmas semanas (MAE negativo e PR-AUC positiva favorecem o segundo modelo):

| Benchmark | Diferença de MAE | IC 95% | Diferença de PR-AUC | IC 95% |
|---|---:|---|---:|---|
| E03: XGBoost (v0.4) → LSTM | −0,25 | [−0,28; −0,23] | 0,003 | [0,002; 0,003] |
| E04: XGBoost + vizinhos + rotação inferida → GAT | −0,27 | [−0,30; −0,25] | 0,007 | [0,006; 0,007] |
| Grafo no XGBoost: XGBoost (v0.4) → XGBoost + vizinhos + rotação inferida | −0,72 | [−0,80; −0,65] | 0,067 | [0,064; 0,071] |

| Rede | Parâmetros | Memória por voo no treino | Tempo de treino |
|---|---:|---:|---:|
| LSTM | 50.352 | 105,4 KiB | 8,9 min |
| GAT | 56.688 | 104,0 KiB | 18,5 min |

Rotação inferida: acerta 56,9% dos 6.436.277 voos com rotação observada (58,7% quando há ligação repetida, que cobre 92,6% deles).

