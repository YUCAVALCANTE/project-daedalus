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
