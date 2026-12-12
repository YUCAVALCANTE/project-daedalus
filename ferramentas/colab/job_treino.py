"""Roda dentro da VM do Colab: clona o repositório num commit exato, treina e empacota os artefatos.

Não instala nada: usa o PyTorch que já vem no Colab e o código do repositório via PYTHONPATH. Não lê nem grava segredos.
Quem chama é `ferramentas/colab/disparar_treino.py`, que preenche PARAMETROS antes de enviar o arquivo para a VM
(`colab exec` não repassa argumentos). Também funciona à mão: `python job_treino.py --commit <sha>`.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

REPOSITORIO = "https://github.com/YUCAVALCANTE/project-daedalus.git"
PASTA = Path("/content/project-daedalus")
SAIDA = Path("/content/artefatos")
PACOTE = Path("/content/artefatos.tar.gz")

PARAMETROS: list[str] | None = None  # preenchido pelo disparador

COMMIT = re.compile(r"^[0-9a-f]{40}$")
CONFIG = re.compile(r"^configs/[A-Za-z0-9_./-]+\.toml$")
DADOS = re.compile(r"^(sintetico|/content/drive/MyDrive/[A-Za-z0-9_./ -]+)$")


def validar(args: argparse.Namespace) -> None:
    if not COMMIT.match(args.commit):
        raise SystemExit("commit precisa ser o SHA completo de 40 caracteres")
    if not CONFIG.match(args.config) or ".." in args.config:
        raise SystemExit("config precisa ser um .toml dentro de configs/")
    if not DADOS.match(args.dados) or ".." in args.dados:
        raise SystemExit("dados precisa ser 'sintetico' ou uma pasta em /content/drive/MyDrive/")


def rodar(*cmd: str, **kw) -> subprocess.CompletedProcess:
    print("$", " ".join(cmd), flush=True)
    return subprocess.run(cmd, check=True, **kw)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--commit", required=True)
    parser.add_argument("--config", default="configs/models/gnn-graphsage.toml")
    parser.add_argument("--dados", default="sintetico")
    parser.add_argument("--permitir-cpu", action="store_true")
    args = parser.parse_args(argv)
    validar(args)

    gpu = shutil.which("nvidia-smi") and subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True).stdout.strip()
    print("GPU:", gpu or "nenhuma", flush=True)
    if not gpu and not args.permitir_cpu:
        raise SystemExit("a VM não tem GPU; peça uma com --gpu T4 (ou passe --permitir-cpu)")

    if PASTA.exists():
        shutil.rmtree(PASTA)
    rodar("git", "clone", "--quiet", "--filter=blob:none", "--no-checkout", REPOSITORIO, str(PASTA))
    rodar("git", "-C", str(PASTA), "-c", "advice.detachedHead=false", "checkout", "--quiet", args.commit)
    head = subprocess.run(["git", "-C", str(PASTA), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if head != args.commit:
        raise SystemExit(f"checkout em {head}, esperado {args.commit}")

    destino = SAIDA / time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    rodar(
        sys.executable,
        "-m",
        "daedalus.machine_learning.treino",
        "--config",
        args.config,
        "--dados",
        args.dados,
        "--saida",
        str(destino),
        "--commit",
        args.commit,
        cwd=PASTA,
        env={**os.environ, "PYTHONPATH": str(PASTA / "src")},
    )
    with tarfile.open(PACOTE, "w:gz") as tar:
        tar.add(destino, arcname=destino.name)
    print("artefatos:", PACOTE, flush=True)


if __name__ == "__main__":
    main(PARAMETROS)
