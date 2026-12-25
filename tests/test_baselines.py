"""Testes dos baselines E01–E02: modelos, métricas, bootstrap em blocos e execução de ponta a ponta com dados artificiais."""

import json
import shutil
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from daedalus.evaluation import baselines_partida, metricas, particoes
from daedalus.ingestion.bts import Pastas
from daedalus.machine_learning import baselines
from daedalus.machine_learning.features import CATEGORICAS, caminho_features, colunas_de_entrada

CONFIG = Path(__file__).parents[1] / "configs" / "experiments" / "e01-e02.toml"


def _tabela(n, semente=0, inicio=date(2023, 1, 1), dias=28):
    """Atraso com parte por companhia, parte linear e parte não linear (só árvores a aprendem)."""
    rng = np.random.default_rng(semente)
    cols = {c: pa.array(rng.normal(size=n).astype(np.float32)) for c in colunas_de_entrada() if c not in CATEGORICAS}
    cia, hora = rng.integers(0, 3, n), rng.integers(6, 22, n)
    a, b = cols["part_origem_atraso_medio"].to_numpy(), cols["hist_cia_atraso_medio"].to_numpy()
    y = np.array([0, 5, 15])[cia] + 8 * a + 12 * (a * b > 0) + rng.laplace(scale=3, size=n)
    cols["part_origem_atraso_medio"] = pa.array(np.where(rng.random(n) < 0.1, np.nan, a).astype(np.float32), from_pandas=True)
    datas = [inicio + timedelta(days=int(d)) for d in rng.integers(0, dias, n)]
    contexto = {
        "flight_id": [f"v{semente}-{k}" for k in range(n)],
        "origin_iata": pa.array(np.array(["ORD", "DEN"])[rng.integers(0, 2, n)]),
        "data_local": pa.array(datas, pa.date32()),
        "atraso_partida_min": pa.array(y.astype(np.float32)),
        "operator_code": pa.array(np.array(["AA", "UA", "WN"])[cia]),
        "prog_hora_local": pa.array(hora.astype(np.int8)),
        "prog_dia_semana": pa.array(rng.integers(0, 7, n).astype(np.int8)),
        "prog_mes": pa.array([d.month for d in datas], pa.int8()),
    }
    return pa.table(contexto | cols)


def test_mediana_por_grupo_com_recuo():
    t = pa.table(
        {
            "operator_code": ["AA"] * 6 + ["UA"],
            "origin_iata": ["ORD"] * 4 + ["DEN"] * 2 + ["ORD"],
            "prog_hora_local": pa.array([8, 8, 8, 8, 8, 9, 8], pa.int8()),
            "atraso_partida_min": pa.array([0, 10, 20, 90, 200, 300, -4], pa.float32()),
        }
    )
    m = baselines.MedianaHistorica(minimo_observacoes=2).treinar(t)
    novo = pa.table(
        {
            "operator_code": ["AA", "AA", "AA", "XX"],
            "origin_iata": ["ORD", "DEN", "DEN", "ORD"],
            "prog_hora_local": pa.array([8, 8, 9, 8], pa.int8()),
        }
    )
    atraso, prob = m.prever(novo)
    assert atraso.tolist() == [15, 20, 55, 20]  # grupo, companhia-hora, companhia, global
    assert prob[0] == 0.5 and prob[3] == pytest.approx(4 / 7)


def test_regressao_acha_a_mediana_e_nao_a_media():
    t = _tabela(20_000)
    y = baselines.alvo(t)
    y = np.where(np.random.default_rng(1).random(len(y)) < 0.05, y + 1000, y)  # extremos puxariam a média em 50 min
    t = t.set_column(t.schema.get_field_index("atraso_partida_min"), "atraso_partida_min", pa.array(y.astype(np.float32)))
    atraso, prob = baselines.Regressao().treinar(t).prever(t)
    assert abs(np.mean(y > atraso) - 0.5) < 0.02
    assert prob.mean() == pytest.approx(np.mean(y >= 15), abs=0.01)  # logística com intercepto: média calibrada


def test_companhia_nova_nao_quebra_a_previsao():
    r = baselines.Regressao().treinar(_tabela(3000))
    t = _tabela(10, semente=3)
    t = t.set_column(t.schema.get_field_index("operator_code"), "operator_code", pa.array(["ZZ"] * 10))
    assert np.isfinite(r.prever(t)[0]).all()


def test_pr_auc():
    rotulo, escore = np.array([1, 0, 1, 0]), np.array([0.9, 0.8, 0.7, 0.1])
    assert metricas.pr_auc(rotulo, escore) == pytest.approx(0.5 * 1 + 0.5 * 2 / 3)
    assert metricas.pr_auc(rotulo, np.zeros(4)) == 0.5  # tudo empatado: precisão igual à prevalência
    with pytest.raises(ValueError, match="positivo"):
        metricas.pr_auc(np.zeros(4), escore)


def test_bootstrap_reamostra_blocos_inteiros():
    rng = np.random.default_rng(0)
    bloco = np.repeat(np.arange(20), 500)
    y = rng.normal(size=10_000) + rng.normal(scale=2, size=20)[bloco]  # erro comum a cada semana
    pesos = metricas.pesos_bootstrap(20, 1000, 1)
    assert (pesos.sum(axis=1) == 20).all()
    mae = metricas.mae_reamostrado(y, np.zeros(10_000), bloco, pesos)
    baixo, alto = metricas.intervalo(mae)
    assert baixo < np.mean(np.abs(y)) < alto
    por_voo = metricas.mae_reamostrado(y, np.zeros(10_000), np.arange(10_000), metricas.pesos_bootstrap(10_000, 200, 1))
    assert alto - baixo > 3 * np.subtract(*metricas.intervalo(por_voo)[::-1])  # ignorar o bloco daria um IC estreito demais
    rotulo, escore = (y > 1).astype(int), y + rng.normal(size=10_000)
    um = metricas.pr_auc_reamostrada(rotulo, escore, bloco, np.ones((1, 20), int))
    assert um[0] == pytest.approx(metricas.pr_auc(rotulo, escore), abs=0.002)


def test_configuracao_recusa_erros(tmp_path):
    baselines_partida.carregar_config(CONFIG)
    for de, para in (
        ("semente = 42", "sementes = 42"),
        ("[30, 60, 120, 180]", "[45]"),
        ('"todos"]', '"2025"]'),
        ('"2023-07"', '"2024-07"'),
        ("eta = 0.1", ""),
    ):
        ruim = tmp_path / "ruim.toml"
        ruim.write_text(CONFIG.read_text(encoding="utf-8").replace(de, para), encoding="utf-8")
        with pytest.raises(ValueError):
            baselines_partida.carregar_config(ruim)


def test_ponta_a_ponta(tmp_path, monkeypatch):
    pytest.importorskip("xgboost")
    pastas = Pastas(tmp_path / "data")
    for k, m in enumerate(particoes.meses_treino(True) + particoes.meses_validacao()):
        destino = caminho_features(pastas, m, 60)
        destino.parent.mkdir(parents=True)
        pq.write_table(_tabela(400, semente=k, inicio=date(m.ano, m.mes, 1)), destino)
    # Um arquivo de 2025 no disco não pode ser lido nem mudar nada.
    proibido = tmp_path / "data/gold/features_partida/fonte=bts/horizonte=060/ano=2025/mes=01/parte.parquet"
    proibido.parent.mkdir(parents=True)
    proibido.write_bytes(b"nao leia")
    monkeypatch.setattr(baselines_partida, "_commit", lambda: "a" * 40)
    config = tmp_path / "c.toml"
    texto = CONFIG.read_text(encoding="utf-8").replace("[30, 60, 120, 180]", "[60]").replace("= 1000", "= 40")
    config.write_text(texto.replace("min_child_weight = 50", "min_child_weight = 5"), encoding="utf-8")
    md = baselines_partida.executar(config, pastas, avisar=lambda _: None)
    r = json.loads((md.parent / "metricas.json").read_text(encoding="utf-8"))
    mae = {(x["treino"], x["modelo"]): x["mae_min"] for x in r["resultados"]}
    for treino in ("sem_pandemia", "todos"):
        assert mae[treino, "xgboost"] < mae[treino, "regressao"] < mae[treino, "mediana"]
        c = r["por_horizonte"]["60"][treino]["comparacoes"]["E02"]
        assert c["mae_ic95"][0] < c["mae_diferenca"] < c["mae_ic95"][1] < 0
    assert {x["voos_treino"] for x in r["resultados"]} == {38 * 400, 60 * 400}
    execucao = json.loads((md.parent / "execucao.json").read_text(encoding="utf-8"))
    assert execucao["status"] == "finished" and len(execucao["artifacts"]) == 3
    assert "| 60 min | 4.800 |" in md.read_text(encoding="utf-8")

    shutil.rmtree(caminho_features(pastas, particoes.VALIDACAO[1], 60).parent)
    with pytest.raises(FileNotFoundError, match="features bts"):
        baselines_partida.executar(config, pastas, avisar=lambda _: None)
