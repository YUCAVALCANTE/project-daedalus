# Dicionário de dados: BTS → modelo canônico

| Campo BTS | Modelo canônico / finalidade |
|---|---|
| `FlightDate` | `operation_date_local`: data de serviço |
| `Reporting_Airline`, `Flight_Number_Reporting_Airline` | `operator_code`, `flight_number` |
| `Tail_Number` | `aircraft_registration`: rotação observada |
| `Origin`, `Dest` | `origin_airport_id`, `destination_airport_id` |
| `CRSDepTime`, `CRSArrTime` | `scheduled_dep`, `scheduled_arr` (local e UTC) |
| `DepTime`, `ArrTime` | `actual_dep`, `actual_arr` |
| `DepDelay`, `ArrDelay` | `departure_delay_min`, `arrival_delay_min` (com sinal) |
| `TaxiOut`, `TaxiIn` | `taxi_out_min`, `taxi_in_min` |
| `Cancelled`, `Diverted` | `status`: nunca imputar chegada inexistente |
| `CarrierDelay`, `WeatherDelay`, `NASDelay`, `SecurityDelay` | Rótulos retrospectivos; **nunca** entrada de previsão |
| `LateAircraftDelay` | Atraso atribuído à aeronave anterior; proxy para validar o DPE |

## Regras de qualidade

| Tipo | Regra |
|---|---|
| Temporal | Fuso IANA, horário `2400`, virada de dia, horário de verão; inconsistências em quarentena |
| Integridade | Chave única por versão; destino do anterior compatível com origem do seguinte |
| Status | Cancelado ou desviado não é voo normal |
| Completude | Reportar nulos por companhia, aeroporto e mês; nunca criar matrícula fictícia |
| Proveniência | Hash, versão do schema, fonte, código de transformação, timestamp de ingestão |
| Idempotência | Reprocessar em staging, comparar contagens e hash, publicar de forma atômica |

## Como a silver aplica as regras

Implementação em `src/daedalus/ingestion/silver_bts.py` (versão das regras gravada no Parquet).

| Situação | Tratamento |
|---|---|
| Partida programada | `FlightDate` + `CRSDepTime` no fuso IANA da origem; `2400` é meia-noite do dia seguinte (flag `horario_2400`) |
| Código IATA que mudou | `FUSOS_HISTORICOS` em `silver_bts.py` cobre códigos antigos que o `airportsdata` não lista mais (ex.: PBI) |
| Chegada programada | Partida + `CRSElapsedTime`; `CRSArrTime` só confere (flag `chegada_programada_diverge`) |
| Horários reais | Programados + `DepDelay`/`ArrDelay`; `DepTime`/`ArrTime` só conferem |
| Volta do horário de verão | Primeira ocorrência, flag `horario_local_ambiguo` |
| Horário inexistente, aeroporto sem fuso, horário ilegível, chegada antes da partida, chave duplicada | Quarentena com motivo |
| Cancelado / desviado | Sem chegada real nem atraso de chegada |
| Matrícula ausente ou fora do padrão | Nula, com flag `matricula_ausente` ou `matricula_invalida` |
