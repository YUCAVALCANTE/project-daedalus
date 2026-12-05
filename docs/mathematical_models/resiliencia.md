# NRAE: resiliência e atribuição

| Métrica | Definição proposta |
|---|---|
| Total Delay Minutes | Soma dos minutos positivos de atraso nas operações elegíveis (declarar partida ou chegada) |
| Reactionary Delay | Parcela estimada ou reportada associada à operação anterior |
| Delay Amplification Ratio | `DAR = Σ P(i) / D₀`, para `D₀ > 0` |
| Recovery Time | Tempo até voltar a um critério de normalidade definido antes |
| Cascade Size | Número de operações secundárias distintas afetadas no modelo |
| Operational Slack | Distribuição das margens de solo e recuperação |

`DAR > 1` indica que os minutos secundários estimados superam o atraso inicial. Não é probabilidade nem perda financeira. Com
várias origens, a atribuição usa simulações pareadas, para não somar o mesmo impacto em cascatas sobrepostas. Comparações entre
companhias ou aeroportos são normalizadas por exposição e volume.
