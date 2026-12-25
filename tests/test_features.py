"""Testes da divisão temporal e das features point-in-time: vazamento, janelas contra força bruta e contagens."""

from datetime import UTC, date, datetime, timedelta

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest

from daedalus.cli.main import main
from daedalus.evaluation import particoes
from daedalus.ingestion import bts, silver_bts
from daedalus.machine_learning import features as ft

EPOCA = datetime(1970, 1, 1, tzinfo=UTC)


# divisão temporal
def test_divisao_do_protocolo():
    assert particoes.particao(bts.Mes(2019, 1)) == "treino" and particoes.particao(bts.Mes(2023, 12)) == "treino"
    assert particoes.particao(bts.Mes(2024, 1)) == "validacao" and particoes.particao(bts.Mes(2024, 12)) == "validacao"
    with pytest.raises(particoes.PeriodoBloqueado):
        particoes.particao(bts.Mes(2025, 1))
    with pytest.raises(ValueError, match="fora da divisão"):
        particoes.particao(bts.Mes(2018, 12))


def test_treino_vem_antes_da_validacao_e_separa_a_pandemia():
    todos, principal = particoes.meses_treino(True), particoes.meses_treino(False)
    assert len(todos) == 60 and len(principal) == 60 - 22 and len(particoes.meses_validacao()) == 12
    assert max(map(str, todos)) < min(map(str, particoes.meses_validacao()))
    assert bts.Mes(2020, 2) in principal and bts.Mes(2020, 3) not in principal and bts.Mes(2022, 1) in principal


# silver sintética: malha aleatória em dois meses, com cancelados, atrasos, adiantados e voos sem chegada
def _silver(n=1500, semente=1, meses=((2023, 12), (2024, 1))):
    rng = np.random.default_rng(semente)
    aeroportos, cias, linhas = ["ORD", "DEN", "LAX", "JFK"], ["AA", "UA", "WN"], []
    for ano, mes in meses:
        for k in range(n):
            o, d = rng.choice(4, 2, replace=False)
            dia = date(ano, mes, int(rng.integers(1, 29)))
            dep = datetime(ano, mes, dia.day, 12, tzinfo=UTC) + timedelta(minutes=int(rng.integers(0, 900)))
            arr = dep + timedelta(minutes=int(rng.integers(60, 300)))
            atraso = int(rng.choice([-40, -5, 0, 3, 20, 90, 400]))
            cancelado = rng.random() < 0.05
            linhas.append(
                {
                    "flight_id": f"x{ano}{mes}-{k}", "operator_code": str(rng.choice(cias)), "origin_iata": aeroportos[o],
                    "destination_iata": aeroportos[d], "operation_date_local": dia, "scheduled_dep_utc": dep,
                    "scheduled_arr_utc": arr, "actual_dep_utc": None if cancelado else dep + timedelta(minutes=atraso),
                    "actual_arr_utc": None if cancelado or rng.random() < 0.03 else arr + timedelta(minutes=atraso - 5),
                    "source_id": "bts", "airline_id": "1", "status": "cancelled" if cancelado else "operated",
                }
            )  # fmt: skip
    return pa.Table.from_pylist(linhas, schema=silver_bts.SCHEMA_SILVER)


def test_nenhuma_feature_muda_quando_o_futuro_e_adulterado():
    silver = _silver()
    t0 = int((datetime(2024, 1, 5, tzinfo=UTC) - EPOCA).total_seconds() // 60)
    assert ft.conferir_vazamento(silver, [t0 + 1440 * d + 977 for d in range(0, 20, 2)]) > 1000


def test_a_conferencia_detecta_um_vazamento(monkeypatch):
    # Evento "disponível" antes de ser noticiado: a mesma conferência precisa reprovar.
    original = ft.Eventos.__init__

    def adiantado(self, chave, instante, valores=None):
        original(self, chave, instante - (30 if valores and "atraso" in valores else 0), valores)

    monkeypatch.setattr(ft.Eventos, "__init__", adiantado)
    t0 = int((datetime(2024, 1, 5, tzinfo=UTC) - EPOCA).total_seconds() // 60)
    with pytest.raises(AssertionError, match="vazamento temporal"):
        ft.conferir_vazamento(_silver(), [t0 + 1440 * d + 977 for d in range(10)])


def test_janelas_iguais_a_forca_bruta():
    silver, h = _silver(400), 60
    calc = ft.Calculadora(silver)
    linhas = np.arange(400, 800, 7)
    f = calc.calcular(h, linhas)
    voos = silver.to_pylist()

    def dentro(instante, corte, tamanho):
        return instante is not None and corte - timedelta(minutes=tamanho) < instante <= corte

    lat = timedelta(minutes=ft.LATENCIA_MIN)
    for i, k in enumerate(linhas):
        v = voos[k]
        corte = v["scheduled_dep_utc"] - timedelta(minutes=h)
        part = [w for w in voos if w["actual_dep_utc"] and dentro(w["actual_dep_utc"] + lat, corte, 180)]
        cia = [w for w in part if w["operator_code"] == v["operator_code"]]
        assert f["part_cia_n"][i] == len(cia)
        if cia:
            atrasos = [(w["actual_dep_utc"] - w["scheduled_dep_utc"]).total_seconds() / 60 for w in cia]
            assert f["part_cia_atraso_medio"][i] == pytest.approx(np.mean(np.clip(atrasos, -30, 180)))
            assert f["part_cia_fracao_15"][i] == pytest.approx(np.mean([a >= 15 for a in atrasos]))
        else:
            assert np.isnan(f["part_cia_atraso_medio"][i])
        vindo = [w for w in cia if w["destination_iata"] == v["origin_iata"]]
        assert f["vindo_origem_cia_n"][i] == len(vindo)
        chegadas = [w for w in voos if w["actual_arr_utc"] and dentro(w["actual_arr_utc"] + lat, corte, 180)]
        assert f["cheg_origem_n"][i] == sum(w["destination_iata"] == v["origin_iata"] for w in chegadas)
        espera = [
            (corte - w["scheduled_dep_utc"]).total_seconds() / 60
            for w in voos
            if w["origin_iata"] == v["origin_iata"]
            and dentro(w["scheduled_dep_utc"], corte, 180)
            and not (w["actual_dep_utc"] and w["actual_dep_utc"] + lat <= corte)
        ]
        assert f["espera_origem_n"][i] == len(espera)
        if espera:
            assert f["espera_origem_min_medio"][i] == pytest.approx(np.mean(espera))
        proximos = [abs((w["scheduled_dep_utc"] - v["scheduled_dep_utc"]).total_seconds()) / 60 for w in voos
                    if w["origin_iata"] == v["origin_iata"]]  # fmt: skip
        assert abs(f["prog_partidas_origem"][i] - sum(p < 30 for p in proximos)) <= sum(p == 30 for p in proximos)


def test_entradas_sem_colunas_proibidas():
    nomes = ft.colunas_de_entrada()
    assert len(nomes) == len(set(nomes))
    assert not set(nomes) & set(ft.CONTEXTO)
    proibidas = ("aircraft", "registration", "actual", "cause", "cancel", "status", "late", "atraso_partida")
    assert not [n for n in nomes if any(p in n for p in proibidas)]


def test_montar_conta_quem_ficou_fora_e_amostra_sempre_igual():
    silver, m = _silver(), bts.Mes(2024, 1)
    tabelas, c = ft.montar(silver, m)
    assert c["etapas"] == 1500 and 0 < c["sem_partida_real"] < 150
    # atraso de −40 min: em 30 min já partiu; em 60 min ainda não
    ja = c["por_horizonte"]["30"]["ja_partiu_no_corte"]
    assert ja == pc.sum(pc.equal(tabelas[60]["atraso_partida_min"], -40)).as_py() > 0
    assert c["por_horizonte"]["60"]["ja_partiu_no_corte"] == 0
    assert c["por_horizonte"]["30"]["elegiveis"] + ja + c["sem_partida_real"] == 1500
    assert tabelas[60].column_names == [n for n in tabelas[60].column_names if n in ft.CONTEXTO] + ft.colunas_de_entrada()
    assert set(pc.unique(pc.month(tabelas[60]["data_local"])).to_pylist()) == {1}

    parte, _ = ft.montar(silver, m, fracao=0.3)
    ids = {h: set(t["flight_id"].to_pylist()) for h, t in parte.items()}
    assert 300 < len(ids[60]) < 600 and ids[30] <= ids[60] == ids[180]
    linha = tabelas[60].filter(pc.is_in(tabelas[60]["flight_id"], pa.array(sorted(ids[60]))))
    assert linha.equals(parte[60])  # a amostra não muda o valor das features


def test_hora_local_da_origem():
    silver = _silver(50)
    horas = ft._hora_local(silver)
    zonas = {"ORD": -6, "DEN": -7, "LAX": -8, "JFK": -5}
    esperado = [(v["scheduled_dep_utc"] + timedelta(hours=zonas[v["origin_iata"]])).hour for v in silver.to_pylist()]
    assert horas.tolist() == esperado


def test_comando_features(tmp_path, capsys):
    pastas, silver = bts.Pastas(tmp_path), _silver()
    for m in (bts.Mes(2023, 12), bts.Mes(2024, 1)):
        destino = silver_bts.caminho_silver(pastas, m)
        destino.parent.mkdir(parents=True)
        parte = silver.filter(pc.equal(pc.month(silver["operation_date_local"]), m.mes))
        pq.write_table(parte.replace_schema_metadata({"daedalus.sha256_origem": str(m)}), destino)
    args = ["features", "bts", "--inicio", "2024-01", "--fim", "2024-01", "--dados", str(tmp_path)]
    assert main(args) == 0 and "features gerado" in capsys.readouterr().out
    assert main(args) == 0 and "features em_dia" in capsys.readouterr().out
    gravada = pq.read_table(ft.caminho_features(pastas, bts.Mes(2024, 1), 60), partitioning=None)
    assert gravada.num_rows > 1300 and gravada.schema.metadata[b"daedalus.features.fracao"] == b"1.0"
    assert main([*args, "--conferir"]) == 0 and "sem vazamento" in capsys.readouterr().out
    args[5] = "2025-01"
    assert main(args) == 1 and "teste final" in capsys.readouterr().err
