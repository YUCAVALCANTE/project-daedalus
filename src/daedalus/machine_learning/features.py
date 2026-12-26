"""Features point-in-time para prever o atraso de partida (ADR 0010).

Para cada voo e horizonte `h`, o corte é `partida programada − h`. Só entram a programação e os fatos com
`available_at ≤ corte`, onde `available_at` é o horário real do evento mais `LATENCIA_MIN`.

Cada janela é um as-of join duplo: os eventos são ordenados por (chave, `available_at`) com somas acumuladas, e o valor da
janela `(corte − W, corte]` é o acumulado as-of `corte` menos o acumulado as-of `corte − W`. As somas são de minutos inteiros,
então a subtração é exata.

Prefixos das colunas: `prog_` programação; `part_` partidas; `cheg_` chegadas à origem; `vindo_` partidas com destino à origem;
`espera_` voos com horário vencido que ainda não partiram; `hist_` partidas dos últimos 21 dias.
"""

from __future__ import annotations

import hashlib
import json
import zlib
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from daedalus.evaluation.particoes import exigir_desbloqueado, particao
from daedalus.ingestion import etapas
from daedalus.ingestion.bts import Mes, Pastas
from daedalus.ingestion.silver_bts import caminho_silver
from daedalus.storage.arquivos import escrita_atomica, gravar_json, ler_json

VERSAO = "0.1.0"
HORIZONTES = (30, 60, 120, 180)
LATENCIA_MIN = 5
JANELA_MIN = 180
JANELA_HIST_MIN = 21 * 24 * 60  # três semanas completas: o mês anterior sempre basta
ATRASO_LIMITE = 15
RECORTE_ATRASO = (-30, 180)  # limita o peso de atrasos extremos nas médias das features; o alvo não é recortado

COLUNAS_SILVER = [
    "flight_id", "operator_code", "origin_iata", "destination_iata", "operation_date_local", "scheduled_dep_utc",
    "scheduled_arr_utc", "actual_dep_utc", "actual_arr_utc",
]  # fmt: skip
CATEGORICAS = ("operator_code", "prog_hora_local", "prog_dia_semana", "prog_mes")
# Identificam a linha ou servem ao baseline de mediana; não são entradas dos modelos.
CONTEXTO = ("flight_id", "origin_iata", "data_local", "corte_utc", "atraso_partida_min")
SEM_VALOR = np.iinfo(np.int64).min


def _minutos(coluna: pa.ChunkedArray) -> np.ndarray:
    """Timestamp → minutos inteiros desde 1970 (nulo vira `SEM_VALOR`)."""
    validos = pc.is_valid(coluna).to_numpy(zero_copy_only=False)
    ms = pc.fill_null(pc.cast(coluna, pa.int64()), 0).to_numpy(zero_copy_only=False)
    return np.where(validos, ms // 60_000, SEM_VALOR)


def _codigos(*colunas: pa.ChunkedArray) -> tuple[list[np.ndarray], int]:
    """Códigos inteiros comuns a todas as colunas e o número de valores distintos."""
    valores = pc.unique(pa.chunked_array([c for col in colunas for c in col.chunks], pa.string()))
    return [pc.index_in(c, value_set=valores).to_numpy(zero_copy_only=False).astype(np.int64) for c in colunas], len(valores)


class Eventos:
    """Eventos por chave, com somas acumuladas consultáveis em qualquer instante."""

    PASSO = 1 << 22  # minutos representáveis por chave (~8 anos)

    def __init__(self, chave: np.ndarray, instante: np.ndarray, valores: dict[str, np.ndarray] | None = None):
        self.t0 = int(instante.min()) if len(instante) else 0
        if len(instante) and int(instante.max()) - self.t0 >= self.PASSO:
            raise ValueError("período longo demais para uma única consulta")
        composta = chave * self.PASSO + (instante - self.t0)
        ordem = np.argsort(composta, kind="stable")
        self.composta = composta[ordem]
        self.acumulado = {n: np.concatenate([[0.0], np.cumsum(v[ordem], dtype=np.float64)]) for n, v in (valores or {}).items()}

    def posicao(self, chave: np.ndarray, instante: np.ndarray) -> np.ndarray:
        """Quantos eventos, na ordem (chave, instante), vêm até `instante` inclusive."""
        relativo = np.clip(instante - self.t0, -1, self.PASSO - 1)
        return np.searchsorted(self.composta, chave * self.PASSO + relativo, side="right")

    def janela(self, chave: np.ndarray, corte: np.ndarray, tamanho: int) -> tuple[np.ndarray, dict[str, np.ndarray]]:
        """Contagem e somas dos eventos em `(corte − tamanho, corte]`."""
        ate, desde = self.posicao(chave, corte), self.posicao(chave, corte - tamanho)
        return ate - desde, {n: a[ate] - a[desde] for n, a in self.acumulado.items()}


def _media(soma: np.ndarray, n: np.ndarray) -> np.ndarray:
    return np.divide(soma, n, out=np.full(len(n), np.nan), where=n > 0)


def _hora_local(t: pa.Table) -> np.ndarray:
    horas = np.full(t.num_rows, -1, dtype=np.int64)
    codigos = pa.concat_arrays(t["origin_iata"].chunks or [pa.array([], pa.string())]).dictionary_encode()
    zonas = np.array([etapas.fuso(c) for c in codigos.dictionary.to_pylist()], dtype=object)[codigos.indices.to_numpy()]
    partida = t["scheduled_dep_utc"]
    for zona in set(zonas.tolist()):
        linhas = np.flatnonzero(zonas == zona)
        locais = pc.local_timestamp(pc.cast(partida.take(pa.array(linhas)), pa.timestamp("ms", tz=zona)))
        horas[linhas] = pc.hour(locais).to_numpy()
    return horas


class Calculadora:
    """Prepara os eventos de uma tabela silver (mês anterior + mês) e calcula as features de qualquer horizonte."""

    def __init__(self, silver: pa.Table):
        self.tabela = silver
        self.partida_prog = _minutos(silver["scheduled_dep_utc"])
        self.chegada_prog = _minutos(silver["scheduled_arr_utc"])
        self.partida_real = _minutos(silver["actual_dep_utc"])
        chegada_real = _minutos(silver["actual_arr_utc"])
        (origem, destino), n_aero = _codigos(silver["origin_iata"], silver["destination_iata"])
        (cia,), n_cia = _codigos(silver["operator_code"])
        self.chaves = {
            "origem": origem,
            "destino": destino,
            "cia": cia,
            "origem_cia": origem * n_cia + cia,
            "rota_cia": (origem * n_aero + destino) * n_cia + cia,
        }
        destino_cia = destino * n_cia + cia

        # Partidas e chegadas conhecidas, no instante em que ficam disponíveis.
        partiu, chegou = self.partida_real != SEM_VALOR, chegada_real != SEM_VALOR
        disp_part, disp_cheg = self.partida_real[partiu] + LATENCIA_MIN, chegada_real[chegou] + LATENCIA_MIN
        val_part = self._valores(self.partida_real[partiu] - self.partida_prog[partiu])
        val_cheg = self._valores(chegada_real[chegou] - self.chegada_prog[chegou])
        self.partidas = {n: Eventos(k[partiu], disp_part, val_part) for n, k in self.chaves.items()}
        self.chegadas = {
            "origem": Eventos(destino[chegou], disp_cheg, val_cheg),
            "origem_cia": Eventos(destino_cia[chegou], disp_cheg, val_cheg),
        }
        self.vindo = Eventos(destino_cia[partiu], disp_part, val_part)

        # Voo "em espera" entre a partida programada e a notícia da partida, por no máximo JANELA_MIN. Cancelado fica
        # em espera a janela toda, como qualquer voo que não partiu: o BTS não diz quando o cancelamento foi anunciado.
        limite = self.partida_prog + JANELA_MIN
        fim = np.where(partiu, np.minimum(self.partida_real + LATENCIA_MIN, limite), limite)
        espera = fim > self.partida_prog
        base = {"prog": (self.partida_prog - self.partida_prog.min()).astype(np.float64)[espera]}
        self.base_espera = int(self.partida_prog.min())
        self.espera = {}
        for n in ("origem", "origem_cia"):
            chave = self.chaves[n][espera]
            self.espera[n] = (Eventos(chave, self.partida_prog[espera], base), Eventos(chave, fim[espera], base))

        self.prog_partidas = Eventos(origem, self.partida_prog)
        self.prog_chegadas = Eventos(destino, self.chegada_prog)

    @staticmethod
    def _valores(atraso: np.ndarray) -> dict[str, np.ndarray]:
        return {"atraso": np.clip(atraso, *RECORTE_ATRASO), "atrasado": (atraso >= ATRASO_LIMITE).astype(np.int64)}

    def calcular(self, horizonte: int, linhas: np.ndarray) -> dict[str, np.ndarray]:
        """Features das `linhas` da tabela no corte `partida programada − horizonte`."""
        partida = self.partida_prog[linhas]
        corte = partida - horizonte
        chaves = {n: k[linhas] for n, k in self.chaves.items()}
        datas = self.tabela["operation_date_local"].take(pa.array(linhas))
        f: dict[str, np.ndarray] = {
            "prog_hora_local": _hora_local(self.tabela.take(pa.array(linhas))),
            "prog_dia_semana": pc.day_of_week(datas).to_numpy(),
            "prog_mes": pc.month(datas).to_numpy(),
            "prog_duracao_min": self.chegada_prog[linhas] - partida,
            "prog_partidas_origem": self.prog_partidas.janela(chaves["origem"], partida + 30, 60)[0],
            "prog_chegadas_origem": self.prog_chegadas.janela(chaves["origem"], partida + 30, 60)[0],
        }

        def resumo(prefixo: str, eventos: Eventos, chave: np.ndarray, tamanho: int) -> None:
            n, somas = eventos.janela(chave, corte, tamanho)
            f[f"{prefixo}_n"] = n
            f[f"{prefixo}_atraso_medio"] = _media(somas["atraso"], n)
            f[f"{prefixo}_fracao_15"] = _media(somas["atrasado"], n)

        for nome in ("origem", "destino", "cia", "origem_cia"):
            resumo(f"part_{nome}", self.partidas[nome], chaves[nome], JANELA_MIN)
        for nome, eventos in self.chegadas.items():
            resumo(f"cheg_{nome}", eventos, chaves[nome], JANELA_MIN)
        resumo("vindo_origem_cia", self.vindo, chaves["origem_cia"], JANELA_MIN)
        for nome in ("origem", "destino", "cia", "rota_cia"):
            resumo(f"hist_{nome}", self.partidas[nome], chaves[nome], JANELA_HIST_MIN)
        for nome, (entrou, saiu) in self.espera.items():
            i, j = entrou.posicao(chaves[nome], corte), saiu.posicao(chaves[nome], corte)
            inicio_i, inicio_j = (e.posicao(chaves[nome], np.full(len(corte), e.t0 - 1)) for e in (entrou, saiu))
            n = (i - inicio_i) - (j - inicio_j)
            a, b = entrou.acumulado["prog"], saiu.acumulado["prog"]
            soma_prog = (a[i] - a[inicio_i]) - (b[j] - b[inicio_j])
            f[f"espera_{nome}_n"] = n
            f[f"espera_{nome}_min_medio"] = _media(n * (corte - self.base_espera) - soma_prog, n)
        return f


def colunas_de_entrada() -> list[str]:
    """Nomes das features que os modelos recebem, na ordem gravada."""
    janelas = [f"part_{n}" for n in ("origem", "destino", "cia", "origem_cia")]
    janelas += ["cheg_origem", "cheg_origem_cia", "vindo_origem_cia"]
    janelas += [f"hist_{n}" for n in ("origem", "destino", "cia", "rota_cia")]
    return [
        *CATEGORICAS,
        *("prog_duracao_min", "prog_partidas_origem", "prog_chegadas_origem"),
        *(f"{j}_{s}" for j in janelas for s in ("n", "atraso_medio", "fracao_15")),
        *(f"espera_{n}_{s}" for n in ("origem", "origem_cia") for s in ("n", "min_medio")),
    ]


def amostrar(flight_ids: list[str], fracao: float) -> np.ndarray:
    """Amostra determinística por CRC32 do identificador: a mesma em qualquer máquina, horizonte ou execução."""
    if not 0 < fracao <= 1:
        raise ValueError(f"fração fora de (0, 1]: {fracao}")
    if fracao == 1:
        return np.ones(len(flight_ids), dtype=bool)
    return np.fromiter((zlib.crc32(i.encode()) for i in flight_ids), dtype=np.int64, count=len(flight_ids)) < fracao * 2**32


def montar(silver: pa.Table, m: Mes, horizontes=HORIZONTES, fracao: float = 1.0) -> tuple[dict[int, pa.Table], dict]:
    """Uma tabela por horizonte com os voos de `m` que têm alvo, e as contagens de quem ficou fora.

    `silver` traz o mês anterior e o próprio mês. Os eventos vêm sempre de todos os voos; `fracao` só reduz as linhas de saída.
    """
    calc = Calculadora(silver)
    datas = silver["operation_date_local"]
    do_mes = pc.and_(pc.equal(pc.year(datas), m.ano), pc.equal(pc.month(datas), m.mes)).to_numpy(zero_copy_only=False)
    com_alvo = calc.partida_real != SEM_VALOR
    amostra = np.zeros(silver.num_rows, dtype=bool)
    indices = np.flatnonzero(do_mes)
    amostra[indices] = amostrar(silver["flight_id"].take(pa.array(indices)).to_pylist(), fracao)
    contagens = {"etapas": int(do_mes.sum()), "sem_partida_real": int((do_mes & ~com_alvo).sum()), "por_horizonte": {}}
    saida = {}
    for h in horizontes:
        ja_partiu = com_alvo & (calc.partida_real <= calc.partida_prog - h)
        elegiveis = do_mes & com_alvo & ~ja_partiu
        linhas = np.flatnonzero(elegiveis & amostra)
        contagens["por_horizonte"][str(h)] = {
            "ja_partiu_no_corte": int((do_mes & ja_partiu).sum()),
            "elegiveis": int(elegiveis.sum()),
            "gravadas": len(linhas),
        }
        f = calc.calcular(h, linhas)
        sel = silver.select(["flight_id", "origin_iata", "operator_code", "operation_date_local"]).take(pa.array(linhas))
        colunas = {
            "flight_id": sel["flight_id"],
            "origin_iata": sel["origin_iata"],
            "data_local": sel["operation_date_local"],
            "corte_utc": pa.array((calc.partida_prog[linhas] - h) * 60_000).cast(pa.timestamp("ms", tz="UTC")),
            "atraso_partida_min": pa.array((calc.partida_real - calc.partida_prog)[linhas], pa.float32()),
        }
        for nome in colunas_de_entrada():
            if nome == "operator_code":
                colunas[nome] = sel["operator_code"]
            else:
                tipo = pa.int8() if nome in CATEGORICAS else pa.float32()
                colunas[nome] = pa.array(f[nome].astype(tipo.to_pandas_dtype()), tipo, from_pandas=True)  # NaN → nulo
        saida[h] = pa.table(colunas)
    return saida, contagens


def adulterar_futuro(silver: pa.Table, instante_min: int, semente: int = 0) -> pa.Table:
    """Troca por ruído tudo o que ainda não era conhecido em `instante_min` (minutos desde 1970).

    Partidas e chegadas ainda não noticiadas ganham outro horário ou somem, e cancelamentos podem virar partidas. Se alguma
    feature com corte até esse instante mudar, há vazamento temporal.
    """
    rng = np.random.default_rng(semente)
    novas = {}
    for real, prog in (("actual_dep_utc", "scheduled_dep_utc"), ("actual_arr_utc", "scheduled_arr_utc")):
        t = _minutos(silver[real])
        futuro = (t == SEM_VALOR) | (t + LATENCIA_MIN > instante_min)
        # Qualquer horário cuja notícia só chegaria depois do instante continua sendo "futuro".
        falso = np.maximum(instante_min, _minutos(silver[prog])) - LATENCIA_MIN + 1 + rng.integers(0, 600, len(t))
        novo = np.where(futuro, falso, t)
        nulo = futuro & (rng.random(len(t)) < 0.3)
        novas[real] = pa.array(np.where(nulo, 0, novo) * 60_000, pa.int64(), mask=nulo).cast(pa.timestamp("ms", tz="UTC"))
    for nome, valor in novas.items():
        silver = silver.set_column(silver.schema.get_field_index(nome), nome, valor)
    return silver


def conferir_vazamento(silver: pa.Table, instantes: list[int], horizontes=HORIZONTES) -> int:
    """Recalcula as features com o futuro adulterado e exige igualdade exata. Devolve quantas linhas foram comparadas."""
    original, comparadas = Calculadora(silver), 0
    for k, instante in enumerate(instantes):
        outra = Calculadora(adulterar_futuro(silver, instante, semente=k))
        for h in horizontes:
            corte = original.partida_prog - h
            linhas = np.flatnonzero((corte <= instante) & (corte > instante - 24 * 60))
            a, b = original.calcular(h, linhas), outra.calcular(h, linhas)
            for nome in a:
                if not np.array_equal(a[nome].astype(float), b[nome].astype(float), equal_nan=True):
                    raise AssertionError(f"vazamento temporal em {nome}, horizonte {h} min")
            comparadas += len(linhas)
    return comparadas


def caminho_features(pastas: Pastas, m: Mes, horizonte: int) -> Path:
    base = pastas.raiz / "gold" / "features_partida" / f"fonte={pastas.fonte}" / f"horizonte={horizonte:03d}"
    return base / f"ano={m.ano}" / f"mes={m.mes:02d}" / "parte.parquet"


def caminho_contagens(pastas: Pastas, m: Mes) -> Path:
    return pastas.raiz / "reports" / pastas.fonte / "features" / f"{m}.json"


def ler_silver(m: Mes, pastas: Pastas) -> tuple[pa.Table, str]:
    """Silver do mês anterior e do mês, mais um hash da origem de ambos."""
    anterior = Mes(m.ano - (m.mes == 1), 12 if m.mes == 1 else m.mes - 1)
    h, partes = hashlib.sha256(), []
    for mes in (anterior, m):
        caminho = caminho_silver(pastas, mes)
        if not caminho.exists():
            raise FileNotFoundError(f"{caminho} não existe; rode `daedalus silver {pastas.fonte}` antes")
        meta = pq.read_schema(caminho).metadata or {}
        h.update(json.dumps({k.decode(): v.decode() for k, v in sorted(meta.items())}, sort_keys=True).encode())
        partes.append(etapas.ler(pastas, mes, COLUNAS_SILVER))
    return pa.concat_tables(partes), h.hexdigest()


def gerar_mes(m: Mes, pastas: Pastas, fracao_treino: float) -> tuple[str, dict]:
    """Grava as features de um mês. O treino pode ser amostrado; a validação é sempre completa."""
    exigir_desbloqueado([m], "features")
    fracao = fracao_treino if particao(m) == "treino" else 1.0
    silver, origem = ler_silver(m, pastas)
    chave = {"silver_sha256": origem, "versao": VERSAO, "fracao": fracao, "latencia_min": LATENCIA_MIN}
    anterior = ler_json(caminho_contagens(pastas, m))
    destinos = {h: caminho_features(pastas, m, h) for h in HORIZONTES}
    if anterior and anterior.get("chave") == chave and all(d.exists() for d in destinos.values()):
        return "em_dia", anterior
    tabelas, contagens = montar(silver, m, fracao=fracao)
    for h, tabela in tabelas.items():
        metadados = {f"daedalus.features.{k}": str(v) for k, v in chave.items()}
        with escrita_atomica(destinos[h]) as tmp:
            pq.write_table(tabela.replace_schema_metadata(metadados), tmp, compression="zstd")
    resumo = {"chave": chave, "periodo": str(m), "particao": particao(m), **contagens}
    gravar_json(caminho_contagens(pastas, m), resumo)
    return "gerado", resumo


def conferir_mes(m: Mes, pastas: Pastas) -> int:
    """`conferir_vazamento` em quatro instantes espalhados pelo mês, com os dados reais."""
    exigir_desbloqueado([m], "a conferência")
    silver, _ = ler_silver(m, pastas)
    partidas = _minutos(silver["scheduled_dep_utc"])
    inicio, fim = np.quantile(partidas, [0.55, 0.99]).astype(int)
    return conferir_vazamento(silver, [int(t) for t in np.linspace(inicio, fim, 4)])
