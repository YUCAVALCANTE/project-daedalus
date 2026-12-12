"""Dispara o treino numa GPU do Colab a partir do seu terminal e traz os artefatos de volta.

    uv tool install google-colab-cli==0.8.1   # CLI oficial do Colab (Linux e macOS)
    colab auth                                 # uma vez; o token fica no seu chaveiro, nunca no repositório
    python ferramentas/colab/disparar_treino.py --gpu T4

Treina o commit em que você está (que precisa estar limpo e já enviado ao GitHub), para o resultado sempre apontar para um
código que qualquer pessoa consegue ver. Sobe uma VM, roda `job_treino.py`, baixa `artefatos.tar.gz`, confere os SHA-256 do
manifesto e desliga a VM mesmo se algo falhar. Só biblioteca padrão; nenhuma credencial passa por aqui.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
JOB = Path(__file__).with_name("job_treino.py")
MARCADOR = "PARAMETROS: list[str] | None = None"
GPUS = ("T4", "L4", "G4", "A100", "H100")


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(RAIZ), *args], check=True, capture_output=True, text=True).stdout.strip()


def commit_publicado() -> str:
    if git("status", "--porcelain", "--untracked-files=no"):
        raise SystemExit("há mudanças não commitadas; o treino precisa apontar para um commit exato")
    commit = git("rev-parse", "HEAD")
    if not git("branch", "-r", "--contains", commit):
        raise SystemExit(f"o commit {commit[:12]} não está no GitHub; faça push antes de disparar")
    return commit


def montar_job(parametros: list[str], destino: Path) -> Path:
    """Copia job_treino.py com os argumentos fixados (repr de strings é literal Python seguro)."""
    fonte = JOB.read_text(encoding="utf-8")
    if fonte.count(MARCADOR) != 1:
        raise SystemExit("job_treino.py mudou: marcador de PARAMETROS não encontrado")
    caminho = destino / "job_treino.py"
    caminho.write_text(fonte.replace(MARCADOR, f"PARAMETROS: list[str] | None = {parametros!r}"), encoding="utf-8")
    return caminho


def conferir(pasta: Path) -> dict:
    manifesto = json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
    for nome, esperado in manifesto["arquivos"].items():
        obtido = hashlib.sha256((pasta / nome).read_bytes()).hexdigest()
        if obtido != esperado:
            raise SystemExit(f"{nome}: SHA-256 não confere com o manifesto")
    return manifesto


def colab(*args: str, sessao: str | None = None) -> None:
    cmd = ["colab", *args] if sessao is None else ["colab", args[0], "-s", sessao, *args[1:]]
    print("$", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--gpu", default="T4", choices=GPUS, help="T4 é a única gratuita (padrão: T4)")
    parser.add_argument("--config", default="configs/models/gnn-graphsage.toml")
    parser.add_argument("--dados", default="sintetico", help="'sintetico' ou pasta em /content/drive/MyDrive/ (monta o Drive)")
    parser.add_argument("--saida", default="artefatos", help="pasta local para os artefatos (fora do Git)")
    args = parser.parse_args(argv)

    if shutil.which("colab") is None:
        raise SystemExit("CLI do Colab não encontrada: uv tool install google-colab-cli==0.8.1 e depois colab auth")
    commit = commit_publicado()
    sessao = "daedalus-" + time.strftime("%Y%m%d%H%M%S")
    local = Path(args.saida).resolve()
    local.mkdir(parents=True, exist_ok=True)
    pacote = local / f"{sessao}.tar.gz"

    with tempfile.TemporaryDirectory() as tmp:
        job = montar_job(["--commit", commit, "--config", args.config, "--dados", args.dados], Path(tmp))
        colab("new", "--gpu", args.gpu, sessao=sessao)
        try:
            if args.dados != "sintetico":
                colab("drivemount", sessao=sessao)
            colab("exec", "-f", str(job), sessao=sessao)
            colab("download", "/content/artefatos.tar.gz", str(pacote), sessao=sessao)
        finally:
            colab("stop", sessao=sessao)

    with tarfile.open(pacote) as tar:
        tar.extractall(local, filter="data")
        pasta = local / tar.getnames()[0].split("/")[0]
    manifesto = conferir(pasta)
    print(f"\nTreino do commit {commit[:12]} em {manifesto['dispositivo']} ({manifesto['duracao_s']} s): {pasta}")
    print((pasta / "metricas.json").read_text(encoding="utf-8"))


if __name__ == "__main__":
    sys.exit(main())
