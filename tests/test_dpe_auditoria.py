"""Testes do DPE baseline (T_min, margem, residual, métricas) e da auditoria das rotações."""

from datetime import UTC, datetime, timedelta

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from daedalus.cli.main import main
from daedalus.ingestion import bts, silver_bts
from daedalus.propagation import dpe
from daedalus.temporal_graph import auditoria, rotacoes

LIMPA = ["mesma_matricula", "destino_igual_origem"]


def _arestas(linhas):
    base = {
        "mes": 202401, "operator_code": "UA", "airport_iata": "ORD", "reason_codes": LIMPA, "scheduled_ground_min": 60.0,
        "actual_ground_min": 50.0, "predecessor_arrival_delay_min": 0.0, "successor_late_aircraft_min": None,
    }  # fmt: skip
    schema = pa.schema(
        [("mes", pa.int64()), ("operator_code", pa.string()), ("airport_iata", pa.string()),
         ("reason_codes", pa.list_(pa.string())),
         ("scheduled_ground_min", pa.float64()), ("actual_ground_min", pa.float64()),
         ("predecessor_arrival_delay_min", pa.float64()), ("successor_late_aircraft_min", pa.float64())]
    )  # fmt: skip
    return pa.Table.from_pylist([{**base, **r} for r in linhas], schema=schema)


def test_tmin_por_grupo_com_recuo():
    linhas = [{"actual_ground_min": float(30 + k)} for k in range(100)]  # UA/ORD: 30..129
    linhas += [{"airport_iata": "DEN", "actual_ground_min": 5.0}] * 3  # grupo pequeno: não calibra sozinho
    linhas += [{"actual_ground_min": 1.0, "reason_codes": [*LIMPA, "margem_programada_negativa"]}] * 50  # com alerta: fora
    linhas += [{"actual_ground_min": -10.0}] * 50  # solo negativo: fora
    tmin = dpe.calibrar_tmin(_arestas(linhas), quantil=0.05, minimo=50)
    por_nivel = {r["nivel"]: r for r in tmin.to_pylist() if r["nivel"] != "aeroporto_companhia" or r["airport_iata"] == "ORD"}
    assert por_nivel["aeroporto_companhia"]["observacoes"] == 100
    assert 33 <= por_nivel["aeroporto_companhia"]["tmin_min"] <= 36
    assert not [r for r in tmin.to_pylist() if r["airport_iata"] == "DEN"]
    assert por_nivel["companhia"]["observacoes"] == 103 and por_nivel["global"]["observacoes"] == 103


def _tmin(par=30.0, cia=40.0, global_=45.0):
    return pa.table(
        {
            "nivel": ["aeroporto_companhia", "companhia", "global"],
            "airport_iata": ["ORD", None, None],
            "operator_code": ["UA", "UA", None],
            "tmin_min": [par, cia, global_],
            "observacoes": [100, 200, 300],
        }
    )


def test_margem_e_residual():
    t = dpe.aplicar(
        _arestas(
            [
                {"scheduled_ground_min": 60.0, "predecessor_arrival_delay_min": 50.0},  # B=30 → P=20
                {"scheduled_ground_min": 20.0, "predecessor_arrival_delay_min": 50.0},  # B=-10 → P=60, herdado 50
                {"scheduled_ground_min": 60.0, "predecessor_arrival_delay_min": -5.0},  # adiantado → 0
                {"airport_iata": "DEN", "scheduled_ground_min": 60.0, "predecessor_arrival_delay_min": 50.0},  # recuo cia
                {"operator_code": "DL", "scheduled_ground_min": 60.0, "predecessor_arrival_delay_min": 50.0},  # recuo global
                {"scheduled_ground_min": 60.0, "predecessor_arrival_delay_min": None},
            ]
        ),
        _tmin(),
    ).to_pylist()
    assert [r["margem_min"] for r in t] == [30, -10, 30, 20, 15, 30]
    assert [r["residual_min"] for r in t][:5] == [20, 60, 0, 30, 35]
    assert [r["residual_herdado_min"] for r in t][:5] == [20, 50, 0, 30, 35]
    assert t[5]["residual_min"] is None
    assert [r["tmin_nivel"] for r in t][2:5] == ["aeroporto_companhia", "companhia", "global"]


def test_metricas_contra_late_aircraft():
    t = dpe.aplicar(
        _arestas(
            [
                {"predecessor_arrival_delay_min": 50.0, "successor_late_aircraft_min": 20.0},  # P=20, acerto
                {"predecessor_arrival_delay_min": 40.0, "successor_late_aircraft_min": 0.0},  # P=10, falso positivo
                {"predecessor_arrival_delay_min": 0.0, "successor_late_aircraft_min": 30.0},  # P=0, falso negativo
                {"predecessor_arrival_delay_min": 90.0},  # sem causa reportada: fora
            ]
        ),
        _tmin(),
    )
    m = dpe._metricas(t)
    assert m["arestas"] == 4 and m["elegiveis"] == 3 and m["cobertura"] == 0.75
    assert m["mae_min"] == pytest.approx((0 + 10 + 30) / 3)
    assert m["vies_min"] == pytest.approx((0 + 10 - 30) / 3)
    assert m["precisao_propagou"] == 0.5 and m["revocacao_propagou"] == 0.5


def test_teste_final_bloqueado(tmp_path):
    pastas = bts.Pastas(tmp_path)
    with pytest.raises(dpe.PeriodoBloqueado):
        dpe.gerar([bts.Mes(2024, 1)], [bts.Mes(2025, 1)], pastas)
    with pytest.raises(dpe.PeriodoBloqueado):
        dpe.gerar([bts.Mes(2025, 1)], [bts.Mes(2024, 2)], pastas)
    with pytest.raises(ValueError, match="compartilhar"):
        dpe.gerar([bts.Mes(2024, 1)], [bts.Mes(2024, 1)], pastas)


# ponta a ponta: silver sintética → rotações → auditoria e DPE
def _silver_sintetica(raiz):
    pastas = bts.Pastas(raiz)
    for mes in (1, 2):
        legs, k = [], 0
        for aviao in range(60):
            dep = datetime(2024, mes, 3, 12, tzinfo=UTC)
            atraso = float(aviao % 7) * 10
            cauda = f"N{mes}{aviao:02d}"  # aviões diferentes em cada mês: nenhuma ligação entre meses
            causa = {**dict.fromkeys(silver_bts.CAUSAS, 0.0), "late_aircraft": atraso}
            for perna in range(4):
                origem, destino = ("ORD", "DEN") if perna % 2 == 0 else ("DEN", "ORD")
                arr = dep + timedelta(hours=2)
                legs.append(
                    {
                        "flight_id": f"x{mes}-{k}", "source_id": "bts_reporting_carrier_on_time", "airline_id": "1",
                        "operator_code": "UA", "flight_number": k + 1, "aircraft_id": cauda, "aircraft_registration": cauda,
                        "origin_airport_id": origem, "origin_iata": origem, "destination_airport_id": destino,
                        "destination_iata": destino, "operation_date_local": dep.date(), "scheduled_dep_utc": dep,
                        "scheduled_arr_utc": arr, "actual_dep_utc": dep + timedelta(minutes=atraso),
                        "actual_arr_utc": arr + timedelta(minutes=atraso), "departure_delay_min": atraso,
                        "arrival_delay_min": atraso, "taxi_out_min": None, "taxi_in_min": None, "status": "operated",
                        "cancellation_code": None,
                        "delay_cause_min": causa if atraso >= 15 else None,
                        "quality_flags": [],
                    }
                )  # fmt: skip
                k += 1
                dep = arr + timedelta(minutes=45)
        m = bts.Mes(2024, mes)
        destino_pq = silver_bts.caminho_silver(pastas, m)
        destino_pq.parent.mkdir(parents=True, exist_ok=True)
        tabela = pa.Table.from_pylist(legs, schema=silver_bts.SCHEMA_SILVER)
        pq.write_table(tabela.replace_schema_metadata({"daedalus.sha256_origem": str(m)}), destino_pq)
    rotacoes.gerar([bts.Mes(2024, 1), bts.Mes(2024, 2)], pastas)
    return pastas


def test_auditoria_e_dpe_ponta_a_ponta(tmp_path, capsys):
    pastas = _silver_sintetica(tmp_path)
    md = auditoria.gerar([bts.Mes(2024, 1), bts.Mes(2024, 2)], pastas).read_text(encoding="utf-8")
    assert "360 pares candidatos · 360 arestas aceitas (100.0%)" in md
    assert "| 2024-01 | 180 | 100.0% |" in md and "| UA | 360 |" in md
    assert (tmp_path / "reports/bts/rotacoes/auditoria_por_airport_iata.csv").exists()

    args = ["dpe", "bts", "--calibracao", "2024-01", "--avaliacao", "2024-02", "--dados", str(tmp_path)]
    assert main(args) == 0
    assert "comparacao.md" in capsys.readouterr().out
    md = (tmp_path / "reports/bts/dpe/comparacao.md").read_text(encoding="utf-8")
    assert "## Por companhia" in md and "| UA | 180 |" in md
    # solo real 45 − atraso + atraso = 45 em todos; T_min = 45; margem 0; P = atraso anterior = LateAircraftDelay
    assert "| Todas | 180 | 126 (70.0%) | 0.0 | 0.0 | 1.00 |" in md

    assert main(["auditoria", "bts", "--inicio", "2024-01", "--fim", "2024-02", "--dados", str(tmp_path)]) == 0
    assert main(["dpe", "bts", "--calibracao", "2024-01", "--avaliacao", "2025-01", "--dados", str(tmp_path)]) == 1
    assert "teste final" in capsys.readouterr().err
