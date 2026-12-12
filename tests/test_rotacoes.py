"""Testes da reconstrução de rotações (rotation_edge) com uma silver sintética."""

import json
from datetime import UTC, datetime, timedelta

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from daedalus.cli.main import main
from daedalus.domain import contratos
from daedalus.ingestion import bts, silver_bts
from daedalus.temporal_graph import rotacoes

IATA_ID = {"ORD": "13930", "LAX": "12892", "SFO": "14771", "SEA": "14747", "PDX": "14057", "DEN": "11292"}


def _t(dia, hora, minuto=0):
    return datetime(2024, 1, dia, hora, minuto, tzinfo=UTC)


def _leg(fid, cauda, origem, destino, dep, arr, real_dep=None, real_arr=None, status="operated", cia="UA", late=None):
    return {
        "flight_id": fid, "source_id": "bts_reporting_carrier_on_time", "airline_id": "1", "operator_code": cia,
        "flight_number": 1, "aircraft_id": cauda, "aircraft_registration": cauda, "origin_airport_id": IATA_ID[origem],
        "origin_iata": origem, "destination_airport_id": IATA_ID[destino], "destination_iata": destino,
        "operation_date_local": dep.date(), "scheduled_dep_utc": dep, "scheduled_arr_utc": arr, "actual_dep_utc": real_dep,
        "actual_arr_utc": real_arr,
        "departure_delay_min": None if real_dep is None else (real_dep - dep).total_seconds() / 60,
        "arrival_delay_min": None if real_arr is None else (real_arr - arr).total_seconds() / 60,
        "taxi_out_min": None, "taxi_in_min": None, "status": status, "cancellation_code": None,
        "delay_cause_min": None if late is None else {**dict.fromkeys(silver_bts.CAUSAS, 0.0), "late_aircraft": late},
        "quality_flags": [],
    }  # fmt: skip


def _real(dep, arr, atraso_dep=0, atraso_arr=0):
    return {"real_dep": dep + timedelta(minutes=atraso_dep), "real_arr": arr + timedelta(minutes=atraso_arr)}


LEGS = [
    # N1: cadeia normal, margem negativa, cancelado no meio, destino incompatível e intervalo longo
    _leg("f1", "N1", "ORD", "LAX", _t(10, 10), _t(10, 14), **_real(_t(10, 10), _t(10, 14), 5, 10)),
    _leg("f2", "N1", "LAX", "SFO", _t(10, 15), _t(10, 16, 30), **_real(_t(10, 15), _t(10, 16, 30), 20, 10), late=10.0),
    _leg("f3", "N1", "SFO", "SEA", _t(10, 16, 20), _t(10, 18), **_real(_t(10, 16, 20), _t(10, 18), 30, 30)),
    _leg("f4", "N1", "SEA", "DEN", _t(10, 19), _t(10, 22), status="cancelled"),
    _leg("f5", "N1", "PDX", "SEA", _t(10, 20), _t(10, 21), **_real(_t(10, 20), _t(10, 21))),
    _leg("f6", "N1", "SEA", "PDX", _t(11, 10), _t(11, 11), **_real(_t(11, 10), _t(11, 11))),
    # N2: desviado interrompe a cadeia
    _leg("g1", "N2", "ORD", "DEN", _t(10, 10), _t(10, 13), real_dep=_t(10, 10), status="diverted"),
    _leg("g2", "N2", "DEN", "ORD", _t(10, 15), _t(10, 18), **_real(_t(10, 15), _t(10, 18))),
    # N3: sai antes de chegar (troca de aeronave não registrada)
    _leg("h1", "N3", "ORD", "DEN", _t(10, 8), _t(10, 11), **_real(_t(10, 8), _t(10, 11), 60, 60)),
    _leg("h2", "N3", "DEN", "ORD", _t(10, 11, 30), _t(10, 14), **_real(_t(10, 11, 30), _t(10, 14), 20, 20)),
    # N4: duas partidas no mesmo horário
    _leg("i1", "N4", "ORD", "DEN", _t(10, 8), _t(10, 11)),
    _leg("i2", "N4", "ORD", "SEA", _t(10, 8), _t(10, 12)),
    # N5: companhia diferente e sem horário real
    _leg("j1", "N5", "ORD", "DEN", _t(10, 8), _t(10, 11)),
    _leg("j2", "N5", "DEN", "ORD", _t(10, 12), _t(10, 15), cia="OO"),
    # sem matrícula
    _leg("k1", None, "ORD", "DEN", _t(10, 8), _t(10, 11)),
]


def _arestas(legs=LEGS):
    tabela = pa.Table.from_pylist(legs, schema=silver_bts.SCHEMA_SILVER).select(rotacoes.COLUNAS_SILVER)
    aceitas, recusas, contagens = rotacoes.reconstruir(tabela)
    return (
        {r["edge_id"]: r for r in aceitas.to_pylist()},
        {r["successor_id"]: r["motivo"] for r in recusas.to_pylist()},
        contagens,
    )


def test_arestas_aceitas_e_confianca():
    aceitas, _, _ = _arestas()
    assert set(aceitas) == {"f1->f2", "f2->f3", "j1->j2"}
    f12 = aceitas["f1->f2"]
    assert f12["confidence"] == 1.0 and f12["scheduled_ground_min"] == 60 and f12["actual_ground_min"] == 70
    assert f12["reason_codes"] == ["mesma_matricula", "destino_igual_origem"]
    assert f12["available_at"] == _t(10, 15, 20)  # partida real da etapa seguinte
    assert f12["predecessor_arrival_delay_min"] == 10 and f12["successor_late_aircraft_min"] == 10
    f23 = aceitas["f2->f3"]
    assert f23["scheduled_ground_min"] == -10 and f23["confidence"] == pytest.approx(0.8)
    assert "margem_programada_negativa" in f23["reason_codes"]
    j = aceitas["j1->j2"]
    assert j["confidence"] == pytest.approx(0.7) and j["available_at"] == _t(10, 12)
    assert {"companhia_diferente", "sem_horario_real"} <= set(j["reason_codes"])


def test_motivos_de_recusa():
    _, recusas, _ = _arestas()
    assert recusas == {
        "f5": "destino_difere_da_origem",  # cancelado f4 saiu; SEA ≠ PDX
        "f6": "intervalo_longo",
        "g2": "anterior_desviado",
        "h2": "sobreposicao_real",
        "i2": "partida_simultanea",
    }


def test_contagens():
    _, _, c = _arestas()
    assert c["etapas"] == 15 and c["etapas_canceladas"] == 1 and c["etapas_sem_matricula"] == 1
    assert c["etapas_elegiveis"] == 13 and c["pares_candidatos"] == 8 and c["arestas"] == 3
    assert c["flags"] == {"margem_programada_negativa": 1, "companhia_diferente": 1, "sem_horario_real": 1}


def test_ordem_de_entrada_nao_importa():
    assert _arestas(list(reversed(LEGS)))[:2] == _arestas()[:2]


def test_arestas_respeitam_o_contrato():
    aceitas, _, _ = _arestas()
    campos = contratos.carregar_schema("rotation_edge")["properties"]
    for r in aceitas.values():
        registro = {k: v for k, v in r.items() if k in campos}
        registro["available_at"] = registro["available_at"].strftime("%Y-%m-%dT%H:%M:%SZ")
        assert contratos.validar("rotation_edge", registro) == []


def test_vazio():
    aceitas, recusas, c = _arestas(LEGS[-1:])
    assert aceitas == {} and recusas == {} and c["arestas"] == 0


def _gravar_silver(raiz, legs_por_mes):
    pastas = bts.Pastas(raiz)
    for m, legs in legs_por_mes.items():
        destino = silver_bts.caminho_silver(pastas, m)
        destino.parent.mkdir(parents=True, exist_ok=True)
        tabela = pa.Table.from_pylist(legs, schema=silver_bts.SCHEMA_SILVER)
        pq.write_table(tabela.replace_schema_metadata({"daedalus.sha256_origem": str(m)}), destino)
    return pastas


JAN, FEV = bts.Mes(2024, 1), bts.Mes(2024, 2)


def _virada_de_mes():
    a = _leg("m1", "N9", "ORD", "LAX", _t(31, 20), _t(31, 23), **_real(_t(31, 20), _t(31, 23)))
    dep = datetime(2024, 2, 1, 1, tzinfo=UTC)
    b = _leg("m2", "N9", "LAX", "ORD", dep, dep + timedelta(hours=4), real_dep=dep, real_arr=dep + timedelta(hours=4))
    return {JAN: LEGS + [a], FEV: [b]}


def test_gerar_por_mes_resolve_a_virada_e_e_idempotente(tmp_path):
    pastas = _gravar_silver(tmp_path, _virada_de_mes())
    situacao, resumo = rotacoes.gerar([JAN, FEV], pastas)
    assert situacao == "gerado" and resumo["arestas"] == 4
    fev = pq.read_table(rotacoes.caminho_arestas(pastas, FEV))
    assert fev["edge_id"].to_pylist() == ["m1->m2"]  # aresta no mês da etapa seguinte
    assert resumo["por_mes"]["2024-01"]["recusas"]["intervalo_longo"] == 1
    assert pq.read_table(rotacoes.caminho_recusas(pastas, JAN)).num_rows == 5
    assert json.loads(rotacoes.caminho_resumo(pastas).read_text())["chave"]["versao_regras"] == rotacoes.VERSAO_REGRAS

    mtime = rotacoes.caminho_arestas(pastas, FEV).stat().st_mtime_ns
    assert rotacoes.gerar([JAN, FEV], pastas)[0] == "em_dia"
    assert rotacoes.caminho_arestas(pastas, FEV).stat().st_mtime_ns == mtime
    silver_bts.caminho_silver(pastas, FEV).unlink()
    _gravar_silver(tmp_path, {FEV: []})
    pq.write_table(
        pq.read_table(silver_bts.caminho_silver(pastas, FEV)).replace_schema_metadata({"daedalus.sha256_origem": "novo"}),
        silver_bts.caminho_silver(pastas, FEV),
    )
    assert rotacoes.gerar([JAN, FEV], pastas)[0] == "gerado"


def test_cli_rotacoes(tmp_path, capsys):
    _gravar_silver(tmp_path, _virada_de_mes())
    assert main(["rotacoes", "bts", "--inicio", "2024-01", "--fim", "2024-02", "--dados", str(tmp_path)]) == 0
    saida = capsys.readouterr().out
    assert "4 arestas aceitas, 5 recusadas" in saida and "1 canceladas, 1 sem matrícula" in saida
    assert main(["rotacoes", "bts", "--inicio", "2024-03", "--fim", "2024-03", "--dados", str(tmp_path)]) == 1
