"""Relatório de completude da silver do BTS: nulos e flags por mês, companhia e aeroporto.

Gera `reports/bts/completude.md` (leitura humana) e um CSV por recorte (`por_mes`, `por_companhia`, `por_aeroporto`),
para que qualquer número do Markdown possa ser conferido na tabela completa.
"""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

from daedalus.ingestion.bts import Mes, Pastas
from daedalus.ingestion.silver_bts import caminho_estatisticas, caminho_silver
from daedalus.storage.arquivos import escrita_atomica, ler_json

INDICADORES_POR_FONTE = {
    "bts": {
        "matricula_ausente": "Matrícula ausente",
        "matricula_invalida": "Matrícula inválida",
        "atraso_chegada_ausente": "Operado sem atraso de chegada",
        "chegada_programada_diverge": "Chegada programada diverge",
    },
    "anac": {
        "matricula_ausente": "Matrícula ausente",
        "matricula_divergente": "Matrícula divergente",
        "matricula_em_uma_ponta": "Matrícula em uma ponta só",
        "programado_do_rima": "Previsto vindo do RIMA",
        "horario_real_diverge": "Horário real diverge",
    },
}


def _base(tabela: pa.Table, indicadores: dict[str, str]) -> pa.Table:
    flags = tabela.column("quality_flags")
    colunas = {
        "mes": pa.array([d.strftime("%Y-%m") for d in tabela.column("operation_date_local").to_pylist()], pa.string()),
        "companhia": tabela.column("operator_code"),
        "aeroporto": pc.coalesce(tabela.column("origin_iata"), tabela.column("origin_airport_id")),
        "cancelado": pc.cast(pc.equal(tabela.column("status"), "cancelled"), pa.int64()),
        "desviado": pc.cast(pc.equal(tabela.column("status"), "diverted"), pa.int64()),
    }
    for flag in indicadores:
        colunas[flag] = _tem_flag(flags, flag)
    return pa.table(colunas)


def _tem_flag(flags: pa.ChunkedArray, flag: str) -> pa.Array:
    return pa.array([int(flag in (f or ())) for f in flags.to_pylist()], pa.int64())


def _agrupar(base: pa.Table, chave: str, indicadores: dict[str, str]) -> pa.Table:
    somas = ["cancelado", "desviado", *indicadores]
    g = base.group_by(chave).aggregate([("cancelado", "count"), *[(c, "sum") for c in somas]])
    g = g.rename_columns([n.removesuffix("_sum").replace("cancelado_count", "voos") for n in g.column_names])
    return g.sort_by([(chave, "ascending")])


def _pct(parte: int, total: int) -> str:
    return f"{100 * parte / total:.2f}%" if total else "—"


def _tabela_md(g: pa.Table, chave: str, titulo_chave: str, indicadores: dict[str, str]) -> list[str]:
    colunas = ["cancelado", "desviado", *indicadores]
    nomes = ["Cancelados", "Desviados", *indicadores.values()]
    linhas = [f"| {titulo_chave} | Voos | " + " | ".join(nomes) + " |", "|---|---:|" + "---:|" * len(nomes)]
    for r in g.to_pylist():
        linhas.append(f"| {r[chave]} | {r['voos']:,} | " + " | ".join(_pct(r[c], r["voos"]) for c in colunas) + " |")
    return linhas


def gerar(meses: list[Mes], pastas: Pastas, aeroportos_no_md: int = 25) -> Path:
    tabelas, quarentena, indicadores = [], {}, INDICADORES_POR_FONTE[pastas.fonte]
    for m in meses:
        caminho = caminho_silver(pastas, m)
        if not caminho.exists():
            raise FileNotFoundError(f"{caminho} não existe; rode `daedalus silver {pastas.fonte}` antes")
        tabelas.append(pq.read_table(caminho))
        stats = ler_json(caminho_estatisticas(pastas, m)) or {}
        quarentena[str(m)] = (stats.get("linhas_bronze", 0), stats.get("quarentena", {}))
    base = _base(pa.concat_tables(tabelas), indicadores)
    pasta = pastas.raiz / "reports" / pastas.fonte
    recortes = {"por_mes": ("mes", "Mês"), "por_companhia": ("companhia", "Companhia"), "por_aeroporto": ("aeroporto", "Origem")}
    grupos = {}
    for nome, (chave, _) in recortes.items():
        grupos[nome] = _agrupar(base, chave, indicadores)
        with escrita_atomica(pasta / f"completude_{nome}.csv") as tmp:
            pacsv.write_csv(grupos[nome], tmp)

    total = base.num_rows
    md = [
        f"# Completude da silver ({pastas.fonte.upper()})",
        "",
        f"Período: {meses[0]} a {meses[-1]} · {total:,} etapas na silver. Percentuais sobre as etapas de cada linha.",
        "Tabelas completas nos CSV ao lado deste arquivo.",
        "",
        "## Quarentena",
        "",
        "| Mês | Linhas no bronze | Em quarentena | Motivos |",
        "|---|---:|---:|---|",
    ]
    for mes, (bronze, motivos) in quarentena.items():
        n = sum(motivos.values())
        texto = ", ".join(f"{k}: {v:,}" for k, v in motivos.items()) or "—"
        md.append(f"| {mes} | {bronze:,} | {n:,} ({_pct(n, bronze)}) | {texto} |")
    md += ["", "## Por mês", "", *_tabela_md(grupos["por_mes"], "mes", "Mês", indicadores)]
    md += ["", "## Por companhia", "", *_tabela_md(grupos["por_companhia"], "companhia", "Companhia", indicadores)]
    aeroportos = grupos["por_aeroporto"].sort_by([("voos", "descending")]).slice(0, aeroportos_no_md)
    md += ["", f"## Por aeroporto de origem ({aeroportos_no_md} com mais voos)", ""]
    md += _tabela_md(aeroportos, "aeroporto", "Origem", indicadores)
    destino = pasta / "completude.md"
    with escrita_atomica(destino) as tmp:
        tmp.write_text("\n".join(md) + "\n", encoding="utf-8")
    return destino
