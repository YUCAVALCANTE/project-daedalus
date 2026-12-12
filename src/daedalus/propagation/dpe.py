"""DPE baseline: margem de solo, atraso residual e comparação com `LateAircraftDelay`.

Para cada aresta de rotação `i → j` (docs/mathematical_models/propagacao-de-atrasos.md):

    B = S_dep(j) − S_arr(i) − T_min          (margem de solo)
    P = max(0, D(i) − B)                     (atraso residual que chega a j)
    P_herdado = P − max(0, −B)               (só o incremento causado pelo atraso de i)

`T_min` é um quantil baixo (padrão 5%) do solo real observado, por aeroporto e companhia, com recuo para companhia e
depois para o valor global quando o grupo tem poucas observações. É calibrado **só** nos meses de calibração e aplicado
nos meses de avaliação; meses de 2025 (teste final bloqueado) são recusados nos dois papéis.

`LateAircraftDelay` é o atraso que a companhia atribui à aeronave anterior. O BTS só preenche causas quando a chegada de
`j` atrasa 15 min ou mais, então a comparação vale para esses registros. O campo reportado é um proxy, não verdade causal.
"""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

from daedalus.ingestion.bts import Mes, Pastas
from daedalus.storage.arquivos import escrita_atomica, gravar_json
from daedalus.temporal_graph.rotacoes import _contar, caminho_arestas

VERSAO = "0.1.0"
QUANTIL_TMIN = 0.05
MINIMO_OBSERVACOES = 50
ANO_BLOQUEADO = 2025
CALIBRACAO_PADRAO = ("2023-12", "2024-06")
AVALIACAO_PADRAO = ("2024-07", "2024-12")
COLUNAS = [
    "mes",
    "operator_code",
    "airport_iata",
    "reason_codes",
    "scheduled_ground_min",
    "actual_ground_min",
    "predecessor_arrival_delay_min",
    "successor_late_aircraft_min",
]


class PeriodoBloqueado(ValueError):
    """Tentativa de usar meses do teste final."""


def _conferir(meses: list[Mes], papel: str) -> None:
    proibidos = [str(m) for m in meses if m.ano >= ANO_BLOQUEADO]
    if proibidos:
        raise PeriodoBloqueado(f"{papel} inclui meses do teste final bloqueado ({', '.join(proibidos)})")


def _ler(meses: list[Mes], pastas: Pastas) -> pa.Table:
    caminhos = [caminho_arestas(pastas, m) for m in meses]
    for c in caminhos:
        if not c.exists():
            raise FileNotFoundError(f"{c} não existe; rode `daedalus rotacoes bts` antes")
    return pa.concat_tables([pq.read_table(c, columns=COLUNAS) for c in caminhos])


def calibrar_tmin(arestas: pa.Table, quantil: float = QUANTIL_TMIN, minimo: int = MINIMO_OBSERVACOES) -> pa.Table:
    """Tabela de T_min por (aeroporto, companhia), (companhia) e global, com o número de observações de cada grupo.

    Entram só arestas sem nenhum alerta (`reason_codes` só com as duas evidências básicas) e com solo real ≥ 0.
    """
    limpas = pc.equal(pc.list_value_length(arestas["reason_codes"]), 2)
    validas = pc.and_(limpas, pc.greater_equal(arestas["actual_ground_min"], 0))
    t = arestas.filter(pc.fill_null(validas, False)).select(["airport_iata", "operator_code", "actual_ground_min"])
    if t.num_rows == 0:
        raise ValueError("nenhuma aresta limpa com solo real para calibrar T_min")
    q = pc.TDigestOptions(q=quantil)
    partes = []
    for nivel, chaves in (("aeroporto_companhia", ["airport_iata", "operator_code"]), ("companhia", ["operator_code"])):
        g = t.group_by(chaves).aggregate([("actual_ground_min", "tdigest", q), ("actual_ground_min", "count")])
        g = g.filter(pc.greater_equal(g["actual_ground_min_count"], minimo))
        partes.append(
            pa.table(
                {
                    "nivel": pa.array([nivel] * g.num_rows, pa.string()),
                    "airport_iata": g["airport_iata"] if "airport_iata" in chaves else pa.nulls(g.num_rows, pa.string()),
                    "operator_code": g["operator_code"],
                    "tmin_min": pc.list_element(g["actual_ground_min_tdigest"], 0),
                    "observacoes": g["actual_ground_min_count"],
                }
            )
        )
    global_ = pc.tdigest(t["actual_ground_min"], q=quantil)[0].as_py()
    partes.append(
        pa.table(
            {
                "nivel": ["global"],
                "airport_iata": pa.nulls(1, pa.string()),
                "operator_code": pa.nulls(1, pa.string()),
                "tmin_min": [global_],
                "observacoes": [t.num_rows],
            }
        )
    )
    return pa.concat_tables(partes)


def aplicar(arestas: pa.Table, tmin: pa.Table) -> pa.Table:
    """Acrescenta T_min (com o nível usado), B, P e P_herdado a cada aresta."""
    par = tmin.filter(pc.equal(tmin["nivel"], "aeroporto_companhia")).select(["airport_iata", "operator_code", "tmin_min"])
    cia = tmin.filter(pc.equal(tmin["nivel"], "companhia")).select(["operator_code", "tmin_min"])
    global_ = tmin.filter(pc.equal(tmin["nivel"], "global"))["tmin_min"][0].as_py()
    chaves = pa.table(
        {
            "_linha": pa.array(range(arestas.num_rows), pa.int64()),
            "airport_iata": arestas["airport_iata"],
            "operator_code": arestas["operator_code"],
        }
    )
    chaves = chaves.join(par.rename_columns(["airport_iata", "operator_code", "_tmin_par"]), ["airport_iata", "operator_code"])
    chaves = chaves.join(cia.rename_columns(["operator_code", "_tmin_cia"]), "operator_code").sort_by("_linha")
    t = arestas.append_column("_tmin_par", chaves["_tmin_par"]).append_column("_tmin_cia", chaves["_tmin_cia"])
    nivel = pc.if_else(
        pc.is_valid(t["_tmin_par"]), "aeroporto_companhia", pc.if_else(pc.is_valid(t["_tmin_cia"]), "companhia", "global")
    )
    tmin_col = pc.coalesce(t["_tmin_par"], t["_tmin_cia"], pa.scalar(global_))
    margem = pc.subtract(t["scheduled_ground_min"], tmin_col)
    d = t["predecessor_arrival_delay_min"]
    p = pc.max_element_wise(pc.subtract(d, margem), 0.0, skip_nulls=False)
    deficit = pc.max_element_wise(pc.negate(margem), 0.0, skip_nulls=False)
    t = t.drop_columns(["_tmin_par", "_tmin_cia"])
    for nome, valor in (("tmin_nivel", nivel), ("tmin_min", tmin_col), ("margem_min", margem), ("residual_min", p)):
        t = t.append_column(nome, valor)
    return t.append_column("residual_herdado_min", pc.subtract(p, deficit))


def _metricas(t: pa.Table) -> dict:
    """Métricas contra LateAircraftDelay nos registros elegíveis (causa reportada e atraso anterior conhecido)."""
    n_total = t.num_rows
    eleg = t.filter(pc.and_(pc.is_valid(t["successor_late_aircraft_min"]), pc.is_valid(t["residual_herdado_min"])))
    n = eleg.num_rows
    if n == 0:
        return {"arestas": n_total, "elegiveis": 0}
    p, late = eleg["residual_herdado_min"], eleg["successor_late_aircraft_min"]
    erro = pc.subtract(p, late)
    p_pos, l_pos = pc.greater(p, 0), pc.greater(late, 0)
    vp = pc.sum(pc.cast(pc.and_(p_pos, l_pos), pa.int64())).as_py() or 0
    n_p, n_l = pc.sum(pc.cast(p_pos, pa.int64())).as_py() or 0, pc.sum(pc.cast(l_pos, pa.int64())).as_py() or 0
    return {
        "arestas": n_total,
        "elegiveis": n,
        "cobertura": n / n_total,
        "mae_min": pc.mean(pc.abs(erro)).as_py(),
        "vies_min": pc.mean(erro).as_py(),
        "correlacao": _correlacao(p, late),
        "late_media_min": pc.mean(late).as_py(),
        "residual_herdado_medio_min": pc.mean(p).as_py(),
        "precisao_propagou": vp / n_p if n_p else None,
        "revocacao_propagou": vp / n_l if n_l else None,
    }


def _correlacao(x: pa.ChunkedArray, y: pa.ChunkedArray) -> float | None:
    mx, my = pc.mean(x).as_py(), pc.mean(y).as_py()
    dx, dy = pc.subtract(x, mx), pc.subtract(y, my)
    cov = pc.sum(pc.multiply(dx, dy)).as_py()
    vx, vy = pc.sum(pc.multiply(dx, dx)).as_py(), pc.sum(pc.multiply(dy, dy)).as_py()
    return cov / (vx * vy) ** 0.5 if vx and vy else None


def _fmt(v, casas=1, pct=False) -> str:
    if v is None:
        return "—"
    return f"{100 * v:.{casas}f}%" if pct else f"{v:.{casas}f}"


def _linha_md(rotulo: str, m: dict) -> str:
    if not m["elegiveis"]:
        return f"| {rotulo} | {m['arestas']:,} | 0 | — | — | — | — | — | — | — |"
    return (
        f"| {rotulo} | {m['arestas']:,} | {m['elegiveis']:,} ({_fmt(m['cobertura'], pct=True)}) | {_fmt(m['mae_min'])} | "
        f"{_fmt(m['vies_min'])} | {_fmt(m['correlacao'], 2)} | {_fmt(m['residual_herdado_medio_min'])} | "
        f"{_fmt(m['late_media_min'])} | "
        f"{_fmt(m['precisao_propagou'], pct=True)} | {_fmt(m['revocacao_propagou'], pct=True)} |"
    )


CABECALHO = (
    "| {} | Arestas | Elegíveis | MAE (min) | Viés (min) | Correlação | P herdado médio | Late médio | Precisão | Revocação |\n"
    "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"
)


def gerar(calibracao: list[Mes], avaliacao: list[Mes], pastas: Pastas, quantil: float = QUANTIL_TMIN) -> Path:
    _conferir(calibracao, "calibração")
    _conferir(avaliacao, "avaliação")
    if set(map(str, calibracao)) & set(map(str, avaliacao)):
        raise ValueError("calibração e avaliação não podem compartilhar meses")
    pasta = pastas.raiz / "reports" / "bts" / "dpe"
    tmin = calibrar_tmin(_ler(calibracao, pastas), quantil)
    with escrita_atomica(pasta / "tmin.csv") as tmp:
        pacsv.write_csv(tmin, tmp)
    t = aplicar(_ler(avaliacao, pastas), tmin)

    geral = _metricas(t)
    por = {}
    for chave in ("mes", "operator_code"):
        valores = sorted(set(t[chave].to_pylist()))
        por[chave] = {v: _metricas(t.filter(pc.equal(t[chave], v))) for v in valores}
        linhas = [{chave: v, **m} for v, m in por[chave].items()]
        with escrita_atomica(pasta / f"comparacao_por_{chave}.csv") as tmp:
            pacsv.write_csv(pa.Table.from_pylist(linhas), tmp)
    niveis = _contar(t["tmin_nivel"])

    parametros = {
        "versao_dpe": VERSAO,
        "quantil_tmin": quantil,
        "minimo_observacoes": MINIMO_OBSERVACOES,
        "calibracao": [str(m) for m in calibracao],
        "avaliacao": [str(m) for m in avaliacao],
        "tmin_nivel_usado": niveis,
        "geral": geral,
    }
    gravar_json(pasta / "parametros_e_resultado.json", parametros)

    md = [
        "# DPE baseline × LateAircraftDelay (BTS)",
        "",
        f"Calibração de T_min: {calibracao[0]} a {calibracao[-1]} · avaliação: {avaliacao[0]} a {avaliacao[-1]} · "
        f"T_min = quantil {quantil:.0%} do solo real por aeroporto e companhia (mínimo {MINIMO_OBSERVACOES} observações).",
        "",
        "Elegíveis: arestas cuja etapa seguinte tem causa de atraso reportada (chegada ≥ 15 min) e atraso anterior conhecido.",
        "Comparação de `P_herdado = max(0, D − B) − max(0, −B)` com `LateAircraftDelay`. Precisão e revocação tratam",
        '"propagou" como valor > 0. O campo reportado é proxy, não verdade causal; resultado observado, não causal.',
        "",
        "Uso de T_min por nível: " + ", ".join(f"{k} {v:,}" for k, v in sorted(niveis.items())) + ".",
        "",
        "## Geral",
        "",
        CABECALHO.format("Recorte"),
        _linha_md("Todas", geral),
        "",
        "## Por mês",
        "",
        CABECALHO.format("Mês"),
        *[_linha_md(f"{v // 100}-{v % 100:02d}", m) for v, m in por["mes"].items()],
        "",
        "## Por companhia",
        "",
        CABECALHO.format("Companhia"),
        *[_linha_md(v, m) for v, m in por["operator_code"].items()],
    ]
    destino = pasta / "comparacao.md"
    with escrita_atomica(destino) as tmp:
        tmp.write_text("\n".join(md) + "\n", encoding="utf-8")
    return destino


__all__ = ["PeriodoBloqueado", "aplicar", "calibrar_tmin", "gerar"]
