"""Grafo de voos da v0.5: rotação inferida, vizinhos, estado no corte e vazamento temporal."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pytest

from daedalus.ingestion import silver_bts
from daedalus.machine_learning import features as ft
from daedalus.machine_learning import features_grafo as fg
from daedalus.temporal_graph import malha as mg

EPOCA = datetime(1970, 1, 1, tzinfo=UTC)
AEROPORTOS = ["ORD", "DEN", "LAX", "JFK"]


def _voo(ident, cia, numero, matricula, o, d, dep, dur=90, atraso=0, cancelado=False, sem_chegada=False):
    arr = dep + timedelta(minutes=dur)
    return {
        "flight_id": ident, "source_id": "bts", "airline_id": "1", "operator_code": cia, "flight_number": numero,
        "aircraft_registration": matricula, "origin_airport_id": o, "destination_airport_id": d, "origin_iata": o,
        "destination_iata": d, "operation_date_local": dep.date(), "scheduled_dep_utc": dep, "scheduled_arr_utc": arr,
        "actual_dep_utc": None if cancelado else dep + timedelta(minutes=atraso),
        "actual_arr_utc": None if cancelado or sem_chegada else arr + timedelta(minutes=atraso),
        "status": "cancelled" if cancelado else "operated",
    }  # fmt: skip


def _silver(dias=45, semente=1):
    """Aeronaves que repetem a mesma rotação todo dia, com atrasos, cancelamentos e trocas de matrícula ao acaso."""
    rng, linhas = np.random.default_rng(semente), []
    for dia in range(dias):
        for aviao in range(24):
            cia, o = ["AA", "UA", "WN"][aviao % 3], AEROPORTOS[aviao % 4]
            dep = datetime(2023, 12, 1, 11, tzinfo=UTC) + timedelta(days=dia, minutes=7 * aviao)
            cauda = f"N{aviao}" if rng.random() < 0.9 else f"N{rng.integers(24)}"
            for k in range(5):
                d = AEROPORTOS[(AEROPORTOS.index(o) + 1 + (aviao + k) % 3) % 4]
                atraso = int(rng.choice([-5, 0, 3, 20, 90, 300], p=[0.3, 0.2, 0.2, 0.15, 0.1, 0.05]))
                ident = f"{dia}-{aviao}-{k}"
                cancelado = rng.random() < 0.04
                linhas.append(
                    _voo(ident, cia, 100 * aviao + k, cauda, o, d, dep, 80 + 5 * k, atraso, cancelado, rng.random() < 0.03)
                )
                o, dep = d, dep + timedelta(minutes=80 + 5 * k + 45)
    t = pa.Table.from_pylist(linhas, schema=silver_bts.SCHEMA_SILVER)
    return [t.filter(pc.equal(pc.month(t["operation_date_local"]), m)) for m in (12, 1)]


def _minuto(*args):
    return int((datetime(*args, tzinfo=UTC) - EPOCA).total_seconds() // 60)


def _adulterar(tabelas, instante, semente):
    """O ruído precisa ser um só para todo o período: cada etapa aparece em dois meses na montagem."""
    t = ft.adulterar_futuro(pa.concat_tables(tabelas), instante, semente)
    return [t.slice(0, tabelas[0].num_rows), t.slice(tabelas[0].num_rows)]


def test_nada_muda_quando_o_futuro_e_adulterado():
    tabelas = _silver()
    original = mg.montar(tabelas)[0]
    instantes = [_minuto(2024, 1, 2 + 3 * k, 15 + k) for k in range(4)]
    adulteradas = [(t, mg.montar(_adulterar(tabelas, t, k))[0]) for k, t in enumerate(instantes)]
    assert fg.conferir_vazamento(original, adulteradas, ft.HORIZONTES) > 1000


def test_a_conferencia_detecta_vazamento_no_estado(monkeypatch):
    tabelas = _silver()
    original_init = mg.Malha.__init__

    def adiantada(self, *args):
        original_init(self, *args)
        self.noticia_chegada = np.where(self.chegada_real == mg.NUNCA, mg.NUNCA, self.chegada_real - 30).astype(np.int32)

    monkeypatch.setattr(mg.Malha, "__init__", adiantada)
    t = _minuto(2024, 1, 5, 17)
    with pytest.raises(AssertionError, match="vazamento temporal"):
        fg.conferir_vazamento(mg.montar(tabelas)[0], [(t, mg.montar(_adulterar(tabelas, t, 0))[0])], (60,))


def test_rotacao_inferida_usa_o_historico_e_nao_a_matricula_do_dia():
    m, _ = mg.montar(_silver())
    ultimos = np.flatnonzero(m.partida_prog >= _minuto(2024, 1, 5))
    r = m.acerto_da_inferencia(ultimos)
    assert r["voos_com_rotacao"] > 500 and r["acerto_repetida"] > 0.85
    com = ultimos[m.inferido[ultimos] >= 0]
    anterior = m.inferido[com]
    assert (m.destino[anterior] == m.origem[com]).all()
    assert (m.chegada_prog[anterior] <= m.partida_prog[com]).all()


def test_vizinhos_iguais_a_forca_bruta():
    m, _ = mg.montar(_silver(dias=33))
    h, linhas = 60, np.random.default_rng(0).choice(m.n, 150, replace=False)
    viz = m.vizinhos(linhas, h)
    for i, v in enumerate(linhas):
        s, mesma = m.partida_prog[v], m.cia == m.cia[v]
        corte = s - h
        casos = {
            "recentes": (m.noticia_partida, (m.origem == m.origem[v]) & (m.noticia_partida <= corte), corte - mg.JANELA_MIN),
            "chegando": (m.chegada_prog, mesma & (m.destino == m.origem[v]) & (m.chegada_prog <= s), s - mg.SOLO_MAXIMO_MIN),
            "saindo": (m.partida_prog, mesma & (m.origem == m.origem[v]) & (m.partida_prog < s), s - mg.JANELA_MIN),
        }
        for nome, (instante, filtro, minimo) in casos.items():
            esperado = np.sort(instante[filtro & (instante > minimo)])[::-1][: viz[nome].shape[1]]
            achado = viz[nome][i][viz[nome][i] >= 0]
            assert instante[achado].tolist() == esperado.tolist(), nome


def _dupla(atraso, **opcoes):
    dep = datetime(2024, 1, 10, 12, tzinfo=UTC)
    linhas = [
        _voo("a", "AA", 1, "N1", "ORD", "DEN", dep, 90, atraso, **opcoes),
        _voo("b", "AA", 2, "N1", "DEN", "LAX", dep + timedelta(minutes=135), 90, 90),
    ]
    m, _ = mg.montar([pa.Table.from_pylist(linhas, schema=silver_bts.SCHEMA_SILVER)])
    return m


def test_estado_so_revela_o_que_ja_foi_noticiado():
    m = _dupla(40)  # programado 12:00 → 13:30; real 12:40 → 14:10; notícia 5 min depois
    a, partida = np.array([0]), int(m.partida_prog[0])

    def em(minuto):
        return {k: v[0].item() for k, v in m.estado(a, np.array([partida + minuto])).items()}

    assert em(-10) | {"pronto": 0} == em(0) | {"pronto": 0} and em(0)["atraso_min"] == 0
    assert (em(30)["partiu"], em(30)["vencido"], em(30)["atraso_min"]) == (False, 30, 30)
    assert (em(44)["partiu"], em(45)["partiu"], em(45)["atraso_min"], em(45)["vencido"]) == (False, True, 40, 0)
    assert (em(134)["chegou"], em(135)["chegou"], em(135)["atraso_min"]) == (False, True, 40)
    assert em(135)["pronto"] == partida + 90 + 40
    vazio = {k: v[0].item() for k, v in m.estado(np.array([-1]), np.array([partida])).items()}
    assert not any(vazio.values())


def test_cancelado_parece_apenas_nao_partido():
    igual = [m.estado(np.array([0]), m.partida_prog[:1] + 60) for m in (_dupla(300), _dupla(0, cancelado=True))]
    assert all(np.array_equal(igual[0][k], igual[1][k]) for k in igual[0])


def test_atraso_propagado_pela_cadeia():
    m = _dupla(80)  # chegada esperada 14:50, partida seguinte 14:15 e solo mínimo de 30 min → 65 min de atraso
    nomes, x = fg.montar(m, np.array([1]), 30, "observada")
    f = dict(zip(nomes, x[0].tolist(), strict=True))
    assert f["rot_propagado"] == 80 - (45 - 30) and f["rot1_folga"] == 45 - 80 and np.isnan(f["rot2_solo"])


def test_gerar_recusa_2025(tmp_path):
    from daedalus.evaluation.particoes import PeriodoBloqueado
    from daedalus.ingestion.bts import Mes, Pastas

    with pytest.raises(PeriodoBloqueado):
        mg.gerar([Mes(2024, 12), Mes(2025, 1)], Pastas(tmp_path))
