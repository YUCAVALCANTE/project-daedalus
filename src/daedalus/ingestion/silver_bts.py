"""Camada silver do BTS: etapas de voo no modelo canônico (`flight_leg`), com horários em UTC.

Regras (docs/data_dictionary/bts.md):

- O horário local vem do fuso IANA do aeroporto (pacote `airportsdata`, versão registrada nos metadados do Parquet).
- `2400` é meia-noite do dia seguinte. A partida programada é `FlightDate` + `CRSDepTime` no fuso da origem; a chegada
  programada é a partida mais `CRSElapsedTime`, e os horários reais são os programados mais `DepDelay`/`ArrDelay`. Assim a
  virada de dia e a troca de fuso ficam corretas sem adivinhar datas; os horários locais do BTS servem de conferência.
- Horário local inexistente (salto do horário de verão), aeroporto sem fuso conhecido, horário ilegível, chegada antes da
  partida e chave duplicada vão para a **quarentena**, com o motivo. Nada é corrigido em silêncio.
- Cancelado ou desviado não é voo normal: não recebe chegada nem atraso de chegada. Matrícula ausente fica nula, com flag.
"""

from __future__ import annotations

import importlib.metadata
import re
from collections import Counter
from datetime import date, datetime, timedelta
from functools import cache
from zoneinfo import ZoneInfo

import airportsdata
import pyarrow as pa
import pyarrow.parquet as pq

from daedalus.ingestion.bts import FONTE, Mes, Pastas
from daedalus.storage.arquivos import escrita_atomica, gravar_json, ler_json

VERSAO_REGRAS = "0.1.1"
UTC_TZ = ZoneInfo("UTC")
MATRICULA = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,9}$")
HHMM = re.compile(r"^\d{3,4}$")

TS = pa.timestamp("ms", tz="UTC")  # Parquet não tem segundos; ms é o menor passo exato
CAUSAS = ("carrier", "weather", "nas", "security", "late_aircraft")
SCHEMA_SILVER = pa.schema(
    [
        ("flight_id", pa.string()),
        ("source_id", pa.string()),
        ("airline_id", pa.string()),
        ("operator_code", pa.string()),
        ("flight_number", pa.int32()),
        ("aircraft_id", pa.string()),
        ("aircraft_registration", pa.string()),
        ("origin_airport_id", pa.string()),
        ("origin_iata", pa.string()),
        ("destination_airport_id", pa.string()),
        ("destination_iata", pa.string()),
        ("operation_date_local", pa.date32()),
        ("scheduled_dep_utc", TS),
        ("scheduled_arr_utc", TS),
        ("actual_dep_utc", TS),
        ("actual_arr_utc", TS),
        ("departure_delay_min", pa.float64()),
        ("arrival_delay_min", pa.float64()),
        ("taxi_out_min", pa.float64()),
        ("taxi_in_min", pa.float64()),
        ("status", pa.string()),
        ("cancellation_code", pa.string()),
        ("delay_cause_min", pa.struct([(c, pa.float64()) for c in CAUSAS])),
        ("quality_flags", pa.list_(pa.string())),
    ]
)
SCHEMA_QUARENTENA = pa.schema([("motivo", pa.string()), ("linha_bronze", pa.int64()), ("registro", pa.string())])


# Códigos que o BTS usa no período pesquisado e que o `airportsdata` não lista mais. O código IATA de um aeroporto pode
# mudar com o tempo; o pacote só traz o atual. Só entra aqui o que for conferido, com a fonte.
FUSOS_HISTORICOS = {
    # Palm Beach International (BTS AirportID 14027): o airportsdata 2026-12 o lista como DJT/KDJT depois da mudança de
    # nome; os dados do BTS de 2023–2025 usam PBI. Mesmas coordenadas (26.68, -80.10), fuso America/New_York.
    "PBI": "America/New_York",
}


@cache
def fusos() -> dict[str, str]:
    tabela = {codigo: a["tz"] for codigo, a in airportsdata.load("IATA").items() if a.get("tz")}
    return {**FUSOS_HISTORICOS, **tabela}


def versao_fusos() -> str:
    return importlib.metadata.version("airportsdata")


class Quarentena(Exception):
    def __init__(self, motivo: str):
        super().__init__(motivo)
        self.motivo = motivo


def minutos_do_dia(hhmm: str | None) -> int | None:
    """`"0905"` → 545; `"2400"` → 1440 (meia-noite do dia seguinte). Valor ausente → None; ilegível → Quarentena."""
    if hhmm is None:
        return None
    if not HHMM.match(hhmm):
        raise Quarentena("horario_ilegivel")
    h, m = divmod(int(hhmm), 100)
    if m > 59 or h > 24 or (h == 24 and m != 0):
        raise Quarentena("horario_ilegivel")
    return h * 60 + m


@cache
def local_para_utc(tz: str, dia: date, minutos: int) -> tuple[datetime, str | None]:
    """Converte data local + minutos do dia em UTC. Devolve (instante, flag) ou levanta Quarentena se não existir."""
    zona = ZoneInfo(tz)
    ingenuo = datetime(dia.year, dia.month, dia.day) + timedelta(minutes=minutos)
    cedo, tarde = ingenuo.replace(tzinfo=zona, fold=0), ingenuo.replace(tzinfo=zona, fold=1)
    if cedo.utcoffset() != tarde.utcoffset():
        # Ou o horário se repete (volta do horário de verão) ou não existe (salto). Ida e volta distingue os dois.
        if cedo.astimezone(UTC_TZ).astimezone(zona).replace(tzinfo=None) != ingenuo:
            raise Quarentena("horario_local_inexistente")
        return cedo.astimezone(UTC_TZ), "horario_local_ambiguo"
    return cedo.astimezone(UTC_TZ), None


def _hhmm_local(instante: datetime, tz: str) -> int:
    local = instante.astimezone(ZoneInfo(tz))
    return local.hour * 60 + local.minute


def _confere(instante: datetime | None, hhmm: str | None, tz: str) -> bool:
    """Confere o horário calculado com o horário local informado pelo BTS (2400 ≡ 0000)."""
    if instante is None or hhmm is None:
        return True
    try:
        informado = minutos_do_dia(hhmm)
    except Quarentena:
        return False
    return _hhmm_local(instante, tz) == informado % 1440


def _mais(instante: datetime | None, minutos: float | None) -> datetime | None:
    return None if instante is None or minutos is None else instante + timedelta(minutes=minutos)


def transformar_linha(r: dict) -> dict:
    """Uma linha bronze → uma linha silver. Levanta Quarentena com o motivo quando a linha não pode ser confiada."""
    tzs = fusos()
    tz_o, tz_d = tzs.get(r["Origin"]), tzs.get(r["Dest"])
    if tz_o is None or tz_d is None:
        raise Quarentena("aeroporto_sem_fuso")
    flags = []
    dia = r["FlightDate"]
    m_dep = minutos_do_dia(r["CRSDepTime"])
    if m_dep is None:
        raise Quarentena("partida_programada_ausente")
    if r["CRSDepTime"] == "2400" or r["CRSArrTime"] == "2400":
        flags.append("horario_2400")
    dep_prog, flag = local_para_utc(tz_o, dia, m_dep)
    if flag:
        flags.append(flag)
    if r["CRSElapsedTime"] is None or r["CRSElapsedTime"] <= 0:
        raise Quarentena("duracao_programada_invalida")
    arr_prog = _mais(dep_prog, r["CRSElapsedTime"])
    if not _confere(arr_prog, r["CRSArrTime"], tz_d):
        flags.append("chegada_programada_diverge")

    cancelado, desviado = r["Cancelled"] == 1, r["Diverted"] == 1
    status = "cancelled" if cancelado else "diverted" if desviado else "operated"
    atraso_dep = r["DepDelay"]
    atraso_arr = None if cancelado or desviado else r["ArrDelay"]
    dep_real = _mais(dep_prog, atraso_dep)
    arr_real = _mais(arr_prog, atraso_arr)
    if not _confere(dep_real, r["DepTime"], tz_o):
        flags.append("partida_real_diverge")
    if not _confere(arr_real, r["ArrTime"], tz_d):
        flags.append("chegada_real_diverge")
    if dep_real is None and r["DepTime"] is not None:
        flags.append("partida_real_sem_atraso")
    if status == "operated" and atraso_arr is None:
        flags.append("atraso_chegada_ausente")
    if dep_real and arr_real and arr_real <= dep_real:
        raise Quarentena("chegada_antes_da_partida")

    cauda = (r["Tail_Number"] or "").strip().upper() or None
    if cauda is None:
        flags.append("matricula_ausente")
    elif not MATRICULA.match(cauda):
        flags.append("matricula_invalida")
        cauda = None
    try:
        numero = int(r["Flight_Number_Reporting_Airline"])
    except (TypeError, ValueError):
        raise Quarentena("numero_de_voo_ilegivel") from None
    if not 1 <= numero <= 9999:
        raise Quarentena("numero_de_voo_ilegivel")

    causas = [r["CarrierDelay"], r["WeatherDelay"], r["NASDelay"], r["SecurityDelay"], r["LateAircraftDelay"]]
    codigo = r["CancellationCode"] if cancelado else None
    return {
        "flight_id": f"bts:{dia.isoformat()}:{r['Reporting_Airline']}:{numero}:{r['Origin']}:{r['CRSDepTime']}",
        "source_id": FONTE,
        "airline_id": r["DOT_ID_Reporting_Airline"],
        "operator_code": r["Reporting_Airline"],
        "flight_number": numero,
        "aircraft_id": cauda,
        "aircraft_registration": cauda,
        "origin_airport_id": r["OriginAirportID"],
        "origin_iata": r["Origin"],
        "destination_airport_id": r["DestAirportID"],
        "destination_iata": r["Dest"],
        "operation_date_local": dia,
        "scheduled_dep_utc": dep_prog,
        "scheduled_arr_utc": arr_prog,
        "actual_dep_utc": dep_real,
        "actual_arr_utc": arr_real,
        "departure_delay_min": atraso_dep,
        "arrival_delay_min": atraso_arr,
        "taxi_out_min": r["TaxiOut"],
        "taxi_in_min": None if cancelado or desviado else r["TaxiIn"],
        "status": status,
        "cancellation_code": codigo if codigo in ("A", "B", "C", "D") else None,
        "delay_cause_min": None if all(c is None for c in causas) else dict(zip(CAUSAS, causas, strict=True)),
        "quality_flags": sorted(set(flags)),
    }


def caminho_silver(pastas: Pastas, m: Mes):
    return pastas.raiz / "silver" / "flight_leg" / f"fonte={pastas.fonte}" / f"ano={m.ano}" / f"mes={m.mes:02d}" / "parte.parquet"


def caminho_quarentena(pastas: Pastas, m: Mes):
    return pastas.raiz / "quarantine" / pastas.fonte / f"{m}.parquet"


def caminho_estatisticas(pastas: Pastas, m: Mes):
    return pastas.raiz / "reports" / pastas.fonte / "silver" / f"{m}.json"


def silver_mes(m: Mes, pastas: Pastas) -> tuple[str, dict]:
    """Gera a silver do mês a partir do Parquet bronze. Pula se bronze, regras e fusos não mudaram."""
    bronze = pastas.parquet(m)
    if not bronze.exists():
        raise FileNotFoundError(f"{bronze} não existe; rode `daedalus ingest bts` antes")
    origem = (pq.read_schema(bronze).metadata or {}).get(b"daedalus.sha256_origem", b"").decode()
    chave = {"sha256_origem": origem, "versao_regras": VERSAO_REGRAS, "versao_fusos": versao_fusos()}
    destino, caminho_stats = caminho_silver(pastas, m), caminho_estatisticas(pastas, m)
    anteriores = ler_json(caminho_stats)
    if destino.exists() and anteriores and anteriores.get("chave") == chave:
        return "em_dia", anteriores

    linhas, quarentena, vistos = [], [], set()
    for i, r in enumerate(pq.read_table(bronze).to_pylist()):
        try:
            s = transformar_linha(r)
            if s["flight_id"] in vistos:
                raise Quarentena("chave_duplicada")
        except Quarentena as q:
            quarentena.append({"motivo": q.motivo, "linha_bronze": i, "registro": repr(r)})
            continue
        vistos.add(s["flight_id"])
        linhas.append(s)

    metadados = {
        "daedalus.fonte": FONTE,
        "daedalus.periodo": str(m),
        "daedalus.sha256_origem": origem,
        "daedalus.versao_regras": VERSAO_REGRAS,
        "daedalus.versao_fusos": f"airportsdata {versao_fusos()}",
    }
    tabela = pa.Table.from_pylist(linhas, schema=SCHEMA_SILVER).replace_schema_metadata(metadados)
    with escrita_atomica(destino) as tmp:
        pq.write_table(tabela, tmp, compression="zstd")
    with escrita_atomica(caminho_quarentena(pastas, m)) as tmp:
        pq.write_table(pa.Table.from_pylist(quarentena, schema=SCHEMA_QUARENTENA), tmp, compression="zstd")
    stats = {
        "chave": chave,
        "periodo": str(m),
        "linhas_bronze": len(linhas) + len(quarentena),
        "linhas_silver": len(linhas),
        "quarentena": dict(sorted(Counter(q["motivo"] for q in quarentena).items())),
        "flags": dict(sorted(Counter(f for s in linhas for f in s["quality_flags"]).items())),
    }
    gravar_json(caminho_stats, stats)
    return "gerado", stats
