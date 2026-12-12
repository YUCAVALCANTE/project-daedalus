# TAGE: reconstrução de rotações

<p align="center"><img src="../figuras/grafo-temporal.png" alt="Grafo de dependências" width="80%"></p>

```text
para cada aeronave observada:
    etapas = ordenar_por_horario_real(etapas_elegiveis(aeronave))
    para cada (anterior, seguinte) consecutivos:
        evidencia = validar_rotacao(anterior, seguinte)
        se evidencia.consistente:   emitir_aresta(anterior, seguinte, evidencia)
        senão:                      quarentena(anterior, seguinte, evidencia)
```

*Pseudocódigo conceitual.* A validação verifica compatibilidade espacial (destino do anterior = origem do seguinte), intervalo
plausível e sobreposição. Um voo ausente entre duas etapas pode ser voo não reportado: operações incompatíveis nunca são
conectadas automaticamente.

| Estrutura | Custo esperado |
|---|---|
| Ordenação por matrícula e tempo | `O(N log N)`; partições ordenadas permitem merge incremental |
| Índice de janelas temporais | Busca binária `O(log N) + O(k)` |
| CSR / matrizes esparsas | Travessia proporcional às arestas visitadas |
| Cache de subgrafos | Chave por versão e instante de corte |

Cada aresta guarda: tipo, origem, `valid_from`/`valid_to`, `available_at`, regra e confiança. Sem verdade-terreno independente,
o projeto reporta **consistência e concordância**, não acurácia causal. Na previsão, a matrícula do voo futuro não é tratada como
conhecida de antemão.

## Regras implementadas (v0.3, `rule_version` 0.1.0)

Código em `src/daedalus/temporal_graph/rotacoes.py`, comando `daedalus rotacoes bts`.

| Passo | Regra |
|---|---|
| Elegíveis | Etapas da silver com matrícula e não canceladas |
| Ordem | Matrícula, partida programada (UTC) e `flight_id` como desempate |
| Recusa (primeiro motivo que se aplica) | `partida_simultanea` · `anterior_desviado` · `destino_difere_da_origem` · `sobreposicao_real` (partida real antes da chegada real) · `intervalo_longo` (solo programado acima de 12 h) |
| Aceita com alerta | `margem_programada_negativa` (−0,2 na confiança) · `companhia_diferente` (−0,2) · `sem_horario_real` (−0,1) |
| `available_at` | Partida real da etapa seguinte; sem ela, a programada |
| Borda do período | O período inteiro é processado de uma vez; a aresta fica no mês da etapa seguinte |

A confiança é um escore de consistência das evidências, não uma probabilidade calibrada. Pares recusados vão para
`data/quarantine/rotation_edge/bts/` com o motivo, para a auditoria da v0.3.
