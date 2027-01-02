"""Grafo de voos para a previsão: vizinhos de cada voo e o estado deles no instante de corte (ADR 0011).

A `Malha` guarda todas as etapas em vetores de inteiros (minutos desde 1970) e responde a duas perguntas:

- **quem são os vizinhos** de um voo: últimas partidas noticiadas na origem (`recentes`), chegadas à origem (`chegando`) e
  partidas da origem (`saindo`) programadas pela mesma companhia, e o voo anterior da aeronave (`anterior`);
- **o que se sabia deles** no corte (`estado`). Todo acesso a um horário real passa por essa função, que só o revela se a
  notícia (`horário + LATENCIA_MIN`) já existia. É o único lugar em que um vazamento poderia entrar.

O voo anterior tem duas versões. A **inferida** repete a ligação observada nas últimas semanas para o mesmo número de voo, com
o que se sabia 24 horas antes da partida programada. A **observada** vem das rotações da v0.3 e só fica conhecida na partida:
serve para medir o teto do ganho, nunca como entrada de um modelo utilizável.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from daedalus.evaluation.particoes import exigir_desbloqueado
from daedalus.ingestion import etapas
from daedalus.ingestion.bts import Mes, Pastas
from daedalus.ingestion.silver_bts import caminho_silver
from daedalus.machine_learning.features import LATENCIA_MIN, _minutos
from daedalus.storage.arquivos import gravar_json, ler_json
from daedalus.temporal_graph import rotacoes

VERSAO = "0.1.0"
NUNCA = np.int32(1 << 30)  # instante de um evento que não aconteceu ou não foi reportado
PASSO = 1 << 22  # minutos representáveis por chave (~8 anos)
ANTECEDENCIA_MIN = 24 * 60  # a rotação é inferida com o que se sabia um dia antes
HISTORICO_MIN = 28 * 24 * 60
TENTATIVAS = 4  # ocorrências anteriores do mesmo número de voo consultadas
SOLO_MAXIMO_MIN = rotacoes.INTERVALO_MAXIMO_MIN
SOLO_MINIMO_MIN = 30
JANELA_MIN = 360  # partidas recentes ou vizinhas da mesma companhia só contam até seis horas antes
RECORTE_MIN = 360
N_RECENTES, N_CHEGANDO, N_SAINDO = 24, 6, 6
VETORES = {
    "partida_prog": np.int32, "chegada_prog": np.int32, "partida_real": np.int32, "chegada_real": np.int32,
    "origem": np.int16, "destino": np.int16, "cia": np.int8, "numero": np.int32, "observado": np.int32,
}  # fmt: skip
COLUNAS = list(dict.fromkeys([*rotacoes.COLUNAS_SILVER, "flight_number"]))


def _chave(a: np.ndarray, b: np.ndarray, base_b: int) -> np.ndarray:
    return a.astype(np.int64) * base_b + b


class Indice:
    """Voos ordenados por (chave, instante), para achar os `k` últimos de uma chave até um instante."""

    def __init__(self, chave: np.ndarray, instante: np.ndarray, t0: int, linhas: np.ndarray | None = None):
        self.t0 = t0
        composta = chave * PASSO + (instante.astype(np.int64) - t0)
        ordem = np.argsort(composta, kind="stable")
        self.composta = composta[ordem]
        self.linhas = (ordem if linhas is None else linhas[ordem]).astype(np.int32)

    def ultimos(
        self, chave: np.ndarray, ate: np.ndarray, k: int, janela: int, antes: bool = False
    ) -> tuple[np.ndarray, np.ndarray]:
        """Os `k` últimos com instante em `(ate − janela, ate]` (ou `< ate`, com `antes`), do mais recente ao mais antigo.

        Devolve as linhas (−1 onde não há) e a posição no índice.
        """
        alvo = chave * PASSO + (ate.astype(np.int64) - self.t0)
        fim = np.searchsorted(self.composta, alvo, side="left" if antes else "right")
        pos = fim[:, None] - 1 - np.arange(k)
        segura = np.maximum(pos, 0)
        if len(self.composta) == 0:
            return np.full(pos.shape, -1, np.int32), segura
        # O limite inferior também não pode invadir a chave anterior.
        minimo = np.maximum(alvo - janela, chave * PASSO - 1)[:, None]
        existe = (pos >= 0) & (self.composta[segura] > minimo)
        return np.where(existe, self.linhas[segura], -1).astype(np.int32), segura


class Malha:
    """Etapas de todo o período, na ordem dos arquivos da silver."""

    def __init__(self, vetores: dict[str, np.ndarray], n_aeroportos: int):
        for nome, tipo in VETORES.items():
            setattr(self, nome, vetores[nome].astype(tipo, copy=False))
        self.n, self.n_aeroportos = len(self.partida_prog), n_aeroportos
        if self.n and max(int(self.partida_prog.max()), int(self.chegada_prog.max())) == NUNCA:
            raise ValueError("etapa sem horário programado")
        self.t0 = int(self.partida_prog.min()) - 10 * 24 * 60
        if int(self.partida_prog.max()) - self.t0 >= PASSO - 10 * 24 * 60:
            raise ValueError("período longo demais para uma única malha")
        self.noticia_partida = np.where(self.partida_real == NUNCA, NUNCA, self.partida_real + LATENCIA_MIN).astype(np.int32)
        self.noticia_chegada = np.where(self.chegada_real == NUNCA, NUNCA, self.chegada_real + LATENCIA_MIN).astype(np.int32)
        self._indices: dict[str, Indice] = {}
        self.inferido, self.fonte = self._inferir()

    # rotação inferida
    def _numero_voo(self, linhas: np.ndarray, com_destino: bool) -> np.ndarray:
        """Chave do voo repetido: companhia, número e origem, e o destino quando se procura um voo específico."""
        chave = _chave(_chave(self.cia[linhas], self.numero[linhas], 10_000), self.origem[linhas], self.n_aeroportos)
        return _chave(chave, self.destino[linhas], self.n_aeroportos) if com_destino else chave

    def _inferir(self) -> tuple[np.ndarray, np.ndarray]:
        """Voo anterior provável de cada etapa e de onde veio: 1 = ligação repetida, 2 = última chegada que cabe, 0 = nenhum."""
        todos = np.arange(self.n)
        # Ligações passadas, disponíveis quando a partida e a chegada que as confirmam já foram noticiadas.
        ligadas = np.flatnonzero(self.observado >= 0)
        anteriores = self.observado[ligadas]
        quando = np.maximum(self.noticia_partida[ligadas], self.noticia_chegada[anteriores])
        validas = quando < NUNCA
        ligadas, anteriores, quando = ligadas[validas], anteriores[validas], quando[validas]
        passado = Indice(self._numero_voo(ligadas, False), quando, self.t0, linhas=anteriores)
        programados = Indice(self._numero_voo(todos, True), self.chegada_prog, self.t0)
        inferido, fonte = np.full(self.n, -1, np.int32), np.zeros(self.n, np.int8)
        for inicio in range(0, self.n, 2_000_000):
            v = todos[inicio : inicio + 2_000_000]
            exemplos, _ = passado.ultimos(
                self._numero_voo(v, False), self.partida_prog[v] - ANTECEDENCIA_MIN, TENTATIVAS, HISTORICO_MIN
            )
            for k in range(TENTATIVAS):
                falta = np.flatnonzero((inferido[v] < 0) & (exemplos[:, k] >= 0))
                achado = programados.ultimos(
                    self._numero_voo(exemplos[falta, k], True), self.partida_prog[v[falta]], 1, SOLO_MAXIMO_MIN
                )[0][:, 0]
                bom = (achado >= 0) & (achado != v[falta])
                inferido[v[falta[bom]]], fonte[v[falta[bom]]] = achado[bom], 1
            falta = v[inferido[v] < 0]
            achado = self._indice("chegando").ultimos(
                self._cia_em(self.origem, falta), self.partida_prog[falta] - SOLO_MINIMO_MIN, 1, SOLO_MAXIMO_MIN
            )[0][:, 0]
            inferido[falta], fonte[falta] = achado, np.where(achado >= 0, 2, 0)
        return inferido, fonte

    def acerto_da_inferencia(self, linhas: np.ndarray) -> dict[str, float]:
        """Concordância da rotação inferida com a observada, nas `linhas` que têm rotação observada."""
        com = linhas[self.observado[linhas] >= 0]
        certo, fonte = self.inferido[com] == self.observado[com], self.fonte[com]
        r = {"voos_com_rotacao": len(com), "acerto": float(certo.mean())}
        for nome, codigo in (("repetida", 1), ("ultima_chegada", 2)):
            s = fonte == codigo
            r[f"parcela_{nome}"], r[f"acerto_{nome}"] = float(s.mean()), float(certo[s].mean()) if s.any() else 0.0
        return r

    # vizinhos
    def _cia_em(self, aeroporto: np.ndarray, linhas: np.ndarray) -> np.ndarray:
        return _chave(aeroporto[linhas], self.cia[linhas], 128)

    def _indice(self, nome: str) -> Indice:
        if nome not in self._indices:
            todos = np.arange(self.n)
            if nome == "recentes":
                com = np.flatnonzero(self.noticia_partida < NUNCA)
                i = Indice(self.origem[com].astype(np.int64), self.noticia_partida[com], self.t0, linhas=com)
            elif nome == "chegando":
                i = Indice(self._cia_em(self.destino, todos), self.chegada_prog, self.t0)
            else:
                i = Indice(self._cia_em(self.origem, todos), self.partida_prog, self.t0)
            self._indices[nome] = i
        return self._indices[nome]

    def liberar_indices(self) -> None:
        """Os índices ocupam mais de 1 GB no período inteiro e são refeitos em segundos quando preciso."""
        self._indices.clear()

    def vizinhos(self, linhas: np.ndarray, horizonte: int) -> dict[str, np.ndarray]:
        """Índices dos vizinhos (−1 onde não há), do mais próximo ao mais distante no tempo."""
        partida = self.partida_prog[linhas]
        origem = self.origem[linhas].astype(np.int64)
        cia = self._cia_em(self.origem, linhas)
        return {
            "recentes": self._indice("recentes").ultimos(origem, partida - horizonte, N_RECENTES, JANELA_MIN)[0],
            "chegando": self._indice("chegando").ultimos(cia, partida, N_CHEGANDO, SOLO_MAXIMO_MIN)[0],
            "saindo": self._indice("saindo").ultimos(cia, partida, N_SAINDO, JANELA_MIN, antes=True)[0],
        }

    def anterior(self, linhas: np.ndarray, rotacao: str) -> np.ndarray:
        """Voo anterior da aeronave; −1 se não há. `linhas` pode conter −1."""
        mapa = {"inferida": self.inferido, "observada": self.observado}[rotacao]
        return np.where(linhas >= 0, mapa[linhas], -1)

    # estado no corte
    def estado(self, linhas: np.ndarray, corte: np.ndarray) -> dict[str, np.ndarray]:
        """O que se sabia de cada voo no corte. Ausentes (−1) têm `existe` falso e zeros no resto.

        `atraso_min` é a melhor leitura do atraso naquele instante: o da chegada se já chegou, o da partida se já partiu (ou o
        tempo vencido no ar, se maior) e o tempo vencido em solo se ainda não partiu.
        """
        existe = linhas >= 0
        u = np.where(existe, linhas, 0)
        partiu = existe & (self.noticia_partida[u] <= corte)
        chegou = existe & (self.noticia_chegada[u] <= corte)
        atraso_partida = np.where(partiu, self.partida_real[u] - self.partida_prog[u], 0).clip(-60, RECORTE_MIN)
        atraso_chegada = np.where(chegou, self.chegada_real[u] - self.chegada_prog[u], 0).clip(-60, RECORTE_MIN)
        parado = existe & ~partiu & ~chegou
        vencido = np.where(parado, corte - self.partida_prog[u], 0).clip(0, RECORTE_MIN)
        no_ar = np.where(partiu & ~chegou, corte - LATENCIA_MIN - self.chegada_prog[u], -RECORTE_MIN).clip(None, RECORTE_MIN)
        atraso = np.where(chegou, atraso_chegada, np.where(partiu, np.maximum(atraso_partida, no_ar), vencido))
        evento = np.where(chegou, self.noticia_chegada[u], np.where(partiu, self.noticia_partida[u], corte))
        return {
            "existe": existe,
            "partiu": partiu,
            "chegou": chegou,
            "atraso_partida": atraso_partida,
            "atraso_chegada": atraso_chegada,
            "vencido": vencido,
            "atraso_min": atraso,
            "pronto": np.where(existe, self.chegada_prog[u] + atraso, 0),  # chegada esperada, em minutos absolutos
            "idade": np.where(existe, corte - evento, 0).clip(0, 24 * 60),
        }


# montagem a partir da silver
def _instante(coluna: pa.ChunkedArray) -> np.ndarray:
    t = _minutos(coluna)
    return np.where(t < 0, NUNCA, t).astype(np.int32)


def _codigos(coluna: pa.ChunkedArray, valores: dict[str, int]) -> np.ndarray:
    d = coluna.combine_chunks().dictionary_encode()
    if isinstance(d, pa.ChunkedArray):
        d = d.combine_chunks()
    mapa = np.array([valores.setdefault(v, len(valores)) for v in d.dictionary.to_pylist()], np.int64)
    return mapa[d.indices.to_numpy()]


def montar(tabelas) -> tuple[Malha, list[pa.ChunkedArray]]:
    """Recebe as silver mensais em ordem e devolve a malha e os `flight_id` de cada mês, na ordem das linhas."""
    aeroportos, cias = {}, {}
    partes, ids, anterior, inicio = [], [], None, 0
    for t in tabelas:
        p = {
            "partida_prog": _instante(t["scheduled_dep_utc"]),
            "chegada_prog": _instante(t["scheduled_arr_utc"]),
            "partida_real": _instante(t["actual_dep_utc"]),
            "chegada_real": _instante(t["actual_arr_utc"]),
            "origem": _codigos(t["origin_iata"], aeroportos),
            "destino": _codigos(t["destination_iata"], aeroportos),
            "cia": _codigos(t["operator_code"], cias),
            "numero": pc.fill_null(t["flight_number"], 0).to_numpy() % 10_000,
        }
        # As rotações da v0.3 sobre o mês anterior e este; ficam só as arestas cuja etapa seguinte é deste mês.
        dois = pa.concat_tables([anterior, t]) if anterior is not None else t
        arestas = rotacoes.reconstruir(dois.select(rotacoes.COLUNAS_SILVER))[0].select(["predecessor_id", "successor_id"])
        base = inicio - (anterior.num_rows if anterior is not None else 0)
        de, para = (
            pc.index_in(arestas[c], value_set=dois["flight_id"].combine_chunks()).to_numpy() + base
            for c in ("predecessor_id", "successor_id")
        )
        observado = np.full(t.num_rows, -1, np.int32)
        deste = para >= inicio
        observado[para[deste] - inicio] = de[deste]
        partes.append({**p, "observado": observado})
        ids.append(t["flight_id"])
        anterior, inicio = t, inicio + t.num_rows
    if len(cias) > 128:
        raise ValueError("companhias demais para a chave")
    n_aero = len(aeroportos)
    return Malha({c: np.concatenate([p[c] for p in partes]) for c in VETORES}, n_aero), ids


def caminho_malha(pastas: Pastas) -> Path:
    return pastas.raiz / "gold" / "malha" / f"fonte={pastas.fonte}"


def _origem(meses: list[Mes], pastas: Pastas) -> str:
    h = hashlib.sha256(f"{VERSAO} {rotacoes.VERSAO_REGRAS}".encode())
    for m in meses:
        caminho = caminho_silver(pastas, m)
        if not caminho.exists():
            raise FileNotFoundError(f"{caminho} não existe; rode `daedalus silver {pastas.fonte}` antes")
        meta = pq.read_schema(caminho).metadata or {}
        h.update(json.dumps({k.decode(): v.decode() for k, v in sorted(meta.items())}, sort_keys=True).encode())
    return h.hexdigest()


def gerar(meses: list[Mes], pastas: Pastas) -> tuple[str, dict]:
    """Monta a malha do período e grava os vetores e os `flight_id` de cada mês."""
    exigir_desbloqueado(meses, "a malha")
    pasta, origem = caminho_malha(pastas), _origem(meses, pastas)
    resumo = ler_json(pasta / "resumo.json")
    if resumo and resumo["origem"] == origem:
        return "em_dia", resumo
    malha, ids = montar(etapas.ler(pastas, m, COLUNAS) for m in meses)
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "resumo.json").unlink(missing_ok=True)  # uma gravação interrompida não passa por completa
    for nome in VETORES:
        np.save(pasta / f"{nome}.npy", getattr(malha, nome))
    inicio, por_mes = 0, {}
    for m, i in zip(meses, ids, strict=True):
        pq.write_table(pa.table({"flight_id": i}), pasta / f"ids-{m}.parquet", compression="zstd")
        linhas = np.arange(inicio, inicio + len(i))
        por_mes[str(m)] = {"inicio": inicio, "etapas": len(i)}
        if (malha.observado[linhas] >= 0).any():
            por_mes[str(m)] |= malha.acerto_da_inferencia(linhas)
        inicio += len(i)
    resumo = {"origem": origem, "aeroportos": malha.n_aeroportos, "etapas": malha.n, "por_mes": por_mes}
    gravar_json(pasta / "resumo.json", resumo)
    return "gerado", resumo


def carregar(pastas: Pastas) -> tuple[Malha, dict]:
    pasta = caminho_malha(pastas)
    resumo = ler_json(pasta / "resumo.json")
    if resumo is None:
        raise FileNotFoundError(f"{pasta} incompleta; rode `daedalus malha {pastas.fonte}` antes")
    return Malha({c: np.load(pasta / f"{c}.npy") for c in VETORES}, resumo["aeroportos"]), resumo


def linhas_de(flight_ids: pa.ChunkedArray, m: Mes, pastas: Pastas, resumo: dict) -> np.ndarray:
    """Posição na malha dos voos do mês `m`.

    As features separam os meses pela data local no aeroporto e a silver da ANAC, pela data de Brasília: um voo na virada pode
    estar no arquivo do mês anterior.
    """
    anterior = Mes(m.ano - (m.mes == 1), 12 if m.mes == 1 else m.mes - 1)
    partes = [x for x in (anterior, m) if str(x) in resumo["por_mes"]]
    ids = pa.concat_tables([pq.read_table(caminho_malha(pastas) / f"ids-{x}.parquet", partitioning=None) for x in partes])[
        "flight_id"
    ].combine_chunks()
    i = pc.index_in(flight_ids, value_set=ids)
    if i.null_count:
        raise ValueError(f"{m}: {i.null_count} voos das features não estão na malha; refaça as duas etapas")
    return i.to_numpy().astype(np.int64) + resumo["por_mes"][str(partes[0])]["inicio"]
