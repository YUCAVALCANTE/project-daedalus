# Perguntas e hipóteses

**Pergunta central:** em que medida uma arquitetura híbrida de grafos temporais, simulação de eventos discretos e aprendizado de
máquina consegue reconstruir e prever a propagação de atrasos com dados operacionais e meteorológicos públicos?

| ID | Pergunta secundária |
|---|---|
| RQ01 | Como reconstruir relações entre milhões de etapas de voo? |
| RQ02 | Quais propriedades favorecem absorção ou amplificação de atrasos? |
| RQ03 | Grafos melhoram o desempenho frente a modelos tabulares fortes? |
| RQ04 | Com que antecedência é possível estimar atrasos subsequentes? |
| RQ05 | Um simulador calibrado reproduz eventos históricos não usados no ajuste? |
| RQ06 | Restrições operacionais reduzem previsões inconsistentes? |
| RQ07 | Como representar e comunicar dependências ausentes e incerteza? |
| RQ08 | A arquitetura pode ser transferida dos EUA para o Brasil? Respondida na v0.5.1: sim, e é melhor treiná-la com dados daqui ([E11](../benchmarks/README.md)) |

| Hipótese | Teste |
|---|---|
| H1 · topologia | Modelos com e sem relações de rotação, com as mesmas informações disponíveis |
| H2 · restrições | Taxa de violações físicas com e sem projeção de restrições |
| H3 · não linearidade | Resposta ao atraso inicial em estados diferentes da rede, com premissas explícitas |
| H4 · híbrido | Simulação, ML e combinação híbrida em períodos fora da calibração |

## Benchmarks

| ID | Comparação | Métrica central |
|---|---|---|
| E01 | Mediana histórica × regressão | MAE |
| E02 | Regressão × XGBoost | MAE / PR-AUC |
| E03 | XGBoost × LSTM | MAE por horizonte |
| E04 | XGBoost com features de grafo × GNN | MAE e IC da diferença |
| E05 | GNN estática × temporal | MAE / memória |
| E06 | Simulação × híbrido | Erro de distribuição / recuperação |
| E07 | Com × sem meteorologia | Ganho incremental |
| E08 | Com × sem rotação | Ganho incremental |
| E09 | Cobertura completa × parcial | Robustez e abstenção |
| E10 | Python × núcleo compilado | Latência e throughput |
| E11 | Treino nos EUA × ajustado × treino no Brasil | MAE, PR-AUC e IC da diferença |

**Aceite mínimo:** fontes e hashes rastreáveis; nenhuma violação de invariantes; métricas com denominador explícito; divisão
temporal reproduzível; comparação com baseline forte; ausências e hipóteses documentadas. Não há meta arbitrária de ganho:
resultado nulo ou negativo é válido.
