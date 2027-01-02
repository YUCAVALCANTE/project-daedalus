"""Divisão temporal do protocolo (ADR 0010): treino 2019–2023, validação 2024, teste 2025 bloqueado.

A divisão fica no código, não na configuração: nenhum arquivo de experimento consegue movê-la nem abrir 2025. A chave é o mês
da data local de operação, a mesma que particiona a silver.
"""

from __future__ import annotations

from daedalus.ingestion.bts import Mes, meses

TREINO = (Mes(2019, 1), Mes(2023, 12))
VALIDACAO = (Mes(2024, 1), Mes(2024, 12))
ANO_BLOQUEADO = 2025
# Janela comum aos EUA e ao Brasil (ADR 0012): abr/2022, primeiro mês da ANAC, só alimenta o histórico das features.
TREINO_COMUM = (Mes(2022, 5), TREINO[1])
# Regime à parte: da queda abrupta da malha até o fim de 2021.
PANDEMIA = (Mes(2020, 3), Mes(2021, 12))


class PeriodoBloqueado(ValueError):
    """Tentativa de usar meses do teste final."""


def _dentro(m: Mes, intervalo: tuple[Mes, Mes]) -> bool:
    inicio, fim = intervalo
    return (inicio.ano, inicio.mes) <= (m.ano, m.mes) <= (fim.ano, fim.mes)


def exigir_desbloqueado(lista: list[Mes], papel: str) -> None:
    """Recusa a lista inteira se algum mês pertence ao teste final."""
    proibidos = [str(m) for m in lista if m.ano >= ANO_BLOQUEADO]
    if proibidos:
        raise PeriodoBloqueado(f"{papel} inclui meses do teste final bloqueado ({', '.join(proibidos)})")


def particao(m: Mes) -> str:
    """`treino` ou `validacao`. Mês bloqueado ou anterior a 2019 é erro, nunca um terceiro valor."""
    exigir_desbloqueado([m], "a partição")
    if _dentro(m, TREINO):
        return "treino"
    if _dentro(m, VALIDACAO):
        return "validacao"
    raise ValueError(f"{m} está fora da divisão do protocolo ({TREINO[0]} a {VALIDACAO[1]})")


def pandemia(m: Mes) -> bool:
    return _dentro(m, PANDEMIA)


def meses_treino(com_pandemia: bool) -> list[Mes]:
    return [m for m in meses(*TREINO) if com_pandemia or not pandemia(m)]


def meses_validacao() -> list[Mes]:
    return meses(*VALIDACAO)


def meses_treino_comum() -> list[Mes]:
    return meses(*TREINO_COMUM)
