"""Viabilidade dos dados da ANAC (v0.5.1, etapa 1): em quantos voos brasileiros dá para saber a matrícula?

Para cada mês, junta os voos `REALIZADO` do VRA com a Movimentação Aeroportuária por companhia, número do voo e aeroporto,
escolhendo o horário previsto mais próximo em até 3 h. Mede cobertura, concordância e continuidade e aplica os limites do
[ADR 0009](docs/adr/0009-cobertura-minima-anac.md). Nada é corrigido: o que não casa fica sem matrícula.
"""

from __future__ import annotations

import bisect
import csv
import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from daedalus.ingestion import anac
from daedalus.ingestion.bts import Baixador, Mes, baixar_https
from daedalus.storage.arquivos import escrita_atomica

JANELA = timedelta(hours=3)
MIN_COBERTURA, MIN_CONCORDANCIA, MIN_CONTINUIDADE = 0.95, 0.98, 0.95  # ADR 0009
MIN_MESES, MIN_ESTRATO, MIN_VOOS_ESTRATO = 0.90, 0.90, 100  # ADR 0009
ANO_REFERENCIA = 2024
MATRICULA = re.compile(r"[A-Z0-9][A-Z0-9-]{2,9}")
AEROPORTO_BR = re.compile(r"S[BDINSWJ][A-Z0-9]{2}")
FORMATOS = ("%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%Y-%m-%d %H:%M")


@dataclass
class Voo:
    companhia: str
    numero: str
    origem: str
    destino: str
    partida: datetime | None
    chegada: datetime | None
    ordem: datetime | None
    na_partida: str | None = None
    na_chegada: str | None = None

    @property
    def matricula(self) -> str | None:
        return self.na_partida or self.na_chegada

    @property
    def domestico(self) -> bool:
        return bool(AEROPORTO_BR.fullmatch(self.origem) and AEROPORTO_BR.fullmatch(self.destino))


def instante(texto: str) -> datetime | None:
    try:
        return datetime.fromisoformat(texto)
    except ValueError:
        pass
    for formato in FORMATOS:
        try:
            return datetime.strptime(texto, formato)
        except ValueError:
            continue
    return None


def _numero(texto: str) -> str:
    return re.sub(r"\D", "", texto).lstrip("0")


def matricula_valida(texto: str) -> bool:
    return bool(MATRICULA.fullmatch(texto)) and texto not in {"NULL", "ZZZZ", "ZZZZZ"}


def ler_voos(linhas: Iterable[dict[str, str]]) -> tuple[list[Voo], int]:
    """Voos realizados (sem linhas repetidas) e quantos estão sem horário utilizável."""
    voos, sem_horario, vistos = [], 0, set()
    for r in linhas:
        if r["Situação Voo"].upper() != "REALIZADO":
            continue
        chave = tuple(r.values())
        if chave in vistos:
            continue
        vistos.add(chave)
        real_p, real_c = instante(r["Partida Real"]), instante(r["Chegada Real"])
        partida, chegada = instante(r["Partida Prevista"]) or real_p, instante(r["Chegada Prevista"]) or real_c
        sem_horario += partida is None and chegada is None
        voos.append(
            Voo(
                r["ICAO Empresa Aérea"], _numero(r["Número Voo"]), r["ICAO Aeródromo Origem"], r["ICAO Aeródromo Destino"],
                partida, chegada, real_p or partida,
            )
        )  # fmt: skip
    return voos, sem_horario


def indexar(linhas: Iterable[dict[str, str]], m: Mes) -> tuple[dict, dict]:
    """Índice (tipo, companhia, número, aeroporto) → [(previsto, matrícula)] e contagens do arquivo."""
    indice, aeroportos = defaultdict(list), set()
    contagem = Counter(linhas=0, matricula_invalida=0, fora_do_mes=0)
    for r in linhas:
        contagem["linhas"] += 1
        aeroportos.add(r["NR_AEROPORTO_REFERENCIA"])
        contagem["fora_do_mes"] += (r["ANO"], r["MES"].zfill(2)) != (str(m.ano), f"{m.mes:02d}")
        marca = r["NR_AERONAVE_MARCAS"].upper()
        if not matricula_valida(marca):
            contagem["matricula_invalida"] += 1
            continue
        quando = instante(f"{r['DT_PREVISTO']} {r['HH_PREVISTO']}") or instante(f"{r['DT_CALCO']} {r['HH_CALCO']}")
        if quando:
            chave = (r["NR_MOVIMENTO_TIPO"], r["NR_AERONAVE_OPERADOR"], _numero(r["NR_VOO_NUMERO"]), r["NR_AEROPORTO_REFERENCIA"])
            indice[chave].append((quando, marca))
    for lista in indice.values():
        lista.sort()
    return indice, {**contagem, "aeroportos": len(aeroportos)}


def _mais_proxima(lista: list[tuple[datetime, str]], quando: datetime | None) -> str | None:
    if not lista or quando is None:
        return None
    i = bisect.bisect_left(lista, (quando, ""))
    distancia, marca = min((abs(t - quando), marca) for t, marca in lista[max(0, i - 1) : i + 1])
    return marca if distancia <= JANELA else None


def juntar(voos: list[Voo], indice: dict) -> None:
    for v in voos:
        v.na_partida = _mais_proxima(indice.get(("D", v.companhia, v.numero, v.origem), []), v.partida)
        v.na_chegada = _mais_proxima(indice.get(("P", v.companhia, v.numero, v.destino), []), v.chegada)


def _taxa(parte: int, todo: int) -> float | None:
    return parte / todo if todo else None


def medir(voos: list[Voo]) -> dict:
    dom, inter = [v for v in voos if v.domestico], [v for v in voos if not v.domestico]
    ambas = [v for v in dom if v.na_partida and v.na_chegada]
    por_aeronave = defaultdict(list)
    for v in voos:
        if v.matricula and v.ordem:
            por_aeronave[v.matricula].append(v)
    pares = continuos = 0
    for lista in por_aeronave.values():
        lista.sort(key=lambda v: v.ordem)
        for a, b in zip(lista, lista[1:], strict=False):
            if a.domestico and b.domestico:
                pares += 1
                continuos += a.destino == b.origem
    return {
        "voos_domesticos": len(dom),
        "cobertura": _taxa(sum(v.matricula is not None for v in dom), len(dom)),
        "duas_pontas": _taxa(len(ambas), len(dom)),
        "concordancia": _taxa(sum(v.na_partida == v.na_chegada for v in ambas), len(ambas)),
        "pares": pares,
        "continuidade": _taxa(continuos, pares),
        "voos_internacionais": len(inter),
        "cobertura_internacional": _taxa(sum(v.matricula is not None for v in inter), len(inter)),
    }


def aprovado(r: dict) -> bool:
    limites = {"cobertura": MIN_COBERTURA, "concordancia": MIN_CONCORDANCIA, "continuidade": MIN_CONTINUIDADE}
    return all(r[k] is not None and r[k] >= v for k, v in limites.items())


def decidir(resultados: list[dict]) -> str:
    """Aplica a regra do ADR 0009 à série inteira (um item por mês, em ordem)."""
    referencia = [r for r in resultados if r["mes"].startswith(str(ANO_REFERENCIA))]
    if len(referencia) < 12:
        return "incompleta"
    if not all(r["aprovado"] for r in referencia):
        return "parar"
    return "seguir" if sum(r["aprovado"] for r in resultados) >= MIN_MESES * len(resultados) else "restringir"


def recorte(resultados: list[dict]) -> tuple[str, str] | None:
    """Maior sequência de meses aprovados que termina no último mês da série."""
    inicio = None
    for r in reversed(resultados):
        if not r["aprovado"]:
            break
        inicio = r["mes"]
    return (inicio, resultados[-1]["mes"]) if inicio else None


def medir_mes(raiz: Path, m: Mes, baixador: Baixador = baixar_https) -> tuple[dict, dict[str, Counter]]:
    """Baixa (se preciso) e mede um mês. Devolve o resultado e as contagens domésticas por companhia e origem."""
    manifestos = {c: anac.baixar(raiz, c, m, baixador) for c in (anac.VRA, anac.MOVIMENTACAO)}
    voos, sem_horario = ler_voos(anac.ler(anac.caminho_csv(raiz, anac.VRA, m), anac.VRA))
    indice, arquivo = indexar(anac.ler(anac.caminho_csv(raiz, anac.MOVIMENTACAO, m), anac.MOVIMENTACAO), m)
    juntar(voos, indice)
    r = {"mes": str(m), **medir(voos), "voos_sem_horario": sem_horario}
    r |= {f"mov_{k}": v for k, v in arquivo.items()}
    r["aprovado"] = aprovado(r)
    r |= {f"sha256_{c}": x["sha256"] for c, x in manifestos.items()}
    estratos = {"companhia": Counter(), "origem": Counter()}
    for v in voos:
        if v.domestico:
            for nome, valor in (("companhia", v.companhia), ("origem", v.origem)):
                estratos[nome][valor, "voos"] += 1
                estratos[nome][valor, "com_matricula"] += v.matricula is not None
    return r, estratos


def _gravar_csv(destino: Path, linhas: list[dict]) -> None:
    with escrita_atomica(destino) as tmp, open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(linhas[0]), lineterminator="\n")
        w.writeheader()
        for r in linhas:
            w.writerow({k: f"{v:.4f}" if isinstance(v, float) else v for k, v in r.items()})


def gerar(lista: list[Mes], raiz: Path, baixador: Baixador = baixar_https, descartar: bool = False, avisar=print) -> str:
    """Mede cada mês, grava os CSV em `reports/anac/viabilidade/` e devolve a decisão do ADR 0009, com o recorte."""
    for m in lista:
        anac.conferir_periodo(m)
    pasta, resultados = raiz / "reports" / "anac" / "viabilidade", []
    totais = {"companhia": Counter(), "origem": Counter()}
    for m in lista:
        r, estratos = medir_mes(raiz, m, baixador)
        resultados.append(r)
        if m.ano == ANO_REFERENCIA:
            for nome, c in estratos.items():
                totais[nome].update(c)
        taxas = ", ".join(
            f"{k} {r[k]:.1%}" if r[k] is not None else f"{k} —" for k in ("cobertura", "concordancia", "continuidade")
        )
        avisar(f"{m}: {'aprovado' if r['aprovado'] else 'REPROVADO'}, {r['voos_domesticos']} voos domésticos, {taxas}")
        if descartar:
            for c in (anac.VRA, anac.MOVIMENTACAO):
                anac.caminho_csv(raiz, c, m).unlink(missing_ok=True)
    _gravar_csv(pasta / "por_mes.csv", resultados)
    for nome, c in totais.items():
        linhas = [
            {
                nome: v,
                "voos": n,
                "cobertura": c[v, "com_matricula"] / n,
                "abaixo_do_minimo": c[v, "com_matricula"] < MIN_ESTRATO * n,
            }
            for (v, tipo), n in sorted(c.items(), key=lambda x: (-x[1], x[0]))
            if tipo == "voos" and n >= MIN_VOOS_ESTRATO
        ]
        if linhas:
            _gravar_csv(pasta / f"por_{nome}_{ANO_REFERENCIA}.csv", linhas)
    decisao, periodo = decidir(resultados), recorte(resultados)
    return f"{decisao}, recorte {periodo[0]} a {periodo[1]}" if decisao == "restringir" and periodo else decisao
