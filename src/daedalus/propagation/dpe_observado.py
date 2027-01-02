"""DPE contra o atraso de partida observado da etapa seguinte, nos EUA e no Brasil (ADR 0012).

A ANAC não publica nada parecido com `LateAircraftDelay`, então a validação da v0.3 não se repete no Brasil. Aqui o atraso
residual `P` de cada aresta é comparado com o atraso de partida que a etapa seguinte de fato teve. Esse atraso também inclui
causas novas: `P` só pode explicar uma parte dele, e a referência são duas suposições extremas, nada passa adiante (0) e tudo
passa (o atraso de chegada inteiro). Partida adiantada conta como atraso zero.
"""

from __future__ import annotations

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from daedalus.evaluation import metricas, particoes
from daedalus.ingestion import etapas
from daedalus.ingestion.bts import Mes, Pastas
from daedalus.machine_learning.features import ATRASO_LIMITE
from daedalus.propagation import dpe
from daedalus.temporal_graph import rotacoes

COLUNAS = [
    "airport_iata", "operator_code", "reason_codes", "scheduled_ground_min", "actual_ground_min", "successor_scheduled_dep_utc",
    "predecessor_arrival_delay_min", "successor_departure_delay_min",
]  # fmt: skip


def ler_arestas(meses: list[Mes], pastas: Pastas) -> pa.Table:
    """Arestas cuja etapa seguinte é de um dos `meses`, reconstruídas de dois em dois meses para resolver as bordas."""
    particoes.exigir_desbloqueado(meses, "o DPE")
    partes, anterior = [], None
    for m in meses:
        t = etapas.ler(pastas, m, rotacoes.COLUNAS_SILVER)
        dois = t if anterior is None else pa.concat_tables([anterior, t])
        arestas = rotacoes.reconstruir(dois)[0]
        partes.append(arestas.filter(pc.equal(arestas["mes"], m.ano * 100 + m.mes)).select(COLUNAS))
        anterior = t
    return pa.concat_tables(partes)


def avaliar(arestas: pa.Table, tmin: pa.Table, reamostras: int, semente: int) -> dict:
    t = dpe.aplicar(arestas, tmin)
    t = t.filter(pc.and_(pc.is_valid(t["predecessor_arrival_delay_min"]), pc.is_valid(t["successor_departure_delay_min"])))
    observado = np.maximum(t["successor_departure_delay_min"].to_numpy(), 0)
    previsoes = {
        "dpe": t["residual_min"].to_numpy(),
        "nada_passa": np.zeros(t.num_rows),
        "tudo_passa": np.maximum(t["predecessor_arrival_delay_min"].to_numpy(), 0),
    }
    dias = pc.cast(pc.cast(t["successor_scheduled_dep_utc"], pa.date32()), pa.int32()).to_numpy()
    bloco = np.unique((dias - dias.min()) // 7, return_inverse=True)[1]
    pesos = metricas.pesos_bootstrap(int(bloco.max()) + 1, reamostras, semente)
    mae = {n: metricas.mae_reamostrado(observado, p, bloco, pesos) for n, p in previsoes.items()}
    p = previsoes["dpe"]
    passou, atrasou = p > 0, observado >= ATRASO_LIMITE
    return {
        "arestas": t.num_rows,
        "tmin_global_min": tmin.filter(pc.equal(tmin["nivel"], "global"))["tmin_min"][0].as_py(),
        "tmin_mediano_min": float(np.median(t["tmin_min"].to_numpy())),
        "solo_previsto_mediano_min": float(np.median(t["scheduled_ground_min"].to_numpy())),
        "mae_min": {n: float(np.mean(np.abs(v - observado))) for n, v in previsoes.items()},
        "mae_ic95": {n: metricas.intervalo(v) for n, v in mae.items()},
        "diferenca_ic95": {n: metricas.intervalo(mae["dpe"] - mae[n]) for n in ("nada_passa", "tudo_passa")},
        "correlacao": float(np.corrcoef(p, observado)[0, 1]),
        "parcela_com_residual": float(passou.mean()),
        "atrasou_quando_passou": float(atrasou[passou].mean()),
        "atrasou_quando_nao_passou": float(atrasou[~passou].mean()),
        "atrasos_com_residual": float(passou[atrasou].mean()),
        # Parte dos minutos de atraso de partida que cabe no residual da etapa anterior.
        "minutos_explicados": float(np.minimum(p, observado).sum() / observado.sum()),
        "saiu_antes_do_previsto_pelo_dpe": float((observado[passou] < p[passou]).mean()),
    }


def comparar(eua: Pastas, brasil: Pastas, reamostras: int, semente: int) -> dict[str, dict]:
    """`T_min` de cada país no próprio país e o americano no Brasil. Lá só o valor global se aplica: grupos não coincidem."""
    calibracao = particoes.meses_treino_comum()
    tmin = {p.fonte: dpe.calibrar_tmin(ler_arestas(calibracao, p)) for p in (eua, brasil)}
    r = {"eua": avaliar(ler_arestas(particoes.meses_validacao(), eua), tmin["bts"], reamostras, semente)}
    arestas = ler_arestas(particoes.meses_validacao(), brasil)
    r["brasil"] = avaliar(arestas, tmin["anac"], reamostras, semente)
    r["brasil_tmin_eua"] = avaliar(arestas, tmin["bts"], reamostras, semente)
    return r
