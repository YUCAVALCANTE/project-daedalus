# ADR 0010: Divisão temporal e regras de corte da previsão

- **Status:** aceita (v0.4)
- **Data:** 2026-12-25

## Contexto

A v0.4 é a primeira fase que treina modelos. A divisão 2019–2023 / 2024 / 2025 já estava no roadmap, mas faltava dizer o que
fazer com a pandemia, o que se sabe no instante da previsão e como escolher hiperparâmetros. Este ADR foi escrito **antes** de
qualquer resultado de previsão.

## Decisão

1. **Divisão por mês da data local de operação:** treino 2019-01 a 2023-12, validação 2024, teste 2025. Está em
   `daedalus.evaluation.particoes`, fora dos arquivos de configuração. Todo comando de previsão recusa meses de 2025; abrir o
   teste final exige um novo ADR, na v1.0.
2. **Pandemia:** 2020-03 a 2021-12 é um regime à parte. O treino principal **não** usa esses meses; o treino com todos os meses
   é análise de sensibilidade, sempre reportada ao lado.
3. **Alvo e horizontes:** atraso de partida em minutos e o evento "atraso ≥ 15 min", previstos 30, 60, 120 e 180 minutos antes
   da partida programada. O corte é `partida programada − horizonte`.
4. **O que se sabe no corte:** a programação dos voos e os fatos com `available_at ≤ corte`. O BTS é retrospectivo e não informa
   quando cada dado foi publicado, então `available_at` é suposto como o horário do evento **mais 5 minutos**.
5. **Fora das entradas:** causas de atraso, matrícula e rotação do voo previsto (só ficam observadas na partida) e hora do
   cancelamento, que o BTS não traz. Um voo vencido e não partido conta como "não partiu", sem dizer se foi cancelado.
6. **Quem é avaliado:** voos com partida real conhecida que ainda não tinham partido no corte. Cancelados não têm alvo; são
   contados e ficam fora.
7. **Escolha de hiperparâmetros:** a parada antecipada usa o segundo semestre de 2023, dentro do treino. 2024 só mede.
8. **Incerteza:** intervalo de 95% por reamostragem de semanas inteiras de 2024, com a diferença pareada entre modelos.

## Consequências

Os erros daqui valem para um modelo que não sabe qual aeronave fará o voo; o ganho da rotação é medido à parte, no E08. A
suposição de 5 minutos é otimista para quem dependa de fontes mais lentas. Cancelamentos ficam fora do alvo, então os modelos
não dizem nada sobre a chance de o voo não acontecer.
