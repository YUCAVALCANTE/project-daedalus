"""Experimento E03–E08 de ponta a ponta, numa malha artificial pequena, e a configuração."""

import json
import shutil
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from daedalus.evaluation import comparacao_grafo as cg
from daedalus.evaluation import metricas, particoes
from daedalus.ingestion import silver_bts
from daedalus.ingestion.bts import Mes, Pastas, meses
from daedalus.machine_learning import features as ft
from daedalus.temporal_graph import malha as mg

RAIZ = Path(__file__).resolve().parent.parent
CONFIG = RAIZ / "configs/experiments/e03-e08.toml"


def _mes(m: Mes, rng) -> pa.Table:
    """Duas aeronaves por companhia em ida e volta; o atraso passa quase inteiro ao voo seguinte."""
    linhas = []
    for dia in range(1, 29, 3):
        for aviao in range(4):
            dep = datetime(m.ano, m.mes, dia, 13 + aviao % 2, 5 * aviao, tzinfo=UTC)
            atraso, o, d = 0, "ORD", "DEN"
            for k in range(5):
                atraso = max(0, atraso - 5) + int(rng.exponential(60) if rng.random() < 0.2 else 0)
                arr = dep + timedelta(minutes=120)
                linhas.append(
                    {
                        "flight_id": f"{m}-{dia}-{aviao}-{k}", "source_id": "bts", "airline_id": "1",
                        "operator_code": "AA" if aviao < 2 else "UA", "flight_number": 10 * aviao + k,
                        "aircraft_registration": f"N{aviao}", "origin_airport_id": o, "destination_airport_id": d,
                        "origin_iata": o, "destination_iata": d, "operation_date_local": date(m.ano, m.mes, dia),
                        "scheduled_dep_utc": dep, "scheduled_arr_utc": arr, "status": "operated",
                        "actual_dep_utc": dep + timedelta(minutes=atraso), "actual_arr_utc": arr + timedelta(minutes=atraso),
                    }
                )  # fmt: skip
                o, d, dep = d, o, arr + timedelta(minutes=35)
    return pa.Table.from_pylist(linhas, schema=silver_bts.SCHEMA_SILVER)


def _dados(raiz: Path) -> Pastas:
    pastas, rng = Pastas(raiz), np.random.default_rng(0)
    todos = meses(Mes(2018, 12), particoes.VALIDACAO[1])
    for m in todos:
        destino = silver_bts.caminho_silver(pastas, m)
        destino.parent.mkdir(parents=True)
        pq.write_table(_mes(m, rng), destino)
    for m in todos[1:]:
        ft.gerar_mes(m, pastas, 1.0)
    mg.gerar(todos, pastas)
    return pastas


def _config(tmp_path: Path) -> Path:
    texto = CONFIG.read_text(encoding="utf-8")
    for de, para in (
        ("[30, 120, 180]", "[30]"), ("[42, 43, 44]", "[42, 43]"), ("= 1000", "= 30"),
        ("min_child_weight = 50", "min_child_weight = 5"),
        ("oculta = 64", "oculta = 8"), ("epocas = 4", "epocas = 2"), ("lote = 4096", "lote = 256"), ("= 2000", "= 200"),
    ):  # fmt: skip
        assert de in texto, de
        texto = texto.replace(de, para)
    caminho = tmp_path / "c.toml"
    caminho.write_text(texto, encoding="utf-8")
    return caminho


def test_ponta_a_ponta_e_retomada(tmp_path, monkeypatch):
    pytest.importorskip("xgboost")
    pytest.importorskip("torch")
    pastas, config = _dados(tmp_path / "data"), _config(tmp_path)
    monkeypatch.setattr(cg, "_commit", lambda: "a" * 40)
    # Interrompe no meio: o que já foi treinado precisa ser reaproveitado.
    original, treinados = cg._rede, []

    def rede(modelo, semente, d, config, selecao=False):
        if len(treinados) == 6:
            treinados.append("queda")
            raise KeyboardInterrupt
        treinados.append((d.h, modelo, semente, selecao))
        return original(modelo, semente, d, config, selecao)

    monkeypatch.setattr(cg, "_rede", rede)
    with pytest.raises(KeyboardInterrupt):
        cg.executar(config, pastas, avisar=lambda _: None)
    md = cg.executar(config, pastas, avisar=lambda _: None)
    treinados.remove("queda")
    assert len(treinados) == len(set(treinados)), "um modelo pronto foi treinado de novo"
    assert len(list(md.parent.parent.glob("e03-e08-*"))) == 1

    r = json.loads((md.parent / "metricas.json").read_text(encoding="utf-8"))
    principal, outro = r["por_horizonte"]["60"], r["por_horizonte"]["30"]
    assert r["selecao"]["representante"] in cg.CANDIDATAS
    por_nome = {x["modelo"]: x for x in principal["resultados"]}
    assert set(cg.ARVORES) | {"mlp", "lstm", "gcn", "graphsage", "gat", "temporal"} <= set(por_nome)
    assert len(por_nome["gat"]["mae_por_semente"]) == 2 and len(outro["resultados"]) == 4
    # Aqui o atraso só vem da aeronave anterior, então a rotação precisa ajudar.
    assert por_nome["xgboost_grafo"]["mae_min"] < por_nome["xgboost"]["mae_min"]
    assert principal["rotacao_inferida"]["acerto"] > 0.95
    texto = md.read_text(encoding="utf-8")
    assert "GAT temporal" in texto and "rotação observada (teto)" in texto
    execucao = json.loads((md.parent / "execucao.json").read_text(encoding="utf-8"))
    assert execucao["status"] == "finished" and not (pastas.raiz / "tmp" / execucao["run_id"]).exists()

    shutil.rmtree(mg.caminho_malha(pastas))
    with pytest.raises(FileNotFoundError, match="malha bts"):
        cg.executar(config, pastas, avisar=lambda _: None)


def test_configuracao_recusa_erros(tmp_path):
    cg.carregar_config(CONFIG)
    for de, para in (
        ("sementes =", "semente ="),
        ("[30, 120, 180]", "[60]"),
        ("[42, 43, 44]", "[]"),
        ('"2023-07"', '"2024-01"'),
        ("epocas = 4", "epocass = 4"),
    ):
        ruim = tmp_path / "ruim.toml"
        ruim.write_text(CONFIG.read_text(encoding="utf-8").replace(de, para), encoding="utf-8")
        with pytest.raises(ValueError):
            cg.carregar_config(ruim)


def test_metricas_dos_quantis():
    y, q = np.array([0.0, 10.0]), np.array([[-5.0, 0.0, 5.0], [-5.0, 0.0, 5.0]])
    r = metricas.dos_quantis(y, q)
    assert (r["cobertura"], r["largura_min"]) == (0.5, 10.0)
    assert r["pinball_min"] == pytest.approx(np.mean([0.5, 0, 0.5, 1.5, 5, 4.5]))
