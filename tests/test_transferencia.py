"""Transferência EUA–Brasil (E11): leitura doméstica da ANAC, modelos ajustados, DPE observado e o experimento inteiro."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from daedalus.evaluation import metricas, particoes
from daedalus.evaluation import transferencia as tr
from daedalus.ingestion import etapas, silver_bts
from daedalus.ingestion.bts import Mes, Pastas, meses
from daedalus.machine_learning import features as ft
from daedalus.machine_learning import features_grafo
from daedalus.temporal_graph import malha as mg

RAIZ = Path(__file__).resolve().parent.parent
CONFIG = RAIZ / "configs/experiments/e11.toml"
AEROPORTOS = {"bts": (("ORD", "ORD"), ("DEN", "DEN")), "anac": (("SBGR", "GRU"), ("SBEG", None))}
COMPANHIAS = {"bts": ("AA", "UA"), "anac": ("GLO", "PAM")}


def _mes(m: Mes, fonte: str, rng) -> pa.Table:
    """Duas aeronaves por companhia em ida e volta; o atraso passa quase inteiro ao voo seguinte."""
    linhas = []
    for dia in range(1, 29, 3):
        for aviao in range(4):
            dep = datetime(m.ano, m.mes, dia, 13 + aviao % 2, 5 * aviao, tzinfo=UTC)
            atraso, (o, d) = 0, AEROPORTOS[fonte]
            for k in range(5):
                atraso = max(0, atraso - 5) + int(rng.exponential(60) if rng.random() < 0.25 else 0)
                arr, cia = dep + timedelta(minutes=120), COMPANHIAS[fonte][aviao // 2]
                linhas.append(
                    {
                        "flight_id": f"{m}-{dia}-{aviao}-{k}", "source_id": fonte, "airline_id": cia, "operator_code": cia,
                        "flight_number": 10 * aviao + k, "aircraft_registration": f"N{aviao}",
                        "origin_airport_id": o[0], "destination_airport_id": d[0], "origin_iata": o[1],
                        "destination_iata": d[1], "operation_date_local": date(m.ano, m.mes, dia), "status": "operated",
                        "scheduled_dep_utc": dep, "scheduled_arr_utc": arr,
                        "actual_dep_utc": dep + timedelta(minutes=atraso), "actual_arr_utc": arr + timedelta(minutes=atraso),
                        "departure_delay_min": atraso, "arrival_delay_min": atraso,
                    }
                )  # fmt: skip
                o, d, dep = d, o, arr + timedelta(minutes=35)
    return pa.Table.from_pylist(linhas, schema=silver_bts.SCHEMA_SILVER)


def _gravar(pastas: Pastas, m: Mes, t: pa.Table) -> None:
    destino = silver_bts.caminho_silver(pastas, m)
    destino.parent.mkdir(parents=True)
    pq.write_table(t, destino)


@pytest.fixture(scope="module")
def pastas(tmp_path_factory) -> Pastas:
    raiz, rng = tmp_path_factory.mktemp("e11") / "data", np.random.default_rng(0)
    todos = meses(Mes(2022, 4), particoes.VALIDACAO[1])
    for fonte in ("bts", "anac"):
        p = Pastas(raiz, fonte)
        for m in todos:
            _gravar(p, m, _mes(m, fonte, rng))
        for m in todos[1:]:
            ft.gerar_mes(m, p, 1.0)
        mg.gerar(todos, p)
    return Pastas(raiz)


def test_anac_so_domesticos_com_icao(tmp_path):
    m, p = Mes(2022, 4), Pastas(tmp_path, "anac")
    t = _mes(m, "anac", np.random.default_rng(0))
    destino = t["destination_airport_id"].to_pylist()
    destino[0] = "SAEZ"  # Buenos Aires
    _gravar(p, m, t.set_column(t.schema.get_field_index("destination_airport_id"), "destination_airport_id", pa.array(destino)))
    lida = etapas.ler(p, m, ["flight_id", "origin_iata", "destination_iata"])
    assert lida.num_rows == t.num_rows - 1 and lida.column_names == ["flight_id", "origin_iata", "destination_iata"]
    assert set(lida["origin_iata"].to_pylist()) == {"SBGR", "SBEG"}
    # O nome da zona de Manaus muda com a versão do airportsdata; o que importa é a hora.
    assert datetime(2022, 4, 10, tzinfo=ZoneInfo(etapas.fuso("SBEG"))).utcoffset() == timedelta(hours=-4)
    assert etapas.fuso("DEN") == "America/Denver"


def test_sem_vazamento_na_anac(pastas):
    p = Pastas(pastas.raiz, "anac")
    assert ft.conferir_mes(Mes(2022, 6), p) > 0
    assert features_grafo.conferir_meses(meses(Mes(2022, 4), Mes(2022, 6)), p) > 0


def test_voo_da_virada_do_mes_esta_no_arquivo_anterior(pastas):
    p = Pastas(pastas.raiz, "anac")
    resumo = mg.carregar(p)[1]
    abr, mai = (etapas.ler(p, Mes(2022, k), ["flight_id"])["flight_id"] for k in (4, 5))
    ids = pa.chunked_array([abr.combine_chunks().slice(len(abr) - 1), mai.combine_chunks().slice(0, 1)])
    assert mg.linhas_de(ids, Mes(2022, 5), p, resumo).tolist() == [len(abr) - 1, len(abr)]


def test_roc_auc():
    rotulo, escore = np.array([True, False, True, False]), np.array([0.9, 0.5, 0.5, 0.1])
    assert metricas.roc_auc(rotulo, escore) == pytest.approx(0.875)  # um empate vale meio


def test_janela_usa_so_o_fim_do_treino():
    dias = [date(2023, 10, 31), *(date(2023, 12, d) for d in range(1, 32))]
    t, parada, extra = tr._ultimos_meses(pa.table({"data_local": dias}), np.arange(32), 1)
    assert t.num_rows == 31 and extra[0] == 1 and parada.sum() == 7 and parada[-7:].all()


def test_configuracao_recusa_erros(tmp_path):
    tr.carregar_config(CONFIG)
    for de, para in (("sementes =", "semente ="), ('"2023-07"', '"2022-05"'), ('"2023-07"', '"2024-01"'), ("[1, 3, 6]", "[20]")):
        ruim = tmp_path / "ruim.toml"
        ruim.write_text(CONFIG.read_text(encoding="utf-8").replace(de, para), encoding="utf-8")
        with pytest.raises(ValueError):
            tr.carregar_config(ruim)


def test_ajuste_do_xgboost_mantem_as_arvores_americanas(pastas):
    pytest.importorskip("xgboost")
    from daedalus.machine_learning.baselines import XGBoost

    t = tr.sem_companhia(pq.read_table(ft.caminho_features(Pastas(pastas.raiz, "anac"), Mes(2023, 5), 60), partitioning=None))
    parada = np.arange(t.num_rows) > 150
    opcoes = {"rodadas_maximas": 5, "paciencia": 2, "semente": 1, "max_depth": 2, "min_child_weight": 1}
    base = XGBoost(**opcoes).treinar(t, parada)
    ajustado = XGBoost(**opcoes).treinar(t, parada, base=base)
    for nome in ("atraso", "prob"):
        assert ajustado.modelos[nome].num_boosted_rounds() == base.rodadas[nome] + ajustado.rodadas[nome]
        assert ajustado.rodadas[nome] >= 1
        assert ajustado.modelos[nome].get_dump()[: base.rodadas[nome]] == base.modelos[nome].get_dump()


def test_ponta_a_ponta_e_retomada(pastas, tmp_path, monkeypatch):
    pytest.importorskip("xgboost")
    pytest.importorskip("torch")
    texto = CONFIG.read_text(encoding="utf-8")
    for de, para in (
        ("[30, 120, 180]", "[30]"), ("[42, 43, 44]", "[42, 43]"), ("= 1000", "= 20"), ("[1, 3, 6]", "[3]"),
        ("min_child_weight = 50", "min_child_weight = 5"), ("oculta = 64", "oculta = 8"), ("epocas = 4", "epocas = 2"),
        ("lote = 4096", "lote = 256"), ("= 2000", "= 200"), ("[4, 8, 16]", "[1, 2]"), ("[1e-2, 3e-3, 1e-3]", "[1e-2, 1e-3]"),
    ):  # fmt: skip
        assert de in texto, de
        texto = texto.replace(de, para)
    config = tmp_path / "c.toml"
    config.write_text(texto, encoding="utf-8")
    monkeypatch.setattr(tr, "_commit", lambda: "a" * 40)
    original, feitos = tr.Treinador.prever, []

    def prever(self, modelo, semente, onde):
        if len(feitos) == 9:
            feitos.append("queda")
            raise KeyboardInterrupt
        feitos.append((self.h, modelo, semente, onde))
        return original(self, modelo, semente, onde)

    monkeypatch.setattr(tr.Treinador, "prever", prever)
    with pytest.raises(KeyboardInterrupt):
        tr.executar(config, pastas, avisar=lambda _: None)
    md = tr.executar(config, pastas, avisar=lambda _: None)
    feitos.remove("queda")
    assert len(feitos) == len(set(feitos)), "uma previsão pronta foi refeita"

    r = json.loads((md.parent / "metricas.json").read_text(encoding="utf-8"))
    principal, outro = r["por_horizonte"]["60"], r["por_horizonte"]["30"]
    no_brasil = {x["modelo"]: x for x in principal["resultados"] if x["avaliado_em"] == "brasil"}
    assert set(no_brasil) == set(tr.modelos_do_horizonte(True, [3])) and len(no_brasil["gat:eua"]["mae_por_semente"]) == 2
    assert {x["modelo"] for x in outro["resultados"]} == {"mediana:eua", *tr.modelos_do_horizonte(False, [])}
    # PAM tem cobertura baixa de matrícula: some dos alvos brasileiros, que são metade dos americanos.
    assert principal["paises"]["brasil"]["voos_validacao"] * 2 == principal["paises"]["eua"]["voos_validacao"]
    perguntas = {(c["de"], c["para"]) for c in principal["comparacoes"]}
    assert {
        (tr.PISO, "gat:eua"),
        ("gat:brasil", "gat:ajustada"),
        ("xgboost_grafo:brasil:3", "xgboost_grafo:ajustada:3"),
    } <= perguntas
    # O atraso só vem da etapa anterior, com 5 min de folga: o DPE precisa superar as duas suposições extremas.
    for caso in r["dpe"].values():
        assert caso["mae_min"]["dpe"] < caso["mae_min"]["nada_passa"]
    assert r["dpe"]["brasil"]["tmin_global_min"] == pytest.approx(30, abs=1)
    texto = md.read_text(encoding="utf-8")
    assert "treino nos EUA" in texto and "só os últimos 3 meses" in texto
    execucao = json.loads((md.parent / "execucao.json").read_text(encoding="utf-8"))
    assert execucao["status"] == "finished" and not (pastas.raiz / "tmp" / execucao["run_id"]).exists()
