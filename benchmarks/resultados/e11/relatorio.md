# E11: transferência EUA–Brasil

Resultado observado na validação (2024), em voos domésticos. Protocolo no ADR 0012; o teste final (2025) não foi lido.
Execução `e11-20270102T050543Z` · código `07b648b282f6` · dados `b6c8c176f3d8`.

Escolhido no 2º semestre de 2023: 16 épocas na GAT brasileira, taxa 0.01 no ajuste.

## Os dois países

Voos previstos 60 minutos antes da partida.

| | EUA | Brasil |
|---|---:|---:|
| Voos de treino (mai/2022 a dez/2023) | 2.249.969 | 1.281.102 |
| Voos avaliados (2024) | 6.986.082 | 776.399 |
| Atraso de 15 min ou mais | 20,7% | 17,0% |
| Saíram antes do horário | 58,4% | 55,0% |
| Saíram no minuto exato | 4,3% | 6,3% |
| Atraso médio | 12,7 min | 5,6 min |
| P10 / P50 / P90 / P99 | −9 / −2 / 44 / 216 | −11 / −2 / 26 / 121 |
| Com voo anterior da aeronave identificado | 92,1% | 94,1% |
| Acerto da rotação inferida | 56,9% | 52,5% |

## 60 minutos antes da partida

### No Brasil

| Modelo | MAE (min) | IC 95% | Viés | PR-AUC ≥ 15 min | IC 95% | ROC-AUC | Cobertura P10–P90 |
|---|---:|---|---:|---:|---|---:|---:|
| Mediana histórica · treino no Brasil | 12,74 | [12,08; 13,40] | −6,62 | 0,237 | [0,214; 0,261] | 0,614 | — |
| Regressão linear · treino nos EUA | 12,17 | [11,63; 12,72] | −7,22 | 0,426 | [0,388; 0,458] | 0,747 | — |
| Regressão linear · treino no Brasil | 11,78 | [11,23; 12,33] | −5,45 | 0,445 | [0,406; 0,476] | 0,764 | — |
| XGBoost (v0.4) · treino nos EUA | 11,63 | [11,10; 12,15] | −5,90 | 0,466 | [0,430; 0,496] | 0,769 | — |
| XGBoost (v0.4) · EUA + ajuste no Brasil | 11,24 | [10,75; 11,74] | −4,23 | 0,498 | [0,462; 0,526] | 0,788 | — |
| XGBoost (v0.4) · treino no Brasil | 11,24 | [10,74; 11,73] | −4,37 | 0,499 | [0,464; 0,527] | 0,789 | — |
| XGBoost (v0.4) · treino no Brasil, com o código da companhia | 11,24 | [10,73; 11,73] | −4,44 | 0,500 | [0,464; 0,528] | 0,789 | — |
| XGBoost com grafo · treino nos EUA | 10,68 | [10,23; 11,12] | −4,73 | 0,561 | [0,529; 0,588] | 0,806 | — |
| XGBoost com grafo · EUA + ajuste no Brasil | 10,26 | [9,83; 10,68] | −3,56 | 0,594 | [0,563; 0,620] | 0,826 | — |
| XGBoost com grafo · treino no Brasil | 10,23 | [9,81; 10,65] | −3,61 | 0,596 | [0,565; 0,622] | 0,827 | — |
| XGBoost com grafo · treino no Brasil, com o código da companhia | 10,24 | [9,81; 10,66] | −3,61 | 0,597 | [0,566; 0,622] | 0,827 | — |
| GAT · treino nos EUA | 10,77 | [10,33; 11,21] | −5,29 | 0,564 | [0,532; 0,590] | 0,809 | 80,4% |
| GAT · EUA + ajuste no Brasil | 10,13 | [9,71; 10,54] | −4,21 | 0,603 | [0,573; 0,629] | 0,831 | 77,6% |
| GAT · treino no Brasil | 10,12 | [9,70; 10,54] | −4,20 | 0,603 | [0,573; 0,628] | 0,831 | 77,0% |
| GAT · treino no Brasil, com o código da companhia | 10,12 | [9,71; 10,54] | −4,18 | 0,603 | [0,572; 0,628] | 0,831 | 77,1% |
| XGBoost com grafo · EUA + ajuste no Brasil, só o último mês | 10,53 | [10,09; 10,97] | −4,10 | 0,573 | [0,540; 0,601] | 0,815 | — |
| XGBoost com grafo · treino no Brasil, só o último mês | 10,63 | [10,20; 11,06] | −3,65 | 0,571 | [0,539; 0,597] | 0,814 | — |
| XGBoost com grafo · EUA + ajuste no Brasil, só os últimos 3 meses | 10,53 | [10,12; 10,94] | −2,73 | 0,585 | [0,552; 0,611] | 0,819 | — |
| XGBoost com grafo · treino no Brasil, só os últimos 3 meses | 10,50 | [10,08; 10,91] | −3,07 | 0,585 | [0,553; 0,612] | 0,819 | — |
| XGBoost com grafo · EUA + ajuste no Brasil, só os últimos 6 meses | 10,40 | [9,99; 10,82] | −3,02 | 0,588 | [0,557; 0,614] | 0,822 | — |
| XGBoost com grafo · treino no Brasil, só os últimos 6 meses | 10,36 | [9,94; 10,78] | −3,23 | 0,590 | [0,559; 0,616] | 0,823 | — |

Diferença pareada nas mesmas semanas (MAE negativo e PR-AUC positiva favorecem o segundo modelo):

| Pergunta | De → para | Diferença de MAE | IC 95% | Diferença de PR-AUC | IC 95% |
|---|---|---:|---|---:|---|
| Transfere direto? | Mediana histórica · treino no Brasil → Regressão linear · treino nos EUA | −0,57 | [−0,70; −0,44] | 0,189 | [0,169; 0,205] |
| Transfere direto? | Mediana histórica · treino no Brasil → XGBoost (v0.4) · treino nos EUA | −1,11 | [−1,28; −0,96] | 0,229 | [0,211; 0,243] |
| Transfere direto? | Mediana histórica · treino no Brasil → XGBoost com grafo · treino nos EUA | −2,06 | [−2,29; −1,84] | 0,324 | [0,310; 0,335] |
| Transfere direto? | Mediana histórica · treino no Brasil → GAT · treino nos EUA | −1,97 | [−2,20; −1,75] | 0,327 | [0,313; 0,338] |
| Distância até treinar aqui | Regressão linear · treino no Brasil → Regressão linear · treino nos EUA | 0,39 | [0,36; 0,42] | −0,018 | [−0,020; −0,016] |
| Distância até treinar aqui | XGBoost (v0.4) · treino no Brasil → XGBoost (v0.4) · treino nos EUA | 0,39 | [0,34; 0,43] | −0,032 | [−0,035; −0,030] |
| Distância até treinar aqui | XGBoost com grafo · treino no Brasil → XGBoost com grafo · treino nos EUA | 0,44 | [0,41; 0,48] | −0,035 | [−0,038; −0,033] |
| Distância até treinar aqui | GAT · treino no Brasil → GAT · treino nos EUA | 0,65 | [0,61; 0,69] | −0,039 | [−0,042; −0,037] |
| O treino americano ajuda? | XGBoost (v0.4) · treino no Brasil → XGBoost (v0.4) · EUA + ajuste no Brasil | 0,01 | [−0,00; 0,01] | −0,001 | [−0,002; 0,000] |
| O treino americano ajuda? | XGBoost com grafo · treino no Brasil → XGBoost com grafo · EUA + ajuste no Brasil | 0,02 | [0,02; 0,03] | −0,002 | [−0,003; −0,001] |
| O treino americano ajuda? | GAT · treino no Brasil → GAT · EUA + ajuste no Brasil | 0,01 | [−0,00; 0,02] | 0,000 | [−0,000; 0,001] |
| O treino americano ajuda? | XGBoost com grafo · treino no Brasil, só o último mês → XGBoost com grafo · EUA + ajuste no Brasil, só o último mês | −0,10 | [−0,13; −0,07] | 0,003 | [0,001; 0,004] |
| O treino americano ajuda? | XGBoost com grafo · treino no Brasil, só os últimos 3 meses → XGBoost com grafo · EUA + ajuste no Brasil, só os últimos 3 meses | 0,04 | [0,02; 0,05] | −0,001 | [−0,002; 0,000] |
| O treino americano ajuda? | XGBoost com grafo · treino no Brasil, só os últimos 6 meses → XGBoost com grafo · EUA + ajuste no Brasil, só os últimos 6 meses | 0,04 | [0,03; 0,05] | −0,002 | [−0,003; −0,001] |
| A arquitetura transfere? Grafo | XGBoost (v0.4) · treino no Brasil → XGBoost com grafo · treino no Brasil | −1,00 | [−1,08; −0,93] | 0,098 | [0,094; 0,102] |
| A arquitetura transfere? Rede | XGBoost com grafo · treino no Brasil → GAT · treino no Brasil | −0,11 | [−0,13; −0,10] | 0,007 | [0,006; 0,008] |
| Código da companhia | XGBoost (v0.4) · treino no Brasil → XGBoost (v0.4) · treino no Brasil, com o código da companhia | −0,00 | [−0,01; 0,00] | 0,001 | [0,000; 0,002] |
| Código da companhia | XGBoost com grafo · treino no Brasil → XGBoost com grafo · treino no Brasil, com o código da companhia | 0,00 | [−0,00; 0,00] | 0,001 | [0,000; 0,001] |
| Código da companhia | GAT · treino no Brasil → GAT · treino no Brasil, com o código da companhia | 0,00 | [−0,01; 0,01] | −0,000 | [−0,001; 0,000] |
| Quantos meses superam o modelo americano? | XGBoost com grafo · treino nos EUA → XGBoost com grafo · treino no Brasil, só o último mês | −0,05 | [−0,08; −0,01] | 0,010 | [0,008; 0,012] |
| Quantos meses superam o modelo americano? | XGBoost com grafo · treino nos EUA → XGBoost com grafo · treino no Brasil, só os últimos 3 meses | −0,18 | [−0,22; −0,14] | 0,024 | [0,022; 0,026] |
| Quantos meses superam o modelo americano? | XGBoost com grafo · treino nos EUA → XGBoost com grafo · treino no Brasil, só os últimos 6 meses | −0,32 | [−0,36; −0,28] | 0,030 | [0,028; 0,031] |

### Referência: os modelos americanos nos EUA

| Modelo | MAE (min) | IC 95% | Viés | PR-AUC ≥ 15 min | IC 95% | ROC-AUC | Cobertura P10–P90 |
|---|---:|---|---:|---:|---|---:|---:|
| Mediana histórica · treino nos EUA | 18,71 | [17,25; 20,29] | −13,09 | 0,320 | [0,295; 0,346] | 0,661 | — |
| Regressão linear · treino nos EUA | 17,87 | [16,52; 19,32] | −11,68 | 0,501 | [0,470; 0,528] | 0,758 | — |
| XGBoost (v0.4) · treino nos EUA | 17,15 | [15,88; 18,46] | −9,58 | 0,543 | [0,513; 0,571] | 0,778 | — |
| XGBoost com grafo · treino nos EUA | 15,65 | [14,52; 16,85] | −8,28 | 0,638 | [0,613; 0,660] | 0,817 | — |
| GAT · treino nos EUA | 15,43 | [14,31; 16,61] | −9,24 | 0,640 | [0,615; 0,662] | 0,819 | 77,5% |

## 30 minutos antes da partida

### No Brasil

| Modelo | MAE (min) | IC 95% | Viés | PR-AUC ≥ 15 min | IC 95% | ROC-AUC | Cobertura P10–P90 |
|---|---:|---|---:|---:|---|---:|---:|
| XGBoost (v0.4) · treino nos EUA | 11,31 | [10,81; 11,82] | −5,73 | 0,501 | [0,467; 0,529] | 0,789 | — |
| XGBoost (v0.4) · EUA + ajuste no Brasil | 10,87 | [10,39; 11,34] | −4,14 | 0,536 | [0,502; 0,563] | 0,808 | — |
| XGBoost (v0.4) · treino no Brasil | 10,86 | [10,38; 11,34] | −4,30 | 0,539 | [0,505; 0,566] | 0,809 | — |
| XGBoost com grafo · treino nos EUA | 10,28 | [9,85; 10,71] | −4,61 | 0,589 | [0,558; 0,615] | 0,827 | — |
| XGBoost com grafo · EUA + ajuste no Brasil | 9,82 | [9,42; 10,23] | −3,57 | 0,618 | [0,588; 0,643] | 0,842 | — |
| XGBoost com grafo · treino no Brasil | 9,80 | [9,40; 10,20] | −3,59 | 0,621 | [0,591; 0,646] | 0,843 | — |
| GAT · treino nos EUA | 10,36 | [9,94; 10,79] | −5,19 | 0,591 | [0,561; 0,617] | 0,830 | 80,2% |
| GAT · EUA + ajuste no Brasil | 9,67 | [9,28; 10,06] | −4,08 | 0,630 | [0,600; 0,654] | 0,848 | 77,8% |
| GAT · treino no Brasil | 9,66 | [9,27; 10,05] | −3,95 | 0,630 | [0,600; 0,654] | 0,848 | 77,0% |

Diferença pareada nas mesmas semanas (MAE negativo e PR-AUC positiva favorecem o segundo modelo):

| Pergunta | De → para | Diferença de MAE | IC 95% | Diferença de PR-AUC | IC 95% |
|---|---|---:|---|---:|---|
| Distância até treinar aqui | XGBoost (v0.4) · treino no Brasil → XGBoost (v0.4) · treino nos EUA | 0,45 | [0,41; 0,49] | −0,038 | [−0,040; −0,035] |
| Distância até treinar aqui | XGBoost com grafo · treino no Brasil → XGBoost com grafo · treino nos EUA | 0,48 | [0,44; 0,51] | −0,032 | [−0,034; −0,030] |
| Distância até treinar aqui | GAT · treino no Brasil → GAT · treino nos EUA | 0,70 | [0,66; 0,75] | −0,038 | [−0,040; −0,037] |
| O treino americano ajuda? | XGBoost (v0.4) · treino no Brasil → XGBoost (v0.4) · EUA + ajuste no Brasil | 0,00 | [−0,00; 0,01] | −0,002 | [−0,003; −0,002] |
| O treino americano ajuda? | XGBoost com grafo · treino no Brasil → XGBoost com grafo · EUA + ajuste no Brasil | 0,02 | [0,01; 0,03] | −0,003 | [−0,003; −0,002] |
| O treino americano ajuda? | GAT · treino no Brasil → GAT · EUA + ajuste no Brasil | 0,01 | [−0,00; 0,02] | −0,000 | [−0,001; 0,001] |
| A arquitetura transfere? Grafo | XGBoost (v0.4) · treino no Brasil → XGBoost com grafo · treino no Brasil | −1,06 | [−1,14; −0,98] | 0,082 | [0,079; 0,086] |
| A arquitetura transfere? Rede | XGBoost com grafo · treino no Brasil → GAT · treino no Brasil | −0,15 | [−0,16; −0,13] | 0,009 | [0,008; 0,010] |

### Referência: os modelos americanos nos EUA

| Modelo | MAE (min) | IC 95% | Viés | PR-AUC ≥ 15 min | IC 95% | ROC-AUC | Cobertura P10–P90 |
|---|---:|---|---:|---:|---|---:|---:|
| Mediana histórica · treino nos EUA | 18,71 | [17,25; 20,29] | −13,09 | 0,320 | [0,295; 0,346] | 0,661 | — |
| XGBoost (v0.4) · treino nos EUA | 16,82 | [15,58; 18,09] | −9,27 | 0,572 | [0,542; 0,598] | 0,792 | — |
| XGBoost com grafo · treino nos EUA | 15,15 | [14,06; 16,31] | −8,03 | 0,672 | [0,649; 0,693] | 0,835 | — |
| GAT · treino nos EUA | 14,93 | [13,85; 16,07] | −8,94 | 0,676 | [0,653; 0,697] | 0,838 | 77,8% |

## 120 minutos antes da partida

### No Brasil

| Modelo | MAE (min) | IC 95% | Viés | PR-AUC ≥ 15 min | IC 95% | ROC-AUC | Cobertura P10–P90 |
|---|---:|---|---:|---:|---|---:|---:|
| XGBoost (v0.4) · treino nos EUA | 12,02 | [11,46; 12,59] | −6,60 | 0,398 | [0,358; 0,431] | 0,732 | — |
| XGBoost (v0.4) · EUA + ajuste no Brasil | 11,76 | [11,23; 12,29] | −4,79 | 0,425 | [0,385; 0,458] | 0,750 | — |
| XGBoost (v0.4) · treino no Brasil | 11,75 | [11,21; 12,28] | −4,83 | 0,427 | [0,387; 0,459] | 0,752 | — |
| XGBoost com grafo · treino nos EUA | 11,44 | [10,93; 11,96] | −5,61 | 0,480 | [0,445; 0,509] | 0,770 | — |
| XGBoost com grafo · EUA + ajuste no Brasil | 11,11 | [10,63; 11,60] | −4,29 | 0,508 | [0,473; 0,537] | 0,790 | — |
| XGBoost com grafo · treino no Brasil | 11,10 | [10,62; 11,59] | −4,31 | 0,510 | [0,475; 0,538] | 0,791 | — |
| GAT · treino nos EUA | 11,61 | [11,09; 12,13] | −6,12 | 0,482 | [0,447; 0,512] | 0,773 | 79,7% |
| GAT · EUA + ajuste no Brasil | 10,96 | [10,48; 11,45] | −4,97 | 0,518 | [0,483; 0,547] | 0,797 | 77,7% |
| GAT · treino no Brasil | 10,97 | [10,49; 11,46] | −4,94 | 0,517 | [0,482; 0,546] | 0,796 | 76,9% |

Diferença pareada nas mesmas semanas (MAE negativo e PR-AUC positiva favorecem o segundo modelo):

| Pergunta | De → para | Diferença de MAE | IC 95% | Diferença de PR-AUC | IC 95% |
|---|---|---:|---|---:|---|
| Distância até treinar aqui | XGBoost (v0.4) · treino no Brasil → XGBoost (v0.4) · treino nos EUA | 0,27 | [0,23; 0,32] | −0,029 | [−0,033; −0,026] |
| Distância até treinar aqui | XGBoost com grafo · treino no Brasil → XGBoost com grafo · treino nos EUA | 0,34 | [0,30; 0,38] | −0,030 | [−0,033; −0,028] |
| Distância até treinar aqui | GAT · treino no Brasil → GAT · treino nos EUA | 0,63 | [0,59; 0,68] | −0,035 | [−0,038; −0,032] |
| O treino americano ajuda? | XGBoost (v0.4) · treino no Brasil → XGBoost (v0.4) · EUA + ajuste no Brasil | 0,01 | [−0,00; 0,02] | −0,002 | [−0,003; −0,000] |
| O treino americano ajuda? | XGBoost com grafo · treino no Brasil → XGBoost com grafo · EUA + ajuste no Brasil | 0,01 | [0,00; 0,02] | −0,002 | [−0,003; −0,000] |
| O treino americano ajuda? | GAT · treino no Brasil → GAT · EUA + ajuste no Brasil | −0,01 | [−0,02; 0,00] | 0,001 | [0,000; 0,002] |
| A arquitetura transfere? Grafo | XGBoost (v0.4) · treino no Brasil → XGBoost com grafo · treino no Brasil | −0,64 | [−0,69; −0,59] | 0,083 | [0,078; 0,088] |
| A arquitetura transfere? Rede | XGBoost com grafo · treino no Brasil → GAT · treino no Brasil | −0,13 | [−0,15; −0,11] | 0,007 | [0,005; 0,009] |

### Referência: os modelos americanos nos EUA

| Modelo | MAE (min) | IC 95% | Viés | PR-AUC ≥ 15 min | IC 95% | ROC-AUC | Cobertura P10–P90 |
|---|---:|---|---:|---:|---|---:|---:|
| Mediana histórica · treino nos EUA | 18,71 | [17,25; 20,29] | −13,09 | 0,320 | [0,295; 0,346] | 0,661 | — |
| XGBoost (v0.4) · treino nos EUA | 17,62 | [16,31; 18,99] | −10,09 | 0,502 | [0,470; 0,530] | 0,757 | — |
| XGBoost com grafo · treino nos EUA | 16,43 | [15,22; 17,70] | −8,96 | 0,597 | [0,570; 0,620] | 0,797 | — |
| GAT · treino nos EUA | 16,16 | [14,97; 17,41] | −10,04 | 0,601 | [0,575; 0,625] | 0,800 | 77,7% |

## 180 minutos antes da partida

### No Brasil

| Modelo | MAE (min) | IC 95% | Viés | PR-AUC ≥ 15 min | IC 95% | ROC-AUC | Cobertura P10–P90 |
|---|---:|---|---:|---:|---|---:|---:|
| XGBoost (v0.4) · treino nos EUA | 12,21 | [11,62; 12,80] | −6,88 | 0,364 | [0,323; 0,398] | 0,710 | — |
| XGBoost (v0.4) · EUA + ajuste no Brasil | 12,00 | [11,44; 12,55] | −5,06 | 0,390 | [0,349; 0,424] | 0,728 | — |
| XGBoost (v0.4) · treino no Brasil | 12,00 | [11,45; 12,56] | −5,14 | 0,391 | [0,350; 0,424] | 0,728 | — |
| XGBoost com grafo · treino nos EUA | 11,96 | [11,39; 12,52] | −6,21 | 0,409 | [0,370; 0,441] | 0,733 | — |
| XGBoost com grafo · EUA + ajuste no Brasil | 11,64 | [11,12; 12,16] | −4,64 | 0,434 | [0,395; 0,466] | 0,752 | — |
| XGBoost com grafo · treino no Brasil | 11,64 | [11,12; 12,16] | −4,73 | 0,437 | [0,399; 0,469] | 0,754 | — |
| GAT · treino nos EUA | 12,10 | [11,54; 12,67] | −6,80 | 0,413 | [0,374; 0,446] | 0,736 | 79,9% |
| GAT · EUA + ajuste no Brasil | 11,51 | [10,99; 12,04] | −5,55 | 0,444 | [0,405; 0,476] | 0,758 | 77,2% |
| GAT · treino no Brasil | 11,53 | [11,00; 12,05] | −5,45 | 0,442 | [0,403; 0,473] | 0,758 | 76,6% |

Diferença pareada nas mesmas semanas (MAE negativo e PR-AUC positiva favorecem o segundo modelo):

| Pergunta | De → para | Diferença de MAE | IC 95% | Diferença de PR-AUC | IC 95% |
|---|---|---:|---|---:|---|
| Distância até treinar aqui | XGBoost (v0.4) · treino no Brasil → XGBoost (v0.4) · treino nos EUA | 0,20 | [0,16; 0,25] | −0,027 | [−0,030; −0,023] |
| Distância até treinar aqui | XGBoost com grafo · treino no Brasil → XGBoost com grafo · treino nos EUA | 0,32 | [0,27; 0,37] | −0,029 | [−0,032; −0,026] |
| Distância até treinar aqui | GAT · treino no Brasil → GAT · treino nos EUA | 0,57 | [0,52; 0,63] | −0,029 | [−0,032; −0,026] |
| O treino americano ajuda? | XGBoost (v0.4) · treino no Brasil → XGBoost (v0.4) · EUA + ajuste no Brasil | −0,01 | [−0,02; 0,00] | −0,001 | [−0,002; 0,001] |
| O treino americano ajuda? | XGBoost com grafo · treino no Brasil → XGBoost com grafo · EUA + ajuste no Brasil | 0,00 | [−0,01; 0,01] | −0,003 | [−0,005; −0,001] |
| O treino americano ajuda? | GAT · treino no Brasil → GAT · EUA + ajuste no Brasil | −0,01 | [−0,02; −0,00] | 0,002 | [0,001; 0,003] |
| A arquitetura transfere? Grafo | XGBoost (v0.4) · treino no Brasil → XGBoost com grafo · treino no Brasil | −0,36 | [−0,40; −0,33] | 0,046 | [0,043; 0,050] |
| A arquitetura transfere? Rede | XGBoost com grafo · treino no Brasil → GAT · treino no Brasil | −0,11 | [−0,13; −0,09] | 0,005 | [0,003; 0,007] |

### Referência: os modelos americanos nos EUA

| Modelo | MAE (min) | IC 95% | Viés | PR-AUC ≥ 15 min | IC 95% | ROC-AUC | Cobertura P10–P90 |
|---|---:|---|---:|---:|---|---:|---:|
| Mediana histórica · treino nos EUA | 18,71 | [17,25; 20,29] | −13,09 | 0,320 | [0,295; 0,346] | 0,661 | — |
| XGBoost (v0.4) · treino nos EUA | 18,00 | [16,65; 19,42] | −10,57 | 0,466 | [0,434; 0,496] | 0,739 | — |
| XGBoost com grafo · treino nos EUA | 17,30 | [16,01; 18,66] | −9,83 | 0,536 | [0,507; 0,562] | 0,769 | — |
| GAT · treino nos EUA | 16,97 | [15,71; 18,31] | −10,98 | 0,540 | [0,511; 0,566] | 0,771 | 77,3% |

## DPE contra o atraso observado na etapa seguinte

| | EUA | Brasil | Brasil com T_min dos EUA |
|---|---:|---:|---:|
| Arestas avaliadas | 6.433.457 | 734.506 | 734.506 |
| Solo previsto, mediana | 62 min | 55 min | 55 min |
| T_min aplicado, mediana | 42 min | 40 min | 36 min |
| MAE do DPE | 7,89 [7,18; 8,65] | 5,30 [4,91; 5,70] | 5,45 [5,05; 5,86] |
| MAE se nada passasse adiante | 14,30 | 8,56 | 8,56 |
| MAE se tudo passasse adiante | 13,62 | 8,15 | 8,15 |
| Correlação com o atraso observado | 0,63 | 0,65 | 0,66 |
| Etapas com residual acima de zero | 17,3% | 16,4% | 16,4% |
| Atrasaram ≥ 15 min, com residual | 74,7% | 63,0% | 58,6% |
| Atrasaram ≥ 15 min, sem residual | 8,8% | 7,5% | 8,3% |
| Atrasos ≥ 15 min com residual da etapa anterior | 64,0% | 62,2% | 58,0% |
| Minutos de atraso que cabem no residual | 46,5% | 41,6% | 40,1% |
| Com residual, saiu antes do que o DPE previa | 26,0% | 28,7% | 38,0% |
