# DPE: propagação de atrasos

## Margem de solo

Para duas etapas consecutivas da mesma aeronave, `i` (anterior) e `j` (seguinte):

```
B(i,j) = S_dep(j) − S_arr(i) − T_min(i,j)
```

* `S_dep(j)`: partida programada de `j`
* `S_arr(i)`: chegada programada de `i`
* `T_min(i,j)`: tempo mínimo de solo estimado (turnaround)

## Atraso residual

Com atraso de chegada `D(i)`:

```
P(i,j) = max(0, D(i) − B(i,j))
```

Se `B < 0`, a programação já é insuficiente mesmo sem atraso anterior. Para isolar o efeito do atraso herdado:
`max(0, D(i) − B) − max(0, −B)`. É uma **restrição simplificada**, não uma atribuição causal observada.

| Situação | Comportamento esperado |
|---|---|
| Atraso absorvido | Margem maior que o atraso; residual zero |
| Parcialmente transmitido | Margem positiva menor que o atraso; residual positivo |
| Programação insuficiente | Margem negativa; separar déficit estrutural do incremento herdado |
| Cancelamento / desvio | Não gera cadeia normal; estados separados |
| Múltiplas dependências | Regra explícita (máximo, não soma) para não contar o mesmo atraso duas vezes |

## Extensão

```
Â_dep(j) = max(S_dep(j), Â_arr(i) + T̂_min(i,j), R̂(j))
```

`R̂(j)` é a disponibilidade associada a outras restrições modeladas. Sem observação, seu efeito é rotulado como residual, nunca
convertido em explicação específica (tripulação, manutenção).

## Turnaround mínimo

`T_min` é calibrado por grupo comparável (aeroporto, companhia, aeronave, faixa horária) com **quantis baixos robustos** dos tempos
de solo observados, filtro de qualidade e fallback hierárquico, usando só dados de treino. É uma aproximação estatística, não o
tempo mínimo operacional certificado.

## Exemplo didático (valores ilustrativos, não são dados reais)

| Etapa | Atraso inicial ou herdado | Margem para a próxima |
|---|---|---|
| GRU → BSB | 60 min | 15 min |
| BSB → REC | 45 min | 10 min |
| REC → SSA | 35 min | 20 min |
| SSA → GRU | 15 min | — |

Atraso secundário acumulado: 95 min. *Delay Amplification Ratio* = 95 / 60 = **1,58**.

## Avaliação prevista

Comparar `P(i,j)` com `LateAircraftDelay` (atraso que a companhia atribui à aeronave anterior) nos registros elegíveis: erro,
cobertura, viés por grupo e proporção de estimativas incompatíveis. O campo reportado não é verdade causal.

## Implementação do baseline (v0.3)

Código em `src/daedalus/propagation/dpe.py`, comando `daedalus dpe bts`.

| Escolha | Valor padrão | Por quê |
|---|---|---|
| `T_min` | Quantil 5% do solo real por aeroporto e companhia; recuo para companhia e depois global com menos de 50 observações | Quantil baixo robusto, como previsto acima |
| Arestas usadas na calibração | Só as sem alerta (`reason_codes` básicos) e com solo real ≥ 0 | Evita calibrar com trocas de aeronave e margens incoerentes |
| Calibração | 2023-12 a 2024-06 | Meses diferentes dos de avaliação |
| Avaliação | 2024-07 a 2024-12 | 2025 é recusado nos dois papéis (teste final bloqueado) |
| Comparação | `P_herdado` × `LateAircraftDelay` nas arestas cuja etapa seguinte tem causa reportada | O BTS só reporta causas com chegada ≥ 15 min |

Métricas: MAE, viés, correlação de Pearson, médias, e precisão/revocação de "propagou" (valor > 0). Saída em
`data/reports/bts/dpe/`: `comparacao.md`, CSV por mês e companhia, `tmin.csv` e `parametros_e_resultado.json`.
