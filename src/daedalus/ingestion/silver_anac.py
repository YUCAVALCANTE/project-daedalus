"""Camada silver do Brasil: etapas de voo no modelo canônico (`flight_leg`), com horários em UTC (v0.5.1, etapa 2).

A base é o VRA (uma linha por voo). A Movimentação Aeroportuária (RIMA) entra com o que o VRA não tem: matrícula, táxi e, nos
voos sem horário previsto, o previsto informado pelos aeroportos. Regras (docs/data_dictionary/anac.md):

- O VRA está em horário de Brasília e o RIMA, no horário local do aeroporto; os dois são convertidos para UTC antes da junção.
- A junção exige companhia, número e aeroporto iguais e o previsto mais próximo em até 3 h (o real, se faltar o previsto).
  Cada registro do RIMA serve a um voo só. A decolagem é procurada na origem e o pouso, no destino.
- Se a decolagem e o pouso trazem matrículas diferentes, a matrícula fica nula, com flag: nenhuma das duas é escolhida.
- O previsto do RIMA só vale se a duração prevista ficar a até 60 min da real.
- Horários reais são os do VRA, para todos os voos; os do RIMA servem de conferência (flag quando diferem mais de 15 min).
- Voo que teria saído ou chegado mais de 12 h antes ou 72 h depois do previsto tem a data prevista errada na origem (em geral,
  um dia a mais perto da meia-noite) e vai para a quarentena: a data não é corrigida.
- Linha sem horário previsto nas duas fontes, com horário impossível, repetida ou fora do mês vai para a **quarentena**.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo

import airportsdata
import pyarrow as pa
import pyarrow.parquet as pq

from daedalus.data_quality.viabilidade_anac import instante, matricula_valida
from daedalus.ingestion import anac
from daedalus.ingestion.bts import ErroIngestao, Mes, Pastas, meses
from daedalus.ingestion.silver_bts import (
    SCHEMA_QUARENTENA,
    SCHEMA_SILVER,
    UTC_TZ,
    Quarentena,
    caminho_estatisticas,
    caminho_quarentena,
    caminho_silver,
    versao_fusos,
)
from daedalus.storage.arquivos import escrita_atomica, gravar_json, ler_json

FONTE = "anac_vra"
VERSAO_REGRAS = "0.1.0"
RECORTE = Mes(2022, 4), Mes(2024, 12)  # ADR 0009
BRASILIA = ZoneInfo("America/Sao_Paulo")
JANELA = timedelta(hours=3)
TOLERANCIA_REAL = timedelta(minutes=15)
TOLERANCIA_DURACAO_MIN = 60
ATRASO_POSSIVEL_MIN = -720, 4320  # fora de −12 h a +72 h, a data prevista é que está errada
TAXI_MAXIMO_MIN = 180
COLUNAS_VRA = (*anac.COLUNAS[anac.VRA], "Código Autorização (DI)")
COLUNAS_MOVIMENTACAO = (*anac.COLUNAS[anac.MOVIMENTACAO], "NR_VOO_OUTRO_AEROPORTO", "DT_TOQUE", "HH_TOQUE")

# Aeródromos que aparecem no recorte e que o `airportsdata` não lista por este código (vários trocaram de código há pouco).
# Município e UF conferidos na lista de aeródromos públicos da ANAC (15/12/2026); o fuso é o da UF.
FUSOS_ADICIONAIS = {
    "SBSI": "America/Cuiaba",  # Sinop, MT
    "SBSO": "America/Cuiaba",  # Sorriso, MT
    "SBRD": "America/Cuiaba",  # Rondonópolis, MT
    "SDH2": "America/Cuiaba",  # Porto Alegre do Norte, MT
    "SBJI": "America/Porto_Velho",  # Ji-Paraná, RO
    "SBUY": "America/Manaus",  # Porto Urucu, Coari, AM; privado, fora da lista; mesma pista do código antigo SWUY
    "SBPO": "America/Sao_Paulo",  # Pato Branco, PR
    "SBPG": "America/Sao_Paulo",  # Ponta Grossa, PR
    "SBMI": "America/Sao_Paulo",  # Maricá, RJ
    "SNBA": "America/Sao_Paulo",  # Barretos, SP
    "SBAC": "America/Fortaleza",  # Aracati, CE
    "SWBE": "America/Fortaleza",  # São Benedito, CE
    "SN6L": "America/Fortaleza",  # Sobral, CE
    "SDIY": "America/Bahia",  # Feira de Santana, BA
}


@cache
def _aeroportos() -> dict[str, dict]:
    return airportsdata.load("ICAO")


@cache
def fuso(icao: str) -> ZoneInfo | None:
    nome = FUSOS_ADICIONAIS.get(icao) or _aeroportos().get(icao, {}).get("tz")
    return ZoneInfo(nome) if nome else None


@cache
def iata(icao: str) -> str | None:
    return _aeroportos().get(icao, {}).get("iata") or None


def _utc(local: datetime | None, zona: ZoneInfo) -> datetime | None:
    # O Brasil não tem horário de verão no recorte, então a conversão nunca é ambígua.
    return None if local is None else local.replace(tzinfo=zona).astimezone(UTC_TZ)


def _digitos(texto: str) -> str:
    return re.sub(r"\D", "", texto).lstrip("0")


def _minutos(fim: datetime | None, inicio: datetime | None) -> float | None:
    return None if fim is None or inicio is None else (fim - inicio).total_seconds() / 60


@dataclass(frozen=True)
class Movimento:
    outro: str
    matricula: str
    previsto: datetime | None
    calco: datetime | None
    toque: datetime | None


Indice = dict[tuple[str, str, str, str], list[Movimento]]


def indexar(linhas: Iterable[dict[str, str]], indice: Indice | None = None, dias: set[str] | None = None) -> Indice:
    """Índice (tipo, companhia, número, aeroporto) → movimentos em UTC. `dias` limita às datas previstas ou de calço dadas."""
    indice = defaultdict(list) if indice is None else indice
    for r in linhas:
        if dias is not None and r["DT_PREVISTO"][:10] not in dias and r["DT_CALCO"][:10] not in dias:
            continue
        aeroporto, marca = r["NR_AEROPORTO_REFERENCIA"], r["NR_AERONAVE_MARCAS"].upper()
        numero, zona = _digitos(r["NR_VOO_NUMERO"]), fuso(aeroporto)
        if not numero or zona is None or not matricula_valida(marca):
            continue
        previsto, calco, toque = (_utc(instante(f"{r[f'DT_{c}']} {r[f'HH_{c}']}"), zona) for c in ("PREVISTO", "CALCO", "TOQUE"))
        chave = (r["NR_MOVIMENTO_TIPO"], r["NR_AERONAVE_OPERADOR"], numero, aeroporto)
        indice[chave].append(Movimento(r["NR_VOO_OUTRO_AEROPORTO"], marca, previsto, calco, toque))
    return indice


def _pontas(r: dict[str, str]):
    numero = _digitos(r["Número Voo"])
    for tipo, aqui, outro, horario in (("D", "Origem", "Destino", "Partida"), ("P", "Destino", "Origem", "Chegada")):
        yield (
            tipo,
            (tipo, r["ICAO Empresa Aérea"], numero, r[f"ICAO Aeródromo {aqui}"]),
            r[f"ICAO Aeródromo {outro}"],
            _utc(instante(r[f"{horario} Prevista"]), BRASILIA),
            _utc(instante(r[f"{horario} Real"]), BRASILIA),
        )


def juntar(voos: list[dict[str, str]], indice: Indice) -> dict[tuple[int, str], Movimento]:
    """Para cada (posição do voo, tipo), o movimento correspondente. Pares mais próximos são ligados primeiro, um para um."""
    candidatos = []
    for i, r in enumerate(voos):
        if r["Situação Voo"].upper() != "REALIZADO":
            continue
        for tipo, chave, outro, previsto, real in _pontas(r):
            for k, m in enumerate(indice.get(chave, ())):
                a, b = (previsto, m.previsto) if previsto and m.previsto else (real, m.calco)
                if a and b and abs(a - b) <= JANELA:
                    candidatos.append((m.outro != outro, abs(a - b), i, tipo, chave, k))
    ligados, usados = {}, set()
    for _, _, i, tipo, chave, k in sorted(candidatos):
        if (i, tipo) not in ligados and (chave, k) not in usados:
            ligados[i, tipo] = indice[chave][k]
            usados.add((chave, k))
    return ligados


def transformar(r: dict[str, str], m: Mes, saida: Movimento | None, pouso: Movimento | None) -> dict:
    """Uma linha do VRA e seus movimentos → uma linha silver. Levanta Quarentena com o motivo."""
    origem, destino, companhia = r["ICAO Aeródromo Origem"], r["ICAO Aeródromo Destino"], r["ICAO Empresa Aérea"]
    situacao = r["Situação Voo"].upper()
    if situacao not in ("REALIZADO", "CANCELADO"):
        raise Quarentena("situacao_desconhecida")
    operado, flags = situacao == "REALIZADO", []
    zona = fuso(origem)
    if zona is None or fuso(destino) is None:
        raise Quarentena("aeroporto_sem_fuso")
    digitos = _digitos(r["Número Voo"])
    if not digitos or len(digitos) > 4:
        raise Quarentena("numero_de_voo_ilegivel")
    if not r["Número Voo"].isdigit():
        flags.append("numero_com_letra")

    (_, _, _, dep_prog, dep_real), (_, _, _, arr_prog, arr_real) = _pontas(r)
    referencia = dep_prog or dep_real
    if referencia is None:
        raise Quarentena("partida_programada_ausente")
    local = referencia.astimezone(BRASILIA)
    if (local.year, local.month) != (m.ano, m.mes):
        raise Quarentena("fora_do_mes")
    if dep_prog is None or arr_prog is None:
        dep_prog, arr_prog = saida and saida.previsto, pouso and pouso.previsto
        if dep_prog is None or arr_prog is None:
            raise Quarentena("partida_programada_ausente")
        # O previsto do pouso às vezes é o de outra etapa do mesmo número; a duração prevista tem de lembrar a real.
        prevista, real = _minutos(arr_prog, dep_prog), _minutos(arr_real, dep_real)
        if real is None or abs(prevista - real) > TOLERANCIA_DURACAO_MIN:
            raise Quarentena("programado_do_rima_incoerente")
        flags.append("programado_do_rima")
    if arr_prog <= dep_prog:
        raise Quarentena("duracao_programada_invalida")
    if not operado:
        dep_real = arr_real = None
    elif dep_real is None or arr_real is None:
        flags.append("horario_real_ausente")
    elif arr_real <= dep_real:
        raise Quarentena("chegada_antes_da_partida")
    atraso_dep, atraso_arr = _minutos(dep_real, dep_prog), _minutos(arr_real, arr_prog)
    atrasos = [a for a in (atraso_dep, atraso_arr) if a is not None]
    if any(not ATRASO_POSSIVEL_MIN[0] <= a <= ATRASO_POSSIVEL_MIN[1] for a in atrasos):
        raise Quarentena("previsto_incompativel_com_real")
    if any(not -120 <= a <= 1440 for a in atrasos):
        flags.append("atraso_fora_do_comum")

    matricula, taxi_out, taxi_in = None, None, None
    if operado:
        marcas = {x.matricula for x in (saida, pouso) if x}
        if len(marcas) == 1:
            matricula = marcas.pop()
            if saida is None or pouso is None:
                flags.append("matricula_em_uma_ponta")
        else:
            flags.append("matricula_divergente" if marcas else "matricula_ausente")
        for real, movimento in ((dep_real, saida), (arr_real, pouso)):
            if real and movimento and movimento.calco and abs(real - movimento.calco) > TOLERANCIA_REAL:
                flags.append("horario_real_diverge")
        taxi_out = _taxi(saida and saida.toque, saida and saida.calco)
        taxi_in = _taxi(pouso and pouso.calco, pouso and pouso.toque)
    return {
        "flight_id": f"anac:{local.date().isoformat()}:{companhia}:{r['Número Voo']}:{origem}:{dep_prog:%d%H%M}",
        "source_id": FONTE,
        "airline_id": companhia,
        "operator_code": companhia,
        "flight_number": int(digitos),
        "aircraft_id": matricula,
        "aircraft_registration": matricula,
        "origin_airport_id": origem,
        "origin_iata": iata(origem),
        "destination_airport_id": destino,
        "destination_iata": iata(destino),
        "operation_date_local": dep_prog.astimezone(zona).date(),
        "scheduled_dep_utc": dep_prog,
        "scheduled_arr_utc": arr_prog,
        "actual_dep_utc": dep_real,
        "actual_arr_utc": arr_real,
        "departure_delay_min": atraso_dep,
        "arrival_delay_min": atraso_arr,
        "taxi_out_min": taxi_out,
        "taxi_in_min": taxi_in,
        "status": "operated" if operado else "cancelled",
        "cancellation_code": None,  # a ANAC não publica o motivo no VRA
        "delay_cause_min": None,
        "quality_flags": sorted(set(flags)),
    }


def _taxi(fim: datetime | None, inicio: datetime | None) -> float | None:
    minutos = _minutos(fim, inicio)
    return minutos if minutos is not None and 0 <= minutos <= TAXI_MAXIMO_MIN else None


def conferir_recorte(m: Mes) -> None:
    if m not in meses(*RECORTE):
        raise ValueError(f"{m} fora do recorte {RECORTE[0]} a {RECORTE[1]} (ADR 0009; 2025 é o teste final e fica bloqueado)")


def _vizinhos(m: Mes) -> list[tuple[Mes, set[str]]]:
    """Meses vizinhos dentro do recorte e os dias deles que podem casar com voos da borda."""
    primeiro = datetime(m.ano, m.mes, 1)
    seguinte = m.seguinte()
    proximo = datetime(seguinte.ano, seguinte.mes, 1)
    vespera = primeiro - timedelta(days=1)
    candidatos = [
        (Mes(vespera.year, vespera.month), {f"{vespera:%Y-%m-%d}"}),
        (seguinte, {f"{proximo + timedelta(days=d):%Y-%m-%d}" for d in range(2)}),
    ]
    return [(v, dias) for v, dias in candidatos if v in meses(*RECORTE)]


def _entrada(raiz: Path, conjunto: str, m: Mes) -> str:
    """Confere que o CSV existe e tem manifesto; devolve o SHA-256 registrado."""
    manifesto = ler_json(anac.caminho_manifesto(raiz, conjunto, m))
    if manifesto is None or not anac.caminho_csv(raiz, conjunto, m).exists():
        raise FileNotFoundError(f"{conjunto} {m} não está em {raiz}; rode `daedalus ingest anac` antes")
    return manifesto["sha256"]


def silver_mes(m: Mes, pastas: Pastas) -> tuple[str, dict]:
    """Gera a silver do mês. Pula se os arquivos de origem, as regras e os fusos não mudaram."""
    conferir_recorte(m)
    if pastas.fonte != "anac":
        raise ErroIngestao(f"silver da ANAC pedida com a fonte {pastas.fonte}")
    vizinhos = _vizinhos(m)
    origens = {f"{anac.VRA}:{m}": _entrada(pastas.raiz, anac.VRA, m)}
    for v in [m, *(v for v, _ in vizinhos)]:
        origens[f"{anac.MOVIMENTACAO}:{v}"] = _entrada(pastas.raiz, anac.MOVIMENTACAO, v)
    chave = {"sha256_origem": origens, "versao_regras": VERSAO_REGRAS, "versao_fusos": versao_fusos()}
    destino, caminho_stats = caminho_silver(pastas, m), caminho_estatisticas(pastas, m)
    anteriores = ler_json(caminho_stats)
    if destino.exists() and anteriores and anteriores.get("chave") == chave:
        return "em_dia", anteriores

    def movimentos(mes: Mes):
        return anac.ler(anac.caminho_csv(pastas.raiz, anac.MOVIMENTACAO, mes), anac.MOVIMENTACAO, COLUNAS_MOVIMENTACAO)

    indice = indexar(movimentos(m))
    for v, dias in vizinhos:
        indexar(movimentos(v), indice, dias)
    voos = list(anac.ler(anac.caminho_csv(pastas.raiz, anac.VRA, m), anac.VRA, COLUNAS_VRA))
    ligados = juntar(voos, indice)
    linhas, quarentena, vistos = [], [], set()
    for i, r in enumerate(voos):
        try:
            s = transformar(r, m, ligados.get((i, "D")), ligados.get((i, "P")))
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
        "daedalus.sha256_origem": ",".join(f"{k}={v}" for k, v in sorted(origens.items())),
        "daedalus.versao_regras": VERSAO_REGRAS,
        "daedalus.versao_fusos": f"airportsdata {versao_fusos()}",
    }
    with escrita_atomica(destino) as tmp:
        tabela = pa.Table.from_pylist(linhas, schema=SCHEMA_SILVER).replace_schema_metadata(metadados)
        pq.write_table(tabela, tmp, compression="zstd")
    with escrita_atomica(caminho_quarentena(pastas, m)) as tmp:
        pq.write_table(pa.Table.from_pylist(quarentena, schema=SCHEMA_QUARENTENA), tmp, compression="zstd")
    stats = {
        "chave": chave,
        "periodo": str(m),
        "linhas_bronze": len(voos),
        "linhas_silver": len(linhas),
        "quarentena": dict(sorted(Counter(q["motivo"] for q in quarentena).items())),
        "flags": dict(sorted(Counter(f for s in linhas for f in s["quality_flags"]).items())),
    }
    gravar_json(caminho_stats, stats)
    return "gerado", stats
