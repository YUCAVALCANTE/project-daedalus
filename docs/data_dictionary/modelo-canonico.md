# Modelo canônico

Os tipos estão em JSON Schema (Draft 2020-12) em [`src/daedalus/domain/schemas/`](../../src/daedalus/domain/schemas), um
arquivo por tabela. `daedalus.domain.contratos.validar(tabela, registro)` confere um registro contra o schema e contra as
regras que JSON Schema não expressa.

| Tabela | Chaves e campos essenciais |
|---|---|
| `airport` | airport_id, iata, icao, timezone (IANA), country, valid_from/to |
| `airline` | airline_id, operator_code, name, valid_from/to |
| `aircraft` | aircraft_id, registration, aircraft_type, valid_from/to |
| `flight_leg` | flight_id, source_id, airline_id, aircraft_id?, origin/destination_airport_id, horários programados/reais em UTC, status, quality_flags |
| `flight_event` | event_id, flight_id, type, event_time, available_at, evidence_type |
| `weather_observation` | weather_id, station_id, airport_id, observed_at, issued_at, raw_metar |
| `rotation_edge` | edge_id, predecessor_id, successor_id, rule_version, confidence, available_at |
| `prediction` | prediction_id, flight_id, cutoff, horizon_min, target, quantiles (p10/p50/p90), model_id |
| `experiment_run` | run_id, data_version, config_hash, code_commit, seed, status, artifacts |

## Regras garantidas pelos contratos

| Regra | Onde |
|---|---|
| Todo instante em UTC, ISO 8601 terminado em `Z`; a data de serviço (`operation_date_local`) é local | Schema |
| Nenhum campo fora do contrato (`additionalProperties: false`) | Schema |
| Voo cancelado não tem chegada nem atraso de chegada; código de cancelamento só em voo cancelado | Schema |
| Voo desviado não tem atraso de chegada | Schema |
| Chegada posterior à partida (programada e real) | `validar` |
| `available_at` nunca antes do fato (`event_time`, `observed_at`) | `validar` |
| Quantis em ordem: P10 ≤ P50 ≤ P90 | `validar` |
| Aresta de rotação não liga um voo a ele mesmo; confiança entre 0 e 1 | Schema e `validar` |

Mudança de contrato é mudança de versão: o `$id` traz `/schemas/v1/`, e uma quebra de compatibilidade vira `v2` com ADR.
