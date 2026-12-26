"""Auditoria estratificada das rotações: aceitação, motivos de recusa e margens por mês, companhia e aeroporto.

Sem verdade-terreno independente, o que se mede é **consistência**: quanto dos pares candidatos vira aresta, por que o
resto é recusado e se as margens de solo são plausíveis em cada estrato. Gera `reports/bts/rotacoes/auditoria.md` e um CSV
por recorte.
"""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

from daedalus.ingestion.bts import Mes, Pastas
from daedalus.storage.arquivos import escrita_atomica
from daedalus.temporal_graph.rotacoes import MOTIVOS_RECUSA, caminho_arestas, caminho_recusas

QUANTIS = [0.1, 0.5, 0.9]
RECORTES = {"mes": "Mês", "operator_code": "Companhia", "airport_iata": "Aeroporto (origem da etapa seguinte)"}


def _ler(meses: list[Mes], pastas: Pastas) -> pa.Table:
    """Junta aceitas e recusadas numa tabela só, com `motivo` nulo para as aceitas."""
    partes = []
    for m in meses:
        for caminho in (caminho_arestas(pastas, m), caminho_recusas(pastas, m)):
            if not caminho.exists():
                raise FileNotFoundError(f"{caminho} não existe; rode `daedalus rotacoes {pastas.fonte}` antes")
        aceitas = pq.read_table(
            caminho_arestas(pastas, m),
            columns=["mes", "operator_code", "airport_iata", "scheduled_ground_min", "actual_ground_min"],
        )
        negativa = pc.less(aceitas["scheduled_ground_min"], 0)
        aceitas = aceitas.append_column("motivo", pa.nulls(aceitas.num_rows, pa.string())).append_column(
            "margem_negativa", pc.cast(pc.fill_null(negativa, False), pa.int64())
        )
        recusas = pq.read_table(caminho_recusas(pastas, m), columns=["mes", "operator_code", "airport_iata", "motivo"])
        n = recusas.num_rows
        recusas = pa.table(
            {
                "mes": recusas["mes"],
                "operator_code": recusas["operator_code"],
                "airport_iata": recusas["airport_iata"],
                "scheduled_ground_min": pa.nulls(n, pa.float64()),
                "actual_ground_min": pa.nulls(n, pa.float64()),
                "motivo": recusas["motivo"],
                "margem_negativa": pa.array([0] * n, pa.int64()),
            }
        )
        partes += [aceitas, recusas.cast(aceitas.schema)]
    t = pa.concat_tables(partes)
    colunas = {"aceita": pc.cast(pc.is_null(t["motivo"]), pa.int64())}
    for motivo in MOTIVOS_RECUSA:
        colunas[motivo] = pc.cast(pc.fill_null(pc.equal(t["motivo"], motivo), False), pa.int64())
    for nome, valor in colunas.items():
        t = t.append_column(nome, valor)
    return t


def _agrupar(t: pa.Table, chave: str) -> pa.Table:
    q = pc.TDigestOptions(q=QUANTIS)
    g = t.group_by(chave).aggregate(
        [
            ("aceita", "count"),
            ("aceita", "sum"),
            ("margem_negativa", "sum"),
            *[(m, "sum") for m in MOTIVOS_RECUSA],
            ("scheduled_ground_min", "tdigest", q),
            ("actual_ground_min", "tdigest", q),
        ]
    )
    colunas = {
        chave: g[chave],
        "pares": g["aceita_count"],
        "aceitas": g["aceita_sum"],
        "margem_negativa": g["margem_negativa_sum"],
    }
    for m in MOTIVOS_RECUSA:
        colunas[m] = g[f"{m}_sum"]
    for origem, nome in (("scheduled_ground_min_tdigest", "solo_prog"), ("actual_ground_min_tdigest", "solo_real")):
        for k, quantil in enumerate(QUANTIS):
            colunas[f"{nome}_p{int(quantil * 100)}"] = pc.list_element(g[origem], k)
    return pa.table(colunas).sort_by([("pares", "descending")])


def _pct(parte, total) -> str:
    return f"{100 * parte / total:.1f}%" if total else "—"


def _min(valor) -> str:
    return "—" if valor is None else f"{valor:.0f}"


def _tabela_md(g: pa.Table, chave: str, titulo: str, limite: int | None = None) -> list[str]:
    cab = ["Pares", "Aceitas", "Margem prog. < 0", *MOTIVOS_RECUSA, "Solo prog. P10/P50/P90", "Solo real P10/P50/P90"]
    linhas = [f"| {titulo} | " + " | ".join(cab) + " |", "|---|" + "---:|" * len(cab)]
    for r in g.to_pylist()[:limite]:
        celulas = [f"{r['pares']:,}", _pct(r["aceitas"], r["pares"]), _pct(r["margem_negativa"], r["aceitas"])]
        celulas += [_pct(r[m], r["pares"]) for m in MOTIVOS_RECUSA]
        for nome in ("solo_prog", "solo_real"):
            celulas.append(" / ".join(_min(r[f"{nome}_p{int(q * 100)}"]) for q in QUANTIS))
        rotulo = f"{r[chave] // 100}-{r[chave] % 100:02d}" if chave == "mes" else r[chave]
        linhas.append(f"| {rotulo} | " + " | ".join(celulas) + " |")
    return linhas


def gerar(meses: list[Mes], pastas: Pastas, aeroportos_no_md: int = 30) -> Path:
    t = _ler(meses, pastas)
    pasta = pastas.raiz / "reports" / pastas.fonte / "rotacoes"
    total, aceitas = t.num_rows, pc.sum(t["aceita"]).as_py() or 0
    md = [
        f"# Auditoria das rotações ({pastas.fonte.upper()})",
        "",
        f"Período: {meses[0]} a {meses[-1]} · {total:,} pares candidatos · {aceitas:,} arestas aceitas ({_pct(aceitas, total)}).",
        "Percentuais de motivos sobre os pares; margem negativa sobre as aceitas; solo em minutos, só nas aceitas.",
        "Consistência, não acurácia: não há verdade-terreno independente das rotações.",
    ]
    for chave, titulo in RECORTES.items():
        g = _agrupar(t, chave)
        if chave == "mes":
            g = g.sort_by([("mes", "ascending")])
        with escrita_atomica(pasta / f"auditoria_por_{chave}.csv") as tmp:
            pacsv.write_csv(g, tmp)
        limite = aeroportos_no_md if chave == "airport_iata" else None
        sufixo = f" ({aeroportos_no_md} com mais pares)" if limite else ""
        md += ["", f"## Por {titulo.lower()}{sufixo}", "", *_tabela_md(g, chave, titulo, limite)]
    destino = pasta / "auditoria.md"
    with escrita_atomica(destino) as tmp:
        tmp.write_text("\n".join(md) + "\n", encoding="utf-8")
    return destino
