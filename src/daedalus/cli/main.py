"""Ponto de entrada do comando `daedalus`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from daedalus.ingestion import bts

# Recorte de configs/data_sources/bts.yaml: 2024 com um mês vizinho de cada lado para resolver rotações na borda.
INICIO_PADRAO, FIM_PADRAO = "2023-12", "2025-01"


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="daedalus", description="Project Daedalus: propagação de atrasos na aviação.")
    sub = p.add_subparsers(dest="comando", required=True)
    ingest = sub.add_parser("ingest", help="baixa uma fonte e grava a camada bronze")
    fontes = ingest.add_subparsers(dest="fonte", required=True)
    b = fontes.add_parser("bts", help="BTS Reporting Carrier On-Time Performance, um ZIP por mês")
    b.add_argument("--inicio", default=INICIO_PADRAO, help=f"primeiro mês, AAAA-MM (padrão {INICIO_PADRAO})")
    b.add_argument("--fim", default=FIM_PADRAO, help=f"último mês, AAAA-MM (padrão {FIM_PADRAO})")
    b.add_argument("--dados", type=Path, default=Path("data"), help="pasta raiz dos dados (padrão data/)")
    b.add_argument("--offline", action="store_true", help="não baixa nada; usa só os ZIP já presentes")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.comando == "ingest" and args.fonte == "bts":
        try:
            bts.ingerir(bts.Mes.de_texto(args.inicio), bts.Mes.de_texto(args.fim), args.dados, offline=args.offline)
        except (bts.ErroIngestao, ValueError) as e:
            print(f"erro: {e}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
