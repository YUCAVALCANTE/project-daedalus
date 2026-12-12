"""Contratos do modelo canônico em JSON Schema (Draft 2020-12) e validação de registros.

Os schemas ficam em `daedalus/domain/schemas/` e são a fonte da verdade dos tipos. Além do schema, `validar` confere
regras que JSON Schema não expressa: ordem dos quantis, chegada depois da partida e `available_at` nunca antes do fato.
"""

from __future__ import annotations

import json
from datetime import datetime
from functools import cache
from importlib import resources
from typing import Any

from jsonschema import Draft202012Validator

TABELAS = (
    "airport",
    "airline",
    "aircraft",
    "flight_leg",
    "flight_event",
    "weather_observation",
    "rotation_edge",
    "prediction",
    "experiment_run",
)


@cache
def carregar_schema(tabela: str) -> dict[str, Any]:
    """Devolve o JSON Schema de uma tabela do modelo canônico."""
    if tabela not in TABELAS:
        raise KeyError(f"tabela desconhecida: {tabela!r}; esperadas: {', '.join(TABELAS)}")
    texto = resources.files("daedalus.domain").joinpath("schemas", f"{tabela}.schema.json").read_text(encoding="utf-8")
    return json.loads(texto)


@cache
def _validador(tabela: str) -> Draft202012Validator:
    return Draft202012Validator(carregar_schema(tabela))


def _instante(valor: str) -> datetime:
    return datetime.fromisoformat(valor.replace("Z", "+00:00"))


def _regras_semanticas(tabela: str, r: dict[str, Any]) -> list[str]:
    erros = []
    if tabela == "prediction":
        q = r["quantiles"]
        if not q["p10"] <= q["p50"] <= q["p90"]:
            erros.append("quantiles: esperado p10 <= p50 <= p90")
    elif tabela == "flight_event":
        if _instante(r["available_at"]) < _instante(r["event_time"]):
            erros.append("available_at: anterior ao event_time (informação do futuro)")
    elif tabela == "flight_leg":
        if _instante(r["scheduled_arr_utc"]) <= _instante(r["scheduled_dep_utc"]):
            erros.append("scheduled_arr_utc: não é posterior a scheduled_dep_utc")
        dep, arr = r.get("actual_dep_utc"), r.get("actual_arr_utc")
        if dep and arr and _instante(arr) <= _instante(dep):
            erros.append("actual_arr_utc: não é posterior a actual_dep_utc")
    elif tabela == "weather_observation":
        if _instante(r["issued_at"]) < _instante(r["observed_at"]):
            erros.append("issued_at: anterior ao observed_at")
    elif tabela == "rotation_edge":
        if r["predecessor_id"] == r["successor_id"]:
            erros.append("successor_id: igual ao predecessor_id")
    return erros


def validar(tabela: str, registro: dict[str, Any]) -> list[str]:
    """Lista os erros de um registro; lista vazia quer dizer válido."""
    erros = [
        f"{'/'.join(map(str, e.absolute_path)) or '(registro)'}: {e.message}"
        for e in sorted(_validador(tabela).iter_errors(registro), key=lambda e: list(map(str, e.absolute_path)))
    ]
    if not erros:
        erros = _regras_semanticas(tabela, registro)
    return erros
