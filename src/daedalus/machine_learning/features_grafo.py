"""Resumo da vizinhança de cada voo em colunas, para o XGBoost ver o mesmo que as redes em grafo (ADR 0011).

`viz_*` resume os vizinhos (partidas recentes da origem, chegadas à origem e partidas da mesma companhia). `rot_*` descreve a
cadeia de até dois voos anteriores da aeronave, com o atraso que chegaria ao voo previsto se cada solo só absorvesse o que
passa do mínimo. Tudo sai de `Malha.estado`, que só revela o que era sabido no corte.
"""

from __future__ import annotations

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from daedalus.evaluation.particoes import exigir_desbloqueado
from daedalus.ingestion.bts import Mes, Pastas
from daedalus.ingestion.silver_bts import caminho_silver
from daedalus.machine_learning.features import HORIZONTES, _minutos, adulterar_futuro
from daedalus.temporal_graph.malha import COLUNAS, SOLO_MINIMO_MIN, Malha
from daedalus.temporal_graph.malha import montar as montar_malha

ELOS = 2  # o voo anterior e o anterior a ele, como nas redes
VIZINHANCA = (
    "viz_recentes_3_atraso", "viz_recentes_12_atraso", "viz_recentes_12_n",
    "viz_chegando_n", "viz_chegando_atraso", "viz_chegando_pior", "viz_chegando_fora_solo", "viz_chegando_em_solo",
    "viz_saindo_n", "viz_saindo_atraso", "viz_saindo_partiu", "viz_saindo_vencido",
)  # fmt: skip
ROTACAO = (
    "rot_fonte", "rot_propagado", "rot_viz_chegando_propagado", "rot_viz_saindo_propagado",
    *(f"rot{k}_{c}" for k in range(1, ELOS + 1) for c in ("partiu", "chegou", "atraso_partida", "atraso_min", "solo", "folga")),
)  # fmt: skip


def _media(valores: np.ndarray, existe: np.ndarray) -> np.ndarray:
    n = existe.sum(1)
    return np.divide(np.where(existe, valores, 0).sum(1), n, out=np.full(len(n), np.nan), where=n > 0)


def vizinhanca(malha: Malha, linhas: np.ndarray, corte: np.ndarray, viz: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    c = corte[:, None]
    partida = malha.partida_prog[linhas][:, None]
    r, a, s = (malha.estado(viz[n], c) for n in ("recentes", "chegando", "saindo"))
    pior = np.where(a["existe"], a["atraso_min"], -np.inf).max(1)
    return {
        "viz_recentes_3_atraso": _media(r["atraso_partida"][:, :3], r["existe"][:, :3]),
        "viz_recentes_12_atraso": _media(r["atraso_partida"][:, :12], r["existe"][:, :12]),
        "viz_recentes_12_n": r["existe"][:, :12].sum(1),
        "viz_chegando_n": a["existe"].sum(1),
        "viz_chegando_atraso": _media(a["atraso_min"], a["existe"]),
        "viz_chegando_pior": np.where(np.isfinite(pior), pior, np.nan),
        "viz_chegando_fora_solo": _media(a["pronto"] + SOLO_MINIMO_MIN > partida, a["existe"]),
        "viz_chegando_em_solo": _media(a["chegou"], a["existe"]),
        "viz_saindo_n": s["existe"].sum(1),
        "viz_saindo_atraso": _media(s["atraso_min"], s["existe"]),
        "viz_saindo_partiu": _media(s["partiu"], s["existe"]),
        "viz_saindo_vencido": _media(s["vencido"], s["existe"]),
    }


def cadeia(malha: Malha, linhas: np.ndarray, corte: np.ndarray, rotacao: str) -> tuple[list[dict[str, np.ndarray]], np.ndarray]:
    """Estado dos voos anteriores, do mais próximo ao mais distante, e o atraso propagado até `linhas` (NaN sem anterior)."""
    elos, voo = [], linhas
    for _ in range(ELOS):
        u = malha.anterior(voo, rotacao)
        e = malha.estado(u, corte)
        partida = np.where(voo >= 0, malha.partida_prog[voo], 0)
        e["solo"] = np.where(e["existe"], partida - malha.chegada_prog[u], 0)
        e["folga"] = np.where(e["existe"], partida - e["pronto"], 0)
        elos.append(e)
        voo = u
    # Do elo mais distante para o mais próximo: o atraso esperado de cada voo é o maior entre o já visto e o herdado.
    herdado = np.zeros(len(linhas))
    for e in reversed(elos):
        esperado = np.where(e["partiu"], e["atraso_min"], np.maximum(e["atraso_min"], herdado))
        herdado = np.where(e["existe"], np.maximum(0, esperado - np.maximum(e["solo"] - SOLO_MINIMO_MIN, 0)), 0)
    return elos, np.where(elos[0]["existe"], herdado, np.nan)


def da_rotacao(
    malha: Malha, linhas: np.ndarray, corte: np.ndarray, viz: dict[str, np.ndarray], rotacao: str
) -> dict[str, np.ndarray]:
    elos, propagado = cadeia(malha, linhas, corte, rotacao)
    f = {"rot_fonte": malha.fonte[linhas] if rotacao == "inferida" else elos[0]["existe"], "rot_propagado": propagado}
    for nome in ("chegando", "saindo"):
        v = viz[nome]
        _, p = cadeia(malha, v.ravel(), np.repeat(corte, v.shape[1]), rotacao)
        p = p.reshape(v.shape)
        f[f"rot_viz_{nome}_propagado"] = _media(np.nan_to_num(p), np.isfinite(p))
    for k, e in enumerate(elos, 1):
        for c in ("partiu", "chegou", "atraso_partida", "atraso_min", "solo", "folga"):
            f[f"rot{k}_{c}"] = np.where(e["existe"], e[c], np.nan)
    return f


def montar(
    malha: Malha, linhas: np.ndarray, horizonte: int, rotacao: str | None, viz: dict[str, np.ndarray] | None = None
) -> tuple[list[str], np.ndarray]:
    """Matriz de features de grafo; `rotacao` é `None`, `inferida` ou `observada`."""
    nomes = [*VIZINHANCA, *(ROTACAO if rotacao else ())]
    x = np.empty((len(linhas), len(nomes)), np.float32)
    for i in range(0, len(linhas), 500_000):
        s = slice(i, i + 500_000)
        voos, corte = linhas[s], malha.partida_prog[linhas[s]] - horizonte
        v = malha.vizinhos(voos, horizonte) if viz is None else {n: a[s] for n, a in viz.items()}
        f = vizinhanca(malha, voos, corte, v)
        if rotacao:
            f |= da_rotacao(malha, voos, corte, v, rotacao)
        x[s] = np.column_stack([f[n] for n in nomes])
    return nomes, x


def conferir_vazamento(original: Malha, adulteradas: list[tuple[int, Malha]], horizontes) -> int:
    """Compara vizinhos, estados e features com os de malhas em que o futuro de cada instante foi trocado por ruído.

    A rotação observada fica de fora de propósito: ela só existe depois da partida.
    """
    comparadas = 0
    for instante, outra in adulteradas:
        for h in horizontes:
            corte = original.partida_prog - h
            linhas = np.flatnonzero((corte <= instante) & (corte > instante - 24 * 60))
            va, vb = original.vizinhos(linhas, h), outra.vizinhos(linhas, h)
            pares = [(f"vizinhos {n}", va[n], vb[n]) for n in va]
            pares.append(("rotação inferida", original.inferido[linhas], outra.inferido[linhas]))
            nomes, a = montar(original, linhas, h, "inferida", va)
            _, b = montar(outra, linhas, h, "inferida", vb)
            pares += [(n, a[:, k], b[:, k]) for k, n in enumerate(nomes)]
            for nome, x, y in pares:
                if not np.array_equal(x.astype(float), y.astype(float), equal_nan=True):
                    raise AssertionError(f"vazamento temporal em {nome}, horizonte {h} min")
            comparadas += len(linhas)
    return comparadas


def conferir_meses(meses: list[Mes], pastas: Pastas) -> int:
    """`conferir_vazamento` com dados reais, em três instantes do último mês. Pede ao menos dois meses, pelo histórico."""
    exigir_desbloqueado(meses, "a conferência")
    tabelas = [pq.read_table(caminho_silver(pastas, m), columns=COLUNAS, partitioning=None) for m in meses]
    inteira, cortes = pa.concat_tables(tabelas), np.cumsum([0, *(t.num_rows for t in tabelas)])
    partidas = _minutos(tabelas[-1]["scheduled_dep_utc"])
    adulteradas = []
    for k, q in enumerate((0.1, 0.5, 0.95)):
        instante = int(np.quantile(partidas, q))
        # O ruído é um só para o período: cada etapa entra em duas montagens mensais.
        t = adulterar_futuro(inteira, instante, semente=k)
        partes = [t.slice(a, b - a) for a, b in zip(cortes[:-1], cortes[1:], strict=True)]
        adulteradas.append((instante, montar_malha(partes)[0]))
    return conferir_vazamento(montar_malha(tabelas)[0], adulteradas, HORIZONTES)
