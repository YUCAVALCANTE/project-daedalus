"""Ingestão do BTS Reporting Carrier On-Time Performance, um mês por vez.

Duas etapas, ambas idempotentes:

1. `baixar_mes`: baixa o ZIP mensal original para `bronze/bts/zip/` e grava o manifesto (URL, data de aquisição, SHA-256,
   tamanho, licença) em `manifests/bts/`. Se o arquivo já existe e o hash confere com o manifesto, nada é baixado. Se o
   BTS republicar o mês com outro conteúdo, a execução para e avisa, em vez de sobrescrever em silêncio.
2. `converter_mes`: lê o CSV de dentro do ZIP e grava uma cópia fiel e tipada das colunas usadas em
   `bronze/bts/parquet/ano=AAAA/mes=MM/parte.parquet`. Horários continuam como texto (`"2400"` e zeros à esquerda são
   preservados); a conversão para UTC é trabalho da camada silver.
"""

from __future__ import annotations

import re
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

from daedalus.storage.arquivos import escrita_atomica, gravar_json, ler_json, sha256_arquivo

FONTE = "bts_reporting_carrier_on_time"
LICENCA = "Domínio público (obra do governo federal dos EUA, 17 U.S.C. § 105)"
VERSAO_SCHEMA_BRONZE = "1"
URL_BASE = "https://transtats.bts.gov/PREZIP/On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{ano}_{mes}.zip"
TAMANHO_MAXIMO_ZIP = 1 << 30  # 1 GiB; um mês do BTS tem ~30–40 MB
TAMANHO_MAXIMO_CSV = 4 << 30  # proteção contra ZIP malformado

# Colunas do BTS usadas pelo projeto e o tipo na camada bronze (ver docs/data_dictionary/bts.md).
TEXTO, REAL, DATA = pa.string(), pa.float64(), pa.date32()
COLUNAS: dict[str, pa.DataType] = {
    "FlightDate": DATA,
    "Reporting_Airline": TEXTO,
    "DOT_ID_Reporting_Airline": TEXTO,
    "IATA_CODE_Reporting_Airline": TEXTO,
    "Tail_Number": TEXTO,
    "Flight_Number_Reporting_Airline": TEXTO,
    "OriginAirportID": TEXTO,
    "Origin": TEXTO,
    "DestAirportID": TEXTO,
    "Dest": TEXTO,
    "CRSDepTime": TEXTO,
    "DepTime": TEXTO,
    "DepDelay": REAL,
    "TaxiOut": REAL,
    "WheelsOff": TEXTO,
    "WheelsOn": TEXTO,
    "TaxiIn": REAL,
    "CRSArrTime": TEXTO,
    "ArrTime": TEXTO,
    "ArrDelay": REAL,
    "Cancelled": REAL,
    "CancellationCode": TEXTO,
    "Diverted": REAL,
    "CRSElapsedTime": REAL,
    "ActualElapsedTime": REAL,
    "Distance": REAL,
    "CarrierDelay": REAL,
    "WeatherDelay": REAL,
    "NASDelay": REAL,
    "SecurityDelay": REAL,
    "LateAircraftDelay": REAL,
}


class ErroIngestao(RuntimeError):
    """Falha que exige decisão humana (arquivo mudou na fonte, ZIP inválido, coluna ausente)."""


@dataclass(frozen=True)
class Mes:
    ano: int
    mes: int

    def __post_init__(self):
        if not (1987 <= self.ano <= 2100 and 1 <= self.mes <= 12):
            raise ValueError(f"mês inválido: {self.ano}-{self.mes}")

    @classmethod
    def de_texto(cls, texto: str) -> Mes:
        m = re.fullmatch(r"(\d{4})-(\d{2})", texto)
        if not m:
            raise ValueError(f"use AAAA-MM: {texto!r}")
        return cls(int(m[1]), int(m[2]))

    def __str__(self) -> str:
        return f"{self.ano}-{self.mes:02d}"

    def seguinte(self) -> Mes:
        return Mes(self.ano + self.mes // 12, self.mes % 12 + 1)


def meses(inicio: Mes, fim: Mes) -> list[Mes]:
    if (fim.ano, fim.mes) < (inicio.ano, inicio.mes):
        raise ValueError(f"fim {fim} antes do início {inicio}")
    lista, atual = [], inicio
    while (atual.ano, atual.mes) <= (fim.ano, fim.mes):
        lista.append(atual)
        atual = atual.seguinte()
    return lista


@dataclass(frozen=True)
class Pastas:
    """Layout dos dados a partir de uma raiz (por padrão `data/`). `fonte` separa silver, rotações e relatórios por país."""

    raiz: Path
    fonte: str = "bts"

    def zip(self, m: Mes) -> Path:
        return self.raiz / "bronze" / "bts" / "zip" / f"{m}.zip"

    def manifesto(self, m: Mes) -> Path:
        return self.raiz / "manifests" / "bts" / f"{m}.json"

    def parquet(self, m: Mes) -> Path:
        return self.raiz / "bronze" / "bts" / "parquet" / f"ano={m.ano}" / f"mes={m.mes:02d}" / "parte.parquet"


def url_do_mes(m: Mes) -> str:
    return URL_BASE.format(ano=m.ano, mes=m.mes)


Baixador = Callable[[str, Path], None]


def baixar_https(url: str, destino: Path) -> None:
    """Baixa `url` (só HTTPS) para `destino`, recusando arquivos maiores que o limite."""
    if not url.startswith("https://"):
        raise ErroIngestao(f"só HTTPS: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "daedalus-aviation (pesquisa aberta)"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(destino, "wb") as f:  # esquema conferido acima
        lidos = 0
        while bloco := resp.read(1 << 20):
            lidos += len(bloco)
            if lidos > TAMANHO_MAXIMO_ZIP:
                raise ErroIngestao(f"arquivo maior que {TAMANHO_MAXIMO_ZIP} bytes: {url}")
            f.write(bloco)
        # `read(n)` não acusa conexão cortada: sem esta conferência, um arquivo pela metade viraria manifesto.
        esperado = resp.headers.get("Content-Length")
        if esperado is not None and lidos != int(esperado):
            raise ErroIngestao(f"download incompleto: {lidos} de {esperado} bytes em {url}")


def _agora() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def baixar_mes(m: Mes, pastas: Pastas, baixador: Baixador = baixar_https, offline: bool = False) -> tuple[str, dict]:
    """Garante o ZIP original e o manifesto do mês. Devolve (situação, manifesto); situação é `baixado` ou `em_dia`."""
    zip_, caminho_manifesto = pastas.zip(m), pastas.manifesto(m)
    manifesto = ler_json(caminho_manifesto)
    if zip_.exists():
        sha = sha256_arquivo(zip_)
        if manifesto and manifesto["sha256"] == sha:
            return "em_dia", manifesto
        if manifesto:
            raise ErroIngestao(f"{zip_} não confere com o manifesto ({sha} ≠ {manifesto['sha256']}); apague um dos dois")
        # ZIP colocado à mão (ex.: baixado pelo navegador): registra o manifesto sem baixar de novo.
        _conferir_zip(zip_)
        situacao = "registrado"
    else:
        if offline:
            raise ErroIngestao(f"{zip_} não existe e o modo offline está ligado")
        with escrita_atomica(zip_) as tmp:
            baixador(url_do_mes(m), tmp)
            _conferir_zip(tmp)
            sha = sha256_arquivo(tmp)
            if manifesto and manifesto["sha256"] != sha:
                raise ErroIngestao(
                    f"o BTS publicou {m} com conteúdo diferente do manifesto ({sha} ≠ {manifesto['sha256']}). "
                    "Revise a mudança e apague o manifesto antigo para aceitar a nova versão."
                )
        situacao = "baixado"
    if manifesto and manifesto["sha256"] == sha:
        return situacao, manifesto
    manifesto = {
        "fonte": FONTE,
        "periodo": str(m),
        "url": url_do_mes(m),
        "adquirido_em": _agora(),
        "sha256": sha,
        "tamanho_bytes": zip_.stat().st_size,
        "licenca": LICENCA,
        "versao_schema_bronze": VERSAO_SCHEMA_BRONZE,
    }
    gravar_json(caminho_manifesto, manifesto)
    return situacao, manifesto


def _membro_csv(zf: zipfile.ZipFile) -> zipfile.ZipInfo:
    csvs = [i for i in zf.infolist() if i.filename.lower().endswith(".csv") and "/" not in i.filename.strip("/")]
    if len(csvs) != 1:
        raise ErroIngestao(f"esperado exatamente um CSV na raiz do ZIP, encontrados: {[i.filename for i in csvs]}")
    if csvs[0].file_size > TAMANHO_MAXIMO_CSV:
        raise ErroIngestao(f"CSV descompactado grande demais: {csvs[0].file_size} bytes")
    return csvs[0]


def _conferir_zip(caminho: Path) -> None:
    try:
        with zipfile.ZipFile(caminho) as zf:
            _membro_csv(zf)
    except zipfile.BadZipFile as e:
        raise ErroIngestao(f"o arquivo baixado não é um ZIP válido: {e}") from e


def ler_csv_do_zip(zip_: Path) -> pa.Table:
    with zipfile.ZipFile(zip_) as zf, zf.open(_membro_csv(zf)) as f:
        cabecalho = f.readline().decode("utf-8-sig")
    presentes = {c.strip().strip('"') for c in cabecalho.split(",")}
    faltando = [c for c in COLUNAS if c not in presentes]
    if faltando:
        raise ErroIngestao(f"colunas ausentes no CSV do BTS: {faltando}")
    with zipfile.ZipFile(zip_) as zf, zf.open(_membro_csv(zf)) as f:
        return pacsv.read_csv(
            f,
            convert_options=pacsv.ConvertOptions(
                column_types=COLUNAS, include_columns=list(COLUNAS), strings_can_be_null=True, null_values=[""]
            ),
        )


def converter_mes(m: Mes, pastas: Pastas, manifesto: dict) -> tuple[str, int]:
    """Grava o Parquet bronze do mês. Devolve (situação, linhas); pula se já foi gerado a partir do mesmo ZIP."""
    destino = pastas.parquet(m)
    if destino.exists():
        meta = pq.read_schema(destino).metadata or {}
        if meta.get(b"daedalus.sha256_origem", b"").decode() == manifesto["sha256"]:
            return "em_dia", pq.read_metadata(destino).num_rows
    tabela = ler_csv_do_zip(pastas.zip(m))
    datas = tabela.column("FlightDate")
    fora = pc.sum(pc.or_(pc.not_equal(pc.year(datas), m.ano), pc.not_equal(pc.month(datas), m.mes))).as_py()
    if fora:
        raise ErroIngestao(f"{fora} linhas com FlightDate fora de {m}")
    tabela = tabela.replace_schema_metadata(
        {
            "daedalus.fonte": FONTE,
            "daedalus.periodo": str(m),
            "daedalus.sha256_origem": manifesto["sha256"],
            "daedalus.versao_schema_bronze": VERSAO_SCHEMA_BRONZE,
        }
    )
    with escrita_atomica(destino) as tmp:
        pq.write_table(tabela, tmp, compression="zstd")
    return "convertido", tabela.num_rows


def ingerir(
    inicio: Mes, fim: Mes, raiz: Path, baixador: Baixador = baixar_https, offline: bool = False, avisar=print
) -> list[dict]:
    """Baixa e converte cada mês do intervalo; devolve um resumo por mês."""
    pastas, resumo = Pastas(raiz), []
    for m in meses(inicio, fim):
        situacao_zip, manifesto = baixar_mes(m, pastas, baixador, offline)
        situacao_pq, linhas = converter_mes(m, pastas, manifesto)
        item = {"periodo": str(m), "zip": situacao_zip, "parquet": situacao_pq, "linhas": linhas, "sha256": manifesto["sha256"]}
        avisar(f"{m}: zip {situacao_zip}, parquet {situacao_pq}, {linhas} linhas, sha256 {manifesto['sha256'][:12]}…")
        resumo.append(item)
    return resumo


__all__ = [
    "COLUNAS",
    "ErroIngestao",
    "Mes",
    "Pastas",
    "baixar_mes",
    "converter_mes",
    "ingerir",
    "meses",
    "url_do_mes",
    "sha256_arquivo",
]
