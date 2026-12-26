"""Métricas de previsão e intervalos por reamostragem em blocos de tempo."""

from __future__ import annotations

import numpy as np

CAIXAS = 2000  # resolução dos escores no bootstrap da PR-AUC


def erros(y: np.ndarray, previsto: np.ndarray) -> dict[str, float]:
    e = previsto - y
    return {
        "mae_min": float(np.mean(np.abs(e))),
        "rmse_min": float(np.sqrt(np.mean(e**2))),
        "vies_min": float(np.mean(e)),
    }


def dos_quantis(y: np.ndarray, quantis: np.ndarray, niveis=(0.1, 0.5, 0.9)) -> dict[str, float]:
    """Perda pinball média entre os níveis, cobertura e largura do intervalo entre o primeiro e o último quantil."""
    q, erro = np.asarray(niveis), y[:, None] - quantis
    return {
        "pinball_min": float(np.mean(np.maximum(q * erro, (q - 1) * erro))),
        "cobertura": float(np.mean((y >= quantis[:, 0]) & (y <= quantis[:, -1]))),
        "largura_min": float(np.mean(quantis[:, -1] - quantis[:, 0])),
    }


def pr_auc(rotulo: np.ndarray, escore: np.ndarray) -> float:
    """Precisão média: soma da precisão em cada limiar distinto, ponderada pelo ganho de revocação."""
    ordem = np.argsort(-escore, kind="stable")
    s, r = escore[ordem], rotulo[ordem].astype(np.float64)
    fim = np.concatenate([np.flatnonzero(np.diff(s)), [len(s) - 1]])  # empates contam juntos
    return float(_precisao_media(np.cumsum(r)[fim], (fim + 1).astype(np.float64)))


def roc_auc(rotulo: np.ndarray, escore: np.ndarray) -> float:
    """Chance de um caso positivo ter escore maior que um negativo. Não depende da parcela de positivos."""
    _, inverso, n = np.unique(escore, return_inverse=True, return_counts=True)
    posto = (np.cumsum(n) - (n - 1) / 2)[inverso]  # empates recebem o posto médio
    p = int(rotulo.sum())
    return float((posto[rotulo.astype(bool)].sum() - p * (p + 1) / 2) / (p * (len(rotulo) - p)))


def _precisao_media(positivos: np.ndarray, total: np.ndarray) -> np.ndarray:
    """Acumulados do maior escore para o menor, na última dimensão."""
    if np.any(positivos[..., -1] == 0):
        raise ValueError("PR-AUC sem nenhum caso positivo")
    precisao = np.divide(positivos, total, out=np.zeros_like(positivos), where=total > 0)
    ganho = np.diff(positivos, axis=-1, prepend=0)
    return np.sum(precisao * ganho, axis=-1) / positivos[..., -1]


def pesos_bootstrap(n_blocos: int, reamostras: int, semente: int) -> np.ndarray:
    """Quantas vezes cada bloco entra em cada reamostra (linhas = reamostras)."""
    return np.random.default_rng(semente).multinomial(n_blocos, np.full(n_blocos, 1 / n_blocos), size=reamostras)


def intervalo(valores: np.ndarray) -> list[float]:
    return [float(v) for v in np.quantile(valores, [0.025, 0.975])]


def mae_reamostrado(y: np.ndarray, previsto: np.ndarray, bloco: np.ndarray, pesos: np.ndarray) -> np.ndarray:
    n = pesos.shape[1]
    soma, conta = np.bincount(bloco, np.abs(previsto - y), n), np.bincount(bloco, minlength=n)
    return (pesos @ soma) / (pesos @ conta)


def pr_auc_reamostrada(rotulo: np.ndarray, escore: np.ndarray, bloco: np.ndarray, pesos: np.ndarray) -> np.ndarray:
    """PR-AUC de cada reamostra, com os escores agrupados em `CAIXAS` quantis para não reordenar tudo a cada vez."""
    limites = np.unique(np.quantile(escore, np.linspace(0, 1, CAIXAS + 1)[1:-1]))
    caixa = len(limites) - np.searchsorted(limites, escore, side="right")  # 0 = maior escore
    n, k = pesos.shape[1], len(limites) + 1
    indice = bloco * k + caixa
    total = np.bincount(indice, minlength=n * k).reshape(n, k)
    positivos = np.bincount(indice, rotulo.astype(np.float64), n * k).reshape(n, k)
    return _precisao_media(np.cumsum(pesos @ positivos, axis=1), np.cumsum(pesos @ total, axis=1).astype(np.float64))
