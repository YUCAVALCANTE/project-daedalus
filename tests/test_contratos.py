"""Testes dos contratos do modelo canônico (JSON Schema)."""

import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from daedalus.domain import contratos

PASTA = Path(contratos.__file__).parent / "schemas"

EXEMPLOS = {
    "airport": {
        "airport_id": "13930",
        "iata": "ORD",
        "icao": "KORD",
        "name": "Chicago O'Hare International",
        "country": "US",
        "timezone": "America/Chicago",
        "latitude": 41.9786,
        "longitude": -87.9048,
        "valid_from": "2000-01-01",
        "valid_to": None,
    },
    "airline": {
        "airline_id": "19977",
        "operator_code": "UA",
        "icao_code": "UAL",
        "name": "United Air Lines Inc.",
        "valid_from": "1987-10-01",
        "valid_to": None,
    },
    "aircraft": {
        "aircraft_id": "N12345",
        "registration": "N12345",
        "aircraft_type": "B738",
        "valid_from": "2024-01-01",
        "valid_to": None,
    },
    "flight_leg": {
        "flight_id": "bts:2024-01-15:UA:1234:ORD",
        "source_id": "bts_reporting_carrier_on_time",
        "airline_id": "19977",
        "flight_number": 1234,
        "aircraft_id": "N12345",
        "aircraft_registration": "N12345",
        "origin_airport_id": "13930",
        "destination_airport_id": "12892",
        "operation_date_local": "2024-01-15",
        "scheduled_dep_utc": "2024-01-15T14:05:00Z",
        "scheduled_arr_utc": "2024-01-15T18:35:00Z",
        "actual_dep_utc": "2024-01-15T14:25:00Z",
        "actual_arr_utc": "2024-01-15T18:50:00Z",
        "departure_delay_min": 20,
        "arrival_delay_min": 15,
        "taxi_out_min": 18,
        "taxi_in_min": 7,
        "status": "operated",
        "cancellation_code": None,
        "delay_cause_min": {"carrier": 0, "weather": 0, "nas": 0, "security": 0, "late_aircraft": 15},
        "quality_flags": [],
    },
    "flight_event": {
        "event_id": "e1",
        "flight_id": "f1",
        "type": "off_block",
        "event_time": "2024-01-15T14:25:00Z",
        "available_at": "2024-01-15T14:26:00Z",
        "evidence_type": "observed",
    },
    "weather_observation": {
        "weather_id": "w1",
        "station_id": "KORD",
        "airport_id": "13930",
        "observed_at": "2024-01-15T13:51:00Z",
        "issued_at": "2024-01-15T13:54:00Z",
        "raw_metar": "KORD 151351Z 27012KT 10SM FEW040 M12/M19 A3030",
    },
    "rotation_edge": {
        "edge_id": "r1",
        "predecessor_id": "f0",
        "successor_id": "f1",
        "aircraft_registration": "N12345",
        "rule_version": "0.1.0",
        "confidence": 0.95,
        "scheduled_ground_min": 45,
        "reason_codes": ["mesma_matricula", "destino_igual_origem"],
        "available_at": "2024-01-15T12:00:00Z",
    },
    "prediction": {
        "prediction_id": "p1",
        "flight_id": "f1",
        "cutoff": "2024-01-15T12:05:00Z",
        "horizon_min": 120,
        "target": "arrival_delay_min",
        "quantiles": {"p10": -5, "p50": 4, "p90": 38},
        "model_id": "baseline-mediana-0.1",
        "quality_flags": [],
    },
    "experiment_run": {
        "run_id": "run-1",
        "data_version": "bts-2024-v1",
        "config_hash": "a" * 64,
        "code_commit": "b" * 40,
        "seed": 42,
        "status": "finished",
        "started_at": "2024-02-01T10:00:00Z",
        "finished_at": "2024-02-01T10:30:00Z",
        "artifacts": [{"path": "metricas.json", "sha256": "c" * 64}],
    },
}


def test_um_schema_por_tabela():
    assert sorted(p.name.removesuffix(".schema.json") for p in PASTA.glob("*.schema.json")) == sorted(contratos.TABELAS)


@pytest.mark.parametrize("tabela", contratos.TABELAS)
def test_schema_valido_e_fechado(tabela):
    schema = contratos.carregar_schema(tabela)
    Draft202012Validator.check_schema(schema)
    assert schema["$id"].endswith(f"/{tabela}.schema.json")
    assert schema["additionalProperties"] is False


@pytest.mark.parametrize("tabela", contratos.TABELAS)
def test_exemplo_valido(tabela):
    assert contratos.validar(tabela, EXEMPLOS[tabela]) == []


@pytest.mark.parametrize("tabela", contratos.TABELAS)
def test_campo_desconhecido_e_obrigatorio_ausente(tabela):
    extra = {**EXEMPLOS[tabela], "campo_inventado": 1}
    assert contratos.validar(tabela, extra)
    obrigatorio = contratos.carregar_schema(tabela)["required"][0]
    faltando = {k: v for k, v in EXEMPLOS[tabela].items() if k != obrigatorio}
    assert any(obrigatorio in e for e in contratos.validar(tabela, faltando))


def _voo(**mudancas):
    r = copy.deepcopy(EXEMPLOS["flight_leg"])
    r.update(mudancas)
    return r


def test_horario_precisa_estar_em_utc():
    assert contratos.validar("flight_leg", _voo(scheduled_dep_utc="2024-01-15T08:05:00-06:00"))
    assert contratos.validar("flight_leg", _voo(scheduled_dep_utc="2024-01-15 14:05"))


def test_cancelado_nao_tem_chegada():
    cancelado = _voo(status="cancelled", cancellation_code="B", actual_dep_utc=None, delay_cause_min=None)
    assert contratos.validar("flight_leg", cancelado)  # ainda tem actual_arr_utc e arrival_delay_min
    cancelado.update(actual_arr_utc=None, arrival_delay_min=None, departure_delay_min=None, taxi_out_min=None, taxi_in_min=None)
    assert contratos.validar("flight_leg", cancelado) == []


def test_codigo_de_cancelamento_so_em_voo_cancelado():
    assert contratos.validar("flight_leg", _voo(cancellation_code="A"))


def test_desviado_nao_tem_atraso_de_chegada():
    assert contratos.validar("flight_leg", _voo(status="diverted"))
    assert contratos.validar("flight_leg", _voo(status="diverted", arrival_delay_min=None, actual_arr_utc=None)) == []


def test_chegada_depois_da_partida():
    assert contratos.validar("flight_leg", _voo(scheduled_arr_utc="2024-01-15T14:00:00Z"))
    assert contratos.validar("flight_leg", _voo(actual_arr_utc="2024-01-15T14:20:00Z"))


def test_informacao_do_futuro_e_recusada():
    evento = {**EXEMPLOS["flight_event"], "available_at": "2024-01-15T14:00:00Z"}
    assert contratos.validar("flight_event", evento) == ["available_at: anterior ao event_time (informação do futuro)"]


def test_quantis_em_ordem():
    p = copy.deepcopy(EXEMPLOS["prediction"])
    p["quantiles"] = {"p10": 10, "p50": 4, "p90": 38}
    assert contratos.validar("prediction", p) == ["quantiles: esperado p10 <= p50 <= p90"]


def test_confianca_entre_zero_e_um():
    assert contratos.validar("rotation_edge", {**EXEMPLOS["rotation_edge"], "confidence": 1.2})
    assert contratos.validar("rotation_edge", {**EXEMPLOS["rotation_edge"], "successor_id": "f0"})


def test_tabela_desconhecida():
    with pytest.raises(KeyError):
        contratos.carregar_schema("passageiro")


def test_schemas_em_utf8_e_formatados():
    for p in PASTA.glob("*.schema.json"):
        texto = p.read_text(encoding="utf-8")
        assert texto == json.dumps(json.loads(texto), ensure_ascii=False, indent=2) + "\n", p.name
