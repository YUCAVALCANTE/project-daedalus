"""Leitura da silver para previsão e grafo, com a mesma definição de voo nos dois países (ADR 0012).

O BTS só traz voos domésticos. Para a ANAC, ficam só os voos entre aeroportos brasileiros, e o ICAO ocupa as colunas de código
IATA, que é nulo em parte dos aeroportos.
"""

from __future__ import annotations

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from daedalus.ingestion import silver_anac
from daedalus.ingestion.bts import Mes, Pastas
from daedalus.ingestion.silver_bts import caminho_silver, fusos

BRASIL = r"^S[BDIJNSW]"  # prefixos ICAO dos aeródromos brasileiros
PONTAS = {"origin_iata": "origin_airport_id", "destination_iata": "destination_airport_id"}


def ler(pastas: Pastas, m: Mes, colunas: list[str]) -> pa.Table:
    caminho = caminho_silver(pastas, m)
    if not caminho.exists():
        raise FileNotFoundError(f"{caminho} não existe; rode `daedalus silver {pastas.fonte}` antes")
    if pastas.fonte == "bts":
        return pq.read_table(caminho, columns=colunas, partitioning=None)
    t = pq.read_table(caminho, columns=list(dict.fromkeys([*colunas, *PONTAS.values()])), partitioning=None)
    t = t.filter(pc.and_(*(pc.match_substring_regex(t[c], BRASIL) for c in PONTAS.values())))
    for iata, icao in PONTAS.items():
        if iata in colunas:
            t = t.set_column(t.schema.get_field_index(iata), iata, t[icao])
    return t.select(colunas)


def fuso(aeroporto: str) -> str:
    """Fuso IANA de um código IATA (BTS) ou ICAO (ANAC)."""
    if len(aeroporto) == 3:
        return fusos()[aeroporto]
    zona = silver_anac.fuso(aeroporto)
    if zona is None:
        raise KeyError(aeroporto)
    return zona.key
