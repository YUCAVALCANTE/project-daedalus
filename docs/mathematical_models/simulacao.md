# DESE: simulação de eventos discretos

<p align="center"><img src="../figuras/ciclo-simulador.png" alt="Ciclo do simulador" width="70%"></p>

Fila de prioridade ordenada por `(timestamp, desempate)`; inserção e remoção em `O(log n)`.

| Modo | Regra |
|---|---|
| Historical Replay | Reproduz eventos registrados; valida reconstrução, não previsão |
| Predictive Simulation | Estado até o corte + parâmetros calibrados; avaliado contra observações retidas |
| Counterfactual Simulation | Muda um parâmetro hipotético mantendo seeds; resultado condicional ao modelo |

## Invariantes (testadas a cada execução)

* O relógio nunca volta; eventos derivados não antecedem seus requisitos.
* Uma aeronave não ocupa dois estados mutuamente exclusivos.
* Cancelamento não gera chegada normal.
* Mesma versão, configuração e seed produzem a mesma sequência.
* Todo evento declara se é observado, estimado ou contrafactual.
