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
