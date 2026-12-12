"""GraphSAGE com saída em quantis (P10/P50/P90), escrito só com PyTorch.

Esqueleto da v0.5: serve para validar o caminho completo de treino (dados, GPU, artefatos) antes de existirem as rotações
reconstruídas da v0.3. Sem PyTorch Geometric de propósito: a agregação por vizinhos é um `index_add_`, o que mantém o
ambiente do Colab sem dependências extras. GAT e o modelo temporal entram quando a comparação com os baselines pedir.

O grafo é dirigido do voo anterior para o seguinte da mesma aeronave; cada voo só recebe mensagem dos antecessores, então a
própria estrutura impede que informação do futuro chegue à previsão.
"""

from __future__ import annotations

from dataclasses import dataclass

import torch
from torch import nn

QUANTIS = (0.1, 0.5, 0.9)


@dataclass
class Grafo:
    """Voos como nós e conexões de rotação como arestas `origem -> destino` (destino parte depois de origem)."""

    x: torch.Tensor  # [n, f] features do voo
    arestas: torch.Tensor  # [2, e] índices (origem, destino)
    y: torch.Tensor  # [n] alvo (minutos de atraso na chegada)
    treino: torch.Tensor  # [n] bool
    validacao: torch.Tensor  # [n] bool

    def para(self, dispositivo: torch.device | str) -> Grafo:
        return Grafo(*(getattr(self, c).to(dispositivo) for c in ("x", "arestas", "y", "treino", "validacao")))


def agregar_media(h: torch.Tensor, arestas: torch.Tensor) -> torch.Tensor:
    """Média das representações dos antecessores de cada nó (zero para quem não tem antecessor)."""
    origem, destino = arestas
    soma = torch.zeros_like(h).index_add_(0, destino, h[origem])
    grau = torch.zeros(h.shape[0], device=h.device, dtype=h.dtype).index_add_(0, destino, torch.ones_like(destino, dtype=h.dtype))
    return soma / grau.clamp(min=1).unsqueeze(1)


class CamadaSAGE(nn.Module):
    def __init__(self, entrada: int, saida: int):
        super().__init__()
        self.proprio = nn.Linear(entrada, saida)
        self.vizinhos = nn.Linear(entrada, saida, bias=False)

    def forward(self, h: torch.Tensor, arestas: torch.Tensor) -> torch.Tensor:
        return self.proprio(h) + self.vizinhos(agregar_media(h, arestas))


class GraphSAGEQuantis(nn.Module):
    """Camadas SAGE seguidas de uma cabeça que devolve quantis monotônicos (P10 <= P50 <= P90 por construção)."""

    def __init__(self, entrada: int, oculta: int = 64, camadas: int = 2, dropout: float = 0.1, quantis=QUANTIS):
        super().__init__()
        dims = [entrada] + [oculta] * camadas
        self.camadas = nn.ModuleList(CamadaSAGE(a, b) for a, b in zip(dims[:-1], dims[1:], strict=True))
        self.dropout = nn.Dropout(dropout)
        self.base = nn.Linear(oculta, 1)
        self.incrementos = nn.Linear(oculta, len(quantis) - 1)
        self.quantis = tuple(quantis)

    def forward(self, x: torch.Tensor, arestas: torch.Tensor) -> torch.Tensor:
        h = x
        for camada in self.camadas:
            h = self.dropout(torch.relu(camada(h, arestas)))
        base = self.base(h)
        passos = nn.functional.softplus(self.incrementos(h))
        return torch.cat([base, base + torch.cumsum(passos, dim=1)], dim=1)


def perda_pinball(previsto: torch.Tensor, alvo: torch.Tensor, quantis=QUANTIS) -> torch.Tensor:
    """Perda quantílica média sobre os quantis pedidos."""
    q = torch.tensor(quantis, device=previsto.device, dtype=previsto.dtype)
    erro = alvo.unsqueeze(1) - previsto
    return torch.maximum(q * erro, (q - 1) * erro).mean()


def grafo_sintetico(n_aeronaves: int = 400, voos_por_aeronave: int = 6, semente: int = 0) -> Grafo:
    """Rotações artificiais com propagação de atraso conhecida. Só para testar o pipeline: não é dado nem resultado."""
    g = torch.Generator().manual_seed(semente)
    n = n_aeronaves * voos_por_aeronave
    hora = torch.rand(n, generator=g)
    margem = torch.rand(n, generator=g) * 90  # minutos de folga em solo antes do voo
    congestionamento = torch.rand(n, generator=g)
    atraso_proprio = torch.distributions.Exponential(torch.tensor(1 / 12.0)).sample((n,))
    y = torch.zeros(n)
    origem, destino = [], []
    for a in range(n_aeronaves):
        for k in range(voos_por_aeronave):
            i = a * voos_por_aeronave + k
            herdado = 0.0
            if k > 0:
                origem.append(i - 1)
                destino.append(i)
                herdado = torch.relu(y[i - 1] - margem[i]).item()
            y[i] = herdado + atraso_proprio[i] * (0.5 + congestionamento[i])
    # sinal ruidoso do atraso próprio (como um indicador de clima ou de fila no aeroporto); o herdado só vem pelo grafo
    sinal = (atraso_proprio + torch.randn(n, generator=g) * 4) / 12
    x = torch.stack([hora, margem / 90, congestionamento, sinal, torch.ones(n)], dim=1)
    # divisão por posição na rotação (proxy de tempo): primeiros voos treinam, últimos validam
    posicao = torch.arange(n) % voos_por_aeronave
    corte = int(voos_por_aeronave * 0.75)
    return Grafo(
        x=x,
        arestas=torch.tensor([origem, destino], dtype=torch.long),
        y=y,
        treino=posicao < corte,
        validacao=posicao >= corte,
    )
