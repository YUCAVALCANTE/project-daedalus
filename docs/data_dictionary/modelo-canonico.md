# Modelo canônico

| Tabela | Chaves e campos essenciais |
|---|---|
| `airport` | airport_id, icao, iata, timezone, valid_from/to |
| `airline` | airline_id, operator_code, name, valid_from/to |
| `aircraft` | aircraft_id, registration, aircraft_type, validade |
| `flight_leg` | flight_id, airline_id, aircraft_id?, origin_id, destination_id, horários programados/reais em UTC, status, source_id |
| `flight_event` | event_id, flight_id, type, event_time, available_at, evidence_type |
| `weather_observation` | weather_id, station_id, airport_id, observed_at, issued_at, raw_metar |
| `rotation_edge` | edge_id, predecessor_id, successor_id, rule_version, confidence, available_at |
| `prediction` | prediction_id, flight_id, cutoff, horizon, quantiles, model_id, quality_flags |
| `experiment_run` | run_id, data_version, config_hash, code_commit, seed, status, artifacts |

Os tipos finais serão definidos em JSON Schema na v0.1.
