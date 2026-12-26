"""Reconstrução de rotações: liga etapas consecutivas da mesma aeronave (`rotation_edge`).

Regras (versão `VERSAO_REGRAS`, docs/algorithms/reconstrucao-de-rotacoes.md):

1. Entram as etapas da silver com matrícula e não canceladas (a aeronave não voou a etapa cancelada).
2. Por matrícula, as etapas são ordenadas pela partida programada; cada par consecutivo é um candidato.
3. O candidato é **recusado**, com o primeiro motivo que se aplicar, quando:
   `partida_simultanea` (duas etapas da mesma matrícula no mesmo horário), `anterior_desviado` (a aeronave terminou em outro
   lugar), `destino_difere_da_origem` (pode haver etapa não reportada: nunca se liga operação incompatível),
   `sobreposicao_real` (partiu antes de chegar) ou
   `intervalo_longo` (solo programado acima do limite; a cadeia é tratada como interrompida).
4. O candidato aceito vira aresta com `confidence` heurística: 1,0 menos 0,2 se a margem programada é negativa, 0,2 se as
   companhias diferem e 0,1 se falta horário real para conferir sobreposição. É um escore de consistência, não de acurácia.
5. `available_at` é a partida real da etapa seguinte (ou a programada, se não houver): só quando a aeronave sai é que a
   ligação fica observada. Na previsão, a matrícula do voo futuro não é tratada como conhecida de antemão.

Tudo é vetorizado com PyArrow: 14 meses do BTS (~8 milhões de etapas) cabem num computador comum.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from daedalus.ingestion.bts import Mes, Pastas
from daedalus.ingestion.silver_bts import caminho_silver
from daedalus.storage.arquivos import escrita_atomica, gravar_json, ler_json

VERSAO_REGRAS = "0.1.0"
INTERVALO_MAXIMO_MIN = 720  # 12 h de solo programado
TAMANHO_BLOCO = 500_000
MOTIVOS_RECUSA = ("partida_simultanea", "anterior_desviado", "destino_difere_da_origem", "sobreposicao_real", "intervalo_longo")
COLUNAS_RECUSA = [
    "motivo", "predecessor_id", "successor_id", "aircraft_registration", "mes", "operator_code", "airport_iata",
    "scheduled_ground_min", "actual_ground_min",
]  # fmt: skip
FLAGS = ("margem_programada_negativa", "companhia_diferente", "sem_horario_real")
PENALIDADE = {"margem_programada_negativa": 0.2, "companhia_diferente": 0.2, "sem_horario_real": 0.1}

COLUNAS_SILVER = [
    "flight_id",
    "operator_code",
    "aircraft_registration",
    "origin_airport_id",
    "origin_iata",
    "destination_airport_id",
    "destination_iata",
    "operation_date_local",
    "scheduled_dep_utc",
    "scheduled_arr_utc",
    "actual_dep_utc",
    "actual_arr_utc",
    "departure_delay_min",
    "arrival_delay_min",
    "status",
    "delay_cause_min",
]


def caminho_arestas(pastas: Pastas, m: Mes) -> Path:
    return (
        pastas.raiz / "silver" / "rotation_edge" / f"fonte={pastas.fonte}" / f"ano={m.ano}" / f"mes={m.mes:02d}" / "parte.parquet"
    )


def caminho_recusas(pastas: Pastas, m: Mes) -> Path:
    return pastas.raiz / "quarantine" / "rotation_edge" / pastas.fonte / f"{m}.parquet"


def caminho_resumo(pastas: Pastas) -> Path:
    return pastas.raiz / "reports" / pastas.fonte / "rotacoes" / "resumo.json"


def _minutos(fim: pa.ChunkedArray, inicio: pa.ChunkedArray) -> pa.ChunkedArray:
    ms = pc.subtract(pc.cast(fim, pa.int64()), pc.cast(inicio, pa.int64()))
    return pc.divide(pc.cast(ms, pa.float64()), 60_000.0)


def _mes_numero(datas: pa.ChunkedArray) -> pa.ChunkedArray:
    """2024-01-15 → 202401, sem passar por objetos Python (8 milhões de linhas)."""
    return pc.add(pc.multiply(pc.year(datas), 100), pc.month(datas))


def _contar(valores: pa.ChunkedArray) -> dict[str, int]:
    if len(valores) == 0:
        return {}
    contagem = pc.value_counts(valores)
    return dict(sorted(zip(contagem.field("values").to_pylist(), contagem.field("counts").to_pylist(), strict=True)))


def _primeiro_motivo(condicoes: list[tuple[str, pa.ChunkedArray]], n: int) -> pa.Array:
    """Para cada linha, o primeiro motivo cuja condição é verdadeira (nulo se nenhuma)."""
    motivo = pa.nulls(n, pa.string())
    for nome, cond in reversed(condicoes):
        motivo = pc.if_else(pc.fill_null(cond, False), pa.scalar(nome), motivo)
    return motivo


def reconstruir(silver: pa.Table, intervalo_maximo_min: float = INTERVALO_MAXIMO_MIN) -> tuple[pa.Table, pa.Table, dict]:
    """Recebe a silver (`flight_leg`) e devolve (arestas aceitas, pares recusados, contagens)."""
    contagens = {"etapas": silver.num_rows}
    canceladas = pc.equal(silver["status"], "cancelled")
    sem_matricula = pc.is_null(silver["aircraft_registration"])
    contagens["etapas_canceladas"] = pc.sum(canceladas).as_py() or 0
    contagens["etapas_sem_matricula"] = pc.sum(pc.and_(sem_matricula, pc.invert(canceladas))).as_py() or 0
    t = silver.filter(pc.and_(pc.invert(canceladas), pc.invert(sem_matricula)))
    del silver, canceladas, sem_matricula  # libera a memória da entrada antes de ordenar
    late = pc.struct_field(t["delay_cause_min"], "late_aircraft") if t.num_rows else pa.chunked_array([], pa.float64())
    t = t.drop_columns(["delay_cause_min"]).append_column("late_aircraft_min", late).combine_chunks()
    ordem = pc.sort_indices(
        t, sort_keys=[("aircraft_registration", "ascending"), ("scheduled_dep_utc", "ascending"), ("flight_id", "ascending")]
    )
    t = t.take(ordem)
    esquema = t.schema
    del ordem
    contagens["etapas_elegiveis"] = t.num_rows
    # Pares (k, k+1) em blocos com uma linha de sobreposição: cada par é visto exatamente uma vez e a memória
    # temporária fica limitada ao bloco, não aos 8 milhões de etapas.
    aceitas, recusas = [], []
    for inicio in range(0, max(t.num_rows - 1, 0), TAMANHO_BLOCO):
        bloco = t.slice(inicio, TAMANHO_BLOCO + 1)
        a, b = bloco.slice(0, bloco.num_rows - 1), bloco.slice(1)
        mesma = pc.equal(a["aircraft_registration"], b["aircraft_registration"])
        pares = _pares(a.filter(mesma), b.filter(mesma), intervalo_maximo_min)
        recusado = pc.is_valid(pares["motivo"])
        aceitas.append(pares.filter(pc.invert(recusado)).drop_columns(["motivo"]))
        recusas.append(pares.filter(recusado).select(COLUNAS_RECUSA))
    del t
    if not aceitas:
        vazio = _pares(esquema.empty_table(), esquema.empty_table(), intervalo_maximo_min)
        aceitas, recusas = [vazio.drop_columns(["motivo"])], [vazio.select(COLUNAS_RECUSA)]
    aceitas, recusas = pa.concat_tables(aceitas).combine_chunks(), pa.concat_tables(recusas).combine_chunks()
    contagens["pares_candidatos"] = aceitas.num_rows + recusas.num_rows
    contagens["arestas"] = aceitas.num_rows
    contagens["recusas"] = _contar(recusas["motivo"])
    contagens["flags"] = {nome: _contar_flag(aceitas, nome) for nome in FLAGS}
    return aceitas, recusas, contagens


def _pares(a: pa.Table, b: pa.Table, intervalo_maximo_min: float) -> pa.Table:
    """Pares candidatos (a[k], b[k]) da mesma matrícula → tabela com regras aplicadas e coluna `motivo` (nula se aceito)."""
    n = a.num_rows
    solo_prog = _minutos(b["scheduled_dep_utc"], a["scheduled_arr_utc"])
    solo_real = _minutos(b["actual_dep_utc"], a["actual_arr_utc"])
    motivo = _primeiro_motivo(
        [
            ("partida_simultanea", pc.equal(b["scheduled_dep_utc"], a["scheduled_dep_utc"])),
            ("anterior_desviado", pc.equal(a["status"], "diverted")),
            ("destino_difere_da_origem", pc.not_equal(a["destination_airport_id"], b["origin_airport_id"])),
            ("sobreposicao_real", pc.less(solo_real, 0)),
            ("intervalo_longo", pc.greater(solo_prog, intervalo_maximo_min)),
        ],
        n,
    )
    flags = {
        "margem_programada_negativa": pc.fill_null(pc.less(solo_prog, 0), False),
        "companhia_diferente": pc.fill_null(pc.not_equal(a["operator_code"], b["operator_code"]), False),
        "sem_horario_real": pc.is_null(solo_real),
    }
    confianca = pa.array([1.0] * n, pa.float64())
    for nome, valor in flags.items():
        confianca = pc.subtract(confianca, pc.multiply(pc.cast(valor, pa.float64()), PENALIDADE[nome]))

    # reason_codes: 8 combinações possíveis de flags, montadas uma vez e distribuídas por índice.
    combinacoes = [
        ["mesma_matricula", "destino_igual_origem", *(f for k, f in enumerate(FLAGS) if bits >> k & 1)] for bits in range(8)
    ]
    indice = pa.array([0] * n, pa.int64())
    for k, nome in enumerate(FLAGS):
        indice = pc.add(indice, pc.multiply(pc.cast(flags[nome], pa.int64()), 1 << k))
    codigos = pc.take(pa.array(combinacoes, pa.list_(pa.string())), indice)

    return pa.table(
        {
            "edge_id": pc.binary_join_element_wise(a["flight_id"], b["flight_id"], "->"),
            "predecessor_id": a["flight_id"],
            "successor_id": b["flight_id"],
            "aircraft_registration": b["aircraft_registration"],
            "rule_version": pa.array([VERSAO_REGRAS] * n, pa.string()),
            "confidence": pc.max_element_wise(confianca, 0.0),
            "scheduled_ground_min": solo_prog,
            "reason_codes": codigos,
            "available_at": pc.coalesce(b["actual_dep_utc"], b["scheduled_dep_utc"]),
            # contexto para auditoria e DPE (fora do contrato canônico)
            "mes": _mes_numero(b["operation_date_local"]),
            "operator_code": b["operator_code"],
            "airport_iata": pc.coalesce(b["origin_iata"], b["origin_airport_id"]),  # ICAO se não houver IATA
            "predecessor_operator_code": a["operator_code"],
            "actual_ground_min": solo_real,
            "predecessor_scheduled_arr_utc": a["scheduled_arr_utc"],
            "successor_scheduled_dep_utc": b["scheduled_dep_utc"],
            "predecessor_arrival_delay_min": a["arrival_delay_min"],
            "successor_departure_delay_min": b["departure_delay_min"],
            "successor_late_aircraft_min": b["late_aircraft_min"],
            "motivo": motivo,
        }
    )


def _contar_flag(aceitas: pa.Table, nome: str) -> int:
    valores = pc.list_flatten(aceitas["reason_codes"])
    return pc.sum(pc.cast(pc.equal(valores, nome), pa.int64())).as_py() or 0


def _chave(meses: list[Mes], pastas: Pastas, intervalo_maximo_min: float) -> dict:
    """Identifica a entrada: hash dos metadados de cada silver (origem e regras) mais a versão destas regras."""
    h = hashlib.sha256()
    for m in meses:
        caminho = caminho_silver(pastas, m)
        if not caminho.exists():
            raise FileNotFoundError(f"{caminho} não existe; rode `daedalus silver {pastas.fonte}` antes")
        meta = pq.read_schema(caminho).metadata or {}
        h.update(json.dumps({k.decode(): v.decode() for k, v in sorted(meta.items())}, sort_keys=True).encode())
    return {
        "silver_sha256": h.hexdigest(),
        "meses": [str(m) for m in meses],
        "versao_regras": VERSAO_REGRAS,
        "intervalo_maximo_min": intervalo_maximo_min,
    }


def gerar(meses: list[Mes], pastas: Pastas, intervalo_maximo_min: float = INTERVALO_MAXIMO_MIN) -> tuple[str, dict]:
    """Reconstrói as rotações do período inteiro (os meses vizinhos resolvem a borda) e grava por mês da etapa seguinte."""
    chave = _chave(meses, pastas, intervalo_maximo_min)
    anterior = ler_json(caminho_resumo(pastas))
    if anterior and anterior.get("chave") == chave and all(caminho_arestas(pastas, m).exists() for m in meses):
        return "em_dia", anterior
    aceitas, recusas, contagens = reconstruir(
        pa.concat_tables([pq.read_table(caminho_silver(pastas, m), columns=COLUNAS_SILVER) for m in meses]), intervalo_maximo_min
    )
    metadados = {"daedalus.versao_regras_rotacao": VERSAO_REGRAS, "daedalus.silver_sha256": chave["silver_sha256"]}
    por_mes = {}
    for m in meses:
        texto, numero = str(m), m.ano * 100 + m.mes
        parte = aceitas.filter(pc.equal(aceitas["mes"], numero)).replace_schema_metadata(metadados)
        with escrita_atomica(caminho_arestas(pastas, m)) as tmp:
            pq.write_table(parte, tmp, compression="zstd")
        recusas_mes = recusas.filter(pc.equal(recusas["mes"], numero))
        with escrita_atomica(caminho_recusas(pastas, m)) as tmp:
            pq.write_table(recusas_mes, tmp, compression="zstd")
        por_mes[texto] = {
            "arestas": parte.num_rows,
            "recusas": _contar(recusas_mes["motivo"]),
        }
    resumo = {"chave": chave, **contagens, "por_mes": por_mes}
    gravar_json(caminho_resumo(pastas), resumo)
    return "gerado", resumo
