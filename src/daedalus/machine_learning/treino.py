"""Treino da GNN em lote, igual em qualquer máquina: notebook do Colab, `colab run` ou computador local.

    python -m daedalus.machine_learning.treino --config configs/models/gnn-graphsage.toml --saida artefatos/

Grava na pasta de saída o modelo (`modelo.pt`, só pesos), as métricas, a configuração usada e um `manifesto.json` com o SHA-256
de cada arquivo, o commit, as versões e o dispositivo. Dados reais chegam na v0.3; até lá use `--dados sintetico`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import random
import time
import tomllib
from pathlib import Path

PADRAO = {
    "modelo": {"oculta": 64, "camadas": 2, "dropout": 0.1},
    "treino": {"epocas": 200, "taxa": 0.01, "decaimento": 1e-4, "paciencia": 20, "semente": 42},
    "dados": {"origem": "sintetico"},
}

COLUNAS_VOOS = {"id", "alvo", "particao"}
COLUNAS_CONEXOES = {"origem", "destino"}


def carregar_config(caminho: str | Path | None) -> dict:
    """Lê um TOML e completa com os valores padrão. Chaves desconhecidas são erro, para um typo não passar calado."""
    config = {secao: dict(valores) for secao, valores in PADRAO.items()}
    if caminho is None:
        return config
    with open(caminho, "rb") as f:
        lido = tomllib.load(f)
    for secao, valores in lido.items():
        if secao not in config:
            raise ValueError(f"seção desconhecida na configuração: [{secao}]")
        for chave in valores:
            if chave not in config[secao]:
                raise ValueError(f"chave desconhecida na configuração: {secao}.{chave}")
        config[secao].update(valores)
    return config


def sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def carregar_parquet(pasta: Path):
    """Lê `voos.parquet` e `conexoes.parquet`. Contrato provisório até a v0.3 fixar o modelo canônico.

    voos: `id`, `alvo` (minutos), `particao` (`treino` ou `validacao`) e as demais colunas numéricas como features.
    conexoes: `origem`, `destino` (ids de voos; destino parte depois de origem).
    Linhas com `particao == "teste"` são recusadas: o teste final fica bloqueado e nunca entra num treino.
    """
    import pandas as pd
    import torch

    from daedalus.machine_learning.gnn import Grafo

    voos = pd.read_parquet(pasta / "voos.parquet")
    conexoes = pd.read_parquet(pasta / "conexoes.parquet")
    if faltam := COLUNAS_VOOS - set(voos.columns):
        raise ValueError(f"voos.parquet sem as colunas {sorted(faltam)}")
    if faltam := COLUNAS_CONEXOES - set(conexoes.columns):
        raise ValueError(f"conexoes.parquet sem as colunas {sorted(faltam)}")
    particoes = set(voos["particao"].unique())
    if "teste" in particoes:
        raise ValueError("voos.parquet contém a partição 'teste'; o teste final não pode entrar no treino")
    if desconhecidas := particoes - {"treino", "validacao"}:
        raise ValueError(f"partições desconhecidas: {sorted(desconhecidas)}")

    indice = {v: i for i, v in enumerate(voos["id"])}
    if len(indice) != len(voos):
        raise ValueError("ids repetidos em voos.parquet")
    try:
        origem = conexoes["origem"].map(indice).astype("int64")
        destino = conexoes["destino"].map(indice).astype("int64")
    except (ValueError, TypeError) as erro:
        raise ValueError("conexoes.parquet aponta para ids que não existem em voos.parquet") from erro

    features = voos.drop(columns=list(COLUNAS_VOOS)).select_dtypes("number").astype("float32")
    x = torch.tensor(features.to_numpy())
    media, desvio = x.mean(0), x.std(0).clamp(min=1e-6)
    return Grafo(
        x=(x - media) / desvio,
        arestas=torch.tensor([origem.to_numpy(), destino.to_numpy()], dtype=torch.long),
        y=torch.tensor(voos["alvo"].to_numpy(), dtype=torch.float32),
        treino=torch.tensor((voos["particao"] == "treino").to_numpy()),
        validacao=torch.tensor((voos["particao"] == "validacao").to_numpy()),
    )


def fixar_semente(semente: int) -> None:
    import torch

    random.seed(semente)
    torch.manual_seed(semente)


def avaliar(previsto, alvo) -> dict:
    from daedalus.machine_learning.gnn import perda_pinball

    p10, p50, p90 = previsto[:, 0], previsto[:, 1], previsto[:, 2]
    return {
        "pinball": round(perda_pinball(previsto, alvo).item(), 4),
        "mae_p50": round((p50 - alvo).abs().mean().item(), 4),
        "cobertura_p10_p90": round(((alvo >= p10) & (alvo <= p90)).float().mean().item(), 4),
    }


def treinar(config: dict, dados: str, saida: Path, commit: str = "desconhecido", dispositivo: str | None = None) -> dict:
    import torch

    from daedalus.machine_learning.gnn import GraphSAGEQuantis, grafo_sintetico, perda_pinball

    inicio = time.time()
    t = config["treino"]
    fixar_semente(t["semente"])
    dev = torch.device(dispositivo or ("cuda" if torch.cuda.is_available() else "cpu"))
    grafo = grafo_sintetico(semente=t["semente"]) if dados == "sintetico" else carregar_parquet(Path(dados))
    grafo = grafo.para(dev)

    modelo = GraphSAGEQuantis(grafo.x.shape[1], **config["modelo"]).to(dev)
    otimizador = torch.optim.AdamW(modelo.parameters(), lr=t["taxa"], weight_decay=t["decaimento"])
    melhor, melhor_estado, sem_melhora, rodadas = float("inf"), None, 0, 0
    for epoca in range(1, t["epocas"] + 1):
        rodadas = epoca
        modelo.train()
        otimizador.zero_grad()
        perda = perda_pinball(modelo(grafo.x, grafo.arestas)[grafo.treino], grafo.y[grafo.treino])
        perda.backward()
        otimizador.step()

        modelo.eval()
        with torch.no_grad():
            val = perda_pinball(modelo(grafo.x, grafo.arestas)[grafo.validacao], grafo.y[grafo.validacao]).item()
        if val < melhor - 1e-6:
            melhor, sem_melhora = val, 0
            melhor_estado = {k: v.detach().cpu().clone() for k, v in modelo.state_dict().items()}
        else:
            sem_melhora += 1
            if sem_melhora >= t["paciencia"]:
                break

    modelo.load_state_dict(melhor_estado)
    modelo.eval()
    with torch.no_grad():
        previsto = modelo(grafo.x, grafo.arestas)
    yv, yt = grafo.y[grafo.validacao], grafo.y[grafo.treino]
    mediana = yt.median()
    metricas = {
        "dados": "sintetico" if dados == "sintetico" else "parquet",
        "aviso": "dados sintéticos: valida o pipeline, não é resultado" if dados == "sintetico" else None,
        "epocas": rodadas,
        "validacao": avaliar(previsto[grafo.validacao], yv),
        "baseline_mediana_treino": {"mae_p50": round((yv - mediana).abs().mean().item(), 4)},
        "n_voos": int(grafo.x.shape[0]),
        "n_conexoes": int(grafo.arestas.shape[1]),
    }

    saida.mkdir(parents=True, exist_ok=True)
    torch.save(melhor_estado, saida / "modelo.pt")
    (saida / "metricas.json").write_text(json.dumps(metricas, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (saida / "config.json").write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    manifesto = {
        "commit": commit,
        "inicio_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(inicio)),
        "duracao_s": round(time.time() - inicio, 1),
        "dispositivo": torch.cuda.get_device_name(dev) if dev.type == "cuda" else "cpu",
        "versoes": {"python": platform.python_version(), "torch": torch.__version__, "cuda": torch.version.cuda},
        "arquivos": {p.name: sha256(p) for p in sorted(saida.iterdir()) if p.name != "manifesto.json"},
    }
    (saida / "manifesto.json").write_text(json.dumps(manifesto, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return metricas


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Treina a GNN de propagação de atrasos (GraphSAGE com quantis).")
    parser.add_argument("--config", help="arquivo TOML (padrão: valores internos)")
    parser.add_argument("--dados", default=None, help="'sintetico' ou pasta com voos.parquet e conexoes.parquet")
    parser.add_argument("--saida", required=True, help="pasta dos artefatos")
    parser.add_argument("--commit", default="desconhecido", help="commit do código, gravado no manifesto")
    parser.add_argument("--dispositivo", default=None, help="cuda ou cpu (padrão: cuda se houver)")
    args = parser.parse_args(argv)
    config = carregar_config(args.config)
    dados = args.dados or config["dados"]["origem"]
    metricas = treinar(config, dados, Path(args.saida), commit=args.commit, dispositivo=args.dispositivo)
    print(json.dumps(metricas, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
