"""Escrita atômica e hash de arquivos: um arquivo publicado está sempre completo ou não existe."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

BLOCO = 1 << 20


def sha256_arquivo(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        while bloco := f.read(BLOCO):
            h.update(bloco)
    return h.hexdigest()


@contextmanager
def escrita_atomica(destino: Path) -> Iterator[Path]:
    """Entrega um caminho temporário na mesma pasta; ao sair sem erro, troca pelo destino com `os.replace`."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{destino.name}.", suffix=".tmp", dir=destino.parent)
    os.close(fd)
    temporario = Path(tmp)
    try:
        yield temporario
        os.replace(temporario, destino)
    finally:
        temporario.unlink(missing_ok=True)


def gravar_json(destino: Path, dados: dict[str, Any]) -> None:
    with escrita_atomica(destino) as tmp:
        tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def ler_json(caminho: Path) -> dict[str, Any] | None:
    return json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else None
