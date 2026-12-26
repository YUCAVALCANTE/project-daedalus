# E01 e E02: atraso de partida

Resultado observado na validação (2024). Protocolo no ADR 0010; o teste final (2025) não foi lido.
Execução `e01-e02-20261225T212258Z` · código `9bce364e8924` · dados `61b8470de6a6`.

## Treino principal (sem mar/2020 a dez/2021)

| Horizonte | Modelo | MAE (min) | IC 95% | RMSE | Viés | PR-AUC ≥ 15 min | IC 95% |
|---|---|---:|---|---:|---:|---:|---|
| 30 min | Mediana histórica | 18,65 | [17,16; 20,27] | 57,51 | −13,70 | 0,321 | [0,296; 0,348] |
| 30 min | Regressão linear | 17,75 | [16,40; 19,18] | 55,50 | −11,55 | 0,520 | [0,490; 0,548] |
| 30 min | XGBoost | 16,75 | [15,52; 18,03] | 53,64 | −9,41 | 0,573 | [0,543; 0,599] |
| 60 min | Mediana histórica | 18,65 | [17,16; 20,27] | 57,51 | −13,70 | 0,321 | [0,296; 0,348] |
| 60 min | Regressão linear | 17,85 | [16,48; 19,30] | 55,76 | −11,80 | 0,501 | [0,471; 0,529] |
| 60 min | XGBoost | 17,06 | [15,80; 18,37] | 54,06 | −9,63 | 0,545 | [0,514; 0,571] |
| 120 min | Mediana histórica | 18,65 | [17,16; 20,27] | 57,51 | −13,70 | 0,321 | [0,296; 0,348] |
| 120 min | Regressão linear | 18,09 | [16,70; 19,59] | 56,33 | −12,52 | 0,472 | [0,440; 0,501] |
| 120 min | XGBoost | 17,57 | [16,26; 18,94] | 54,86 | −10,24 | 0,504 | [0,473; 0,532] |
| 180 min | Mediana histórica | 18,65 | [17,16; 20,27] | 57,51 | −13,70 | 0,321 | [0,296; 0,348] |
| 180 min | Regressão linear | 18,24 | [16,83; 19,77] | 56,67 | −12,97 | 0,445 | [0,412; 0,474] |
| 180 min | XGBoost | 17,90 | [16,55; 19,31] | 55,37 | −10,58 | 0,466 | [0,434; 0,495] |

Diferença pareada nas mesmas semanas (MAE negativo e PR-AUC positiva favorecem o segundo modelo):

| Benchmark | Horizonte | Diferença de MAE | IC 95% | Diferença de PR-AUC | IC 95% |
|---|---|---:|---|---:|---|
| E01 Mediana histórica → Regressão linear | 30 min | −0,90 | [−1,10; −0,74] | 0,199 | [0,187; 0,210] |
| E01 Mediana histórica → Regressão linear | 60 min | −0,81 | [−0,98; −0,66] | 0,180 | [0,168; 0,191] |
| E01 Mediana histórica → Regressão linear | 120 min | −0,56 | [−0,69; −0,45] | 0,151 | [0,138; 0,162] |
| E01 Mediana histórica → Regressão linear | 180 min | −0,41 | [−0,52; −0,32] | 0,124 | [0,111; 0,136] |
| E02 Regressão linear → XGBoost | 30 min | −1,00 | [−1,14; −0,87] | 0,052 | [0,050; 0,054] |
| E02 Regressão linear → XGBoost | 60 min | −0,78 | [−0,91; −0,67] | 0,043 | [0,042; 0,045] |
| E02 Regressão linear → XGBoost | 120 min | −0,52 | [−0,64; −0,42] | 0,032 | [0,031; 0,034] |
| E02 Regressão linear → XGBoost | 180 min | −0,35 | [−0,45; −0,26] | 0,021 | [0,020; 0,023] |

## Sensibilidade: treino com todos os meses

| Horizonte | Modelo | MAE (min) | IC 95% | RMSE | Viés | PR-AUC ≥ 15 min | IC 95% |
|---|---|---:|---|---:|---:|---:|---|
| 30 min | Mediana histórica | 18,66 | [17,14; 20,30] | 57,69 | −14,31 | 0,320 | [0,295; 0,347] |
| 30 min | Regressão linear | 17,78 | [16,42; 19,23] | 55,64 | −11,72 | 0,519 | [0,488; 0,546] |
| 30 min | XGBoost | 16,78 | [15,54; 18,06] | 53,77 | −9,60 | 0,573 | [0,544; 0,600] |
| 60 min | Mediana histórica | 18,66 | [17,14; 20,30] | 57,69 | −14,31 | 0,320 | [0,295; 0,347] |
| 60 min | Regressão linear | 17,88 | [16,50; 19,34] | 55,88 | −11,95 | 0,500 | [0,469; 0,528] |
| 60 min | XGBoost | 17,04 | [15,78; 18,35] | 54,10 | −9,77 | 0,545 | [0,515; 0,572] |
| 120 min | Mediana histórica | 18,66 | [17,14; 20,30] | 57,69 | −14,31 | 0,320 | [0,295; 0,347] |
| 120 min | Regressão linear | 18,14 | [16,72; 19,65] | 56,44 | −12,63 | 0,470 | [0,438; 0,499] |
| 120 min | XGBoost | 17,52 | [16,21; 18,88] | 54,85 | −10,35 | 0,505 | [0,473; 0,533] |
| 180 min | Mediana histórica | 18,66 | [17,14; 20,30] | 57,69 | −14,31 | 0,320 | [0,295; 0,347] |
| 180 min | Regressão linear | 18,29 | [16,86; 19,83] | 56,79 | −13,10 | 0,443 | [0,410; 0,472] |
| 180 min | XGBoost | 17,86 | [16,51; 19,27] | 55,40 | −10,73 | 0,469 | [0,436; 0,497] |

Diferença pareada nas mesmas semanas (MAE negativo e PR-AUC positiva favorecem o segundo modelo):

| Benchmark | Horizonte | Diferença de MAE | IC 95% | Diferença de PR-AUC | IC 95% |
|---|---|---:|---|---:|---|
| E01 Mediana histórica → Regressão linear | 30 min | −0,87 | [−1,08; −0,71] | 0,198 | [0,187; 0,209] |
| E01 Mediana histórica → Regressão linear | 60 min | −0,78 | [−0,97; −0,62] | 0,179 | [0,167; 0,191] |
| E01 Mediana histórica → Regressão linear | 120 min | −0,52 | [−0,66; −0,41] | 0,150 | [0,137; 0,162] |
| E01 Mediana histórica → Regressão linear | 180 min | −0,37 | [−0,48; −0,28] | 0,122 | [0,110; 0,135] |
| E02 Regressão linear → XGBoost | 30 min | −1,00 | [−1,15; −0,87] | 0,055 | [0,053; 0,057] |
| E02 Regressão linear → XGBoost | 60 min | −0,84 | [−0,98; −0,72] | 0,046 | [0,044; 0,048] |
| E02 Regressão linear → XGBoost | 120 min | −0,62 | [−0,76; −0,51] | 0,035 | [0,033; 0,036] |
| E02 Regressão linear → XGBoost | 180 min | −0,43 | [−0,56; −0,33] | 0,026 | [0,024; 0,028] |

## Voos avaliados

| Horizonte | Voos em 2024 | Com atraso ≥ 15 min |
|---|---:|---:|
| 30 min | 6.985.652 | 20,7% |
| 60 min | 6.986.082 | 20,7% |
| 120 min | 6.986.087 | 20,7% |
| 180 min | 6.986.087 | 20,7% |
