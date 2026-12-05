# AGI: previsão probabilística

O alvo inicial é o **atraso de partida em minutos** (e a classificação ≥ 15 min), em horizontes de 30, 60, 120 e 180 minutos
antes da partida programada.

## Message passing

```
h_v^(l+1) = φ( h_v^(l), AGG_{u ∈ N(v)} ψ(h_u^(l), e_uv) )
```

Só vizinhos e arestas **válidos no instante de corte** entram na agregação. O grafo de avaliação nunca contém rótulos ou relações futuras.

## Quantis

Perda pinball para o quantil `τ`, com erro `u = y − q_τ`:

```
L_τ(u) = max(τ·u, (τ − 1)·u)
```

P50 é a estimativa central; P10 e P90 formam um intervalo nominal de 80%, cuja **cobertura real** é medida fora da amostra.

| Métrica | Para quê |
|---|---|
| MAE / RMSE | Erro pontual e sensibilidade a atrasos extremos |
| Pinball / CRPS | Qualidade dos quantis ou da distribuição |
| Cobertura / largura | Calibração e utilidade do intervalo |
| PR-AUC / F1 / recall | Classificação com classes desbalanceadas |
| Subgrupos | Companhia, aeroporto, horizonte e regime |

Sem informação suficiente, o modelo **se abstém** ou devolve intervalo ampliado calibrado.
