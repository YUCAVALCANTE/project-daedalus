"""Redes neurais da v0.5, escritas só com PyTorch: MLP, LSTM, GCN, GraphSAGE, GAT e a versão temporal do GAT (ADR 0011).

Cada voo previsto é um pequeno grafo de tamanho fixo: ele, até 25 vizinhos e o voo anterior de 13 deles. O tamanho fixo troca
operações esparsas por tensores comuns, que rodam bem na CPU e na GPU. As mensagens só vão dos vizinhos para o voo previsto, e
os números de cada vizinho vêm de `Malha.estado`, já cortados no instante da previsão.

Todas as redes compartilham a entrada tabular, a saída (P10, P50, P90 e a chance de atraso de 15 minutos ou mais) e o treino;
só muda a forma de juntar os vizinhos.
"""

from __future__ import annotations

import math
import time

import numpy as np
import pyarrow as pa
import torch
from torch import nn
from torch.nn import functional as F

from daedalus.machine_learning.features import ATRASO_LIMITE, CATEGORICAS, colunas_de_entrada
from daedalus.machine_learning.gnn import QUANTIS
from daedalus.temporal_graph.malha import N_CHEGANDO, N_RECENTES, N_SAINDO, Malha

# Vizinhos diretos, nesta ordem; depois deles vem o voo anterior dos que estão em COM_ANTERIOR.
RELACOES = {"anterior": 1, "recentes": N_RECENTES, "chegando": N_CHEGANDO, "saindo": N_SAINDO}
COM_ANTERIOR = ("anterior", "chegando", "saindo")
RECENTES_NO_GRAFO = 12  # a LSTM lê as 24 partidas; as redes em grafo, as 12 mais próximas
CAMPOS = ("marcas", "atraso_partida", "atraso_min", "vencido", "folga", "solo", "idade", "partida_rel", "chegada_rel")
N_ESTADO = 6  # os três últimos campos dizem quando cada coisa aconteceu: só a LSTM e a rede temporal os recebem
N_DIRETOS = sum(RELACOES.values())
N_INDIRETOS = sum(RELACOES[r] for r in COM_ANTERIOR)
ROTACOES = ("sem", "inferida", "observada")
ESCALA_ALVO = 10.0  # minutos por unidade de saída


def _posicoes(nomes) -> list[int]:
    inicio, faixas = 0, {}
    for r, n in RELACOES.items():
        faixas[r] = range(inicio, inicio + n)
        inicio += n
    return [i for r in nomes for i in faixas[r]]


def simbolos(malha: Malha, linhas: np.ndarray, horizonte: int, rotacao: str) -> np.ndarray:
    """Estado dos vizinhos de cada voo no corte, em inteiros de 16 bits: [voos, vizinhos, CAMPOS]."""
    saida = np.zeros((len(linhas), N_DIRETOS + N_INDIRETOS, len(CAMPOS)), np.int16)
    for i in range(0, len(linhas), 200_000):
        v = linhas[i : i + 200_000]
        partida = malha.partida_prog[v][:, None]
        viz = malha.vizinhos(v, horizonte)
        ant = np.full(len(v), -1) if rotacao == "sem" else malha.anterior(v, rotacao)
        viz["anterior"] = ant[:, None]
        diretos = np.concatenate([viz[r] for r in RELACOES], 1)
        pais = diretos[:, _posicoes(COM_ANTERIOR)]
        indiretos = np.full(pais.shape, -1) if rotacao == "sem" else malha.anterior(pais, rotacao)
        partida_pais = np.where(pais >= 0, malha.partida_prog[pais], 0)
        u = np.concatenate([diretos, indiretos], 1)
        seguinte = np.concatenate([np.broadcast_to(partida, diretos.shape), partida_pais], 1)
        e = malha.estado(u, partida - horizonte)
        campos = (
            e["existe"] + 2 * e["partiu"] + 4 * e["chegou"], e["atraso_partida"], e["atraso_min"], e["vencido"],
            seguinte - e["pronto"], seguinte - malha.chegada_prog[u], e["idade"],
            malha.partida_prog[u] - partida, malha.chegada_prog[u] - partida,
        )  # fmt: skip
        for k, c in enumerate(campos):
            saida[i : i + 200_000, :, k] = np.where(e["existe"], np.clip(c, -1440, 1440), 0)
    return saida


class Entrada:
    """Features tabulares da v0.4 para rede: log com sinal, padronização e indicador de ausência, medidos no treino."""

    def __init__(self, t: pa.Table):
        self.numericas = [c for c in colunas_de_entrada() if c not in CATEGORICAS]
        self.companhias = sorted(set(t["operator_code"].unique().to_pylist()))
        self.estat = {}
        for c in self.numericas:
            v = self._log(t[c].to_numpy())
            self.estat[c] = (float(np.nanmean(v)), float(np.nanstd(v)) or 1.0)

    @staticmethod
    def _log(v: np.ndarray) -> np.ndarray:
        return np.sign(v) * np.log1p(np.abs(v))

    def numeros(self, t: pa.Table, fonte: np.ndarray) -> np.ndarray:
        """Numéricas, ausências e a fonte da rotação (duas marcas: repetida e última chegada).

        Meia precisão basta para valores padronizados e corta a memória pela metade.
        """
        n = len(self.numericas)
        x = np.empty((t.num_rows, 2 * n + 2), np.float16)
        for k, c in enumerate(self.numericas):
            media, desvio = self.estat[c]
            v = self._log(t[c].to_numpy())
            nulo = np.isnan(v)
            x[:, k], x[:, n + k] = np.where(nulo, 0, (v - media) / desvio).clip(-8, 8), nulo
        x[:, 2 * n], x[:, 2 * n + 1] = fonte == 1, fonte == 2
        return x

    def categorias(self, t: pa.Table) -> np.ndarray:
        """Companhia (0 = nova), hora local, dia da semana e mês."""
        mapa = {c: k + 1 for k, c in enumerate(self.companhias)}
        d = t["operator_code"].combine_chunks().dictionary_encode()
        cia = np.array([mapa.get(v, 0) for v in d.dictionary.to_pylist()])[d.indices.to_numpy()]
        return np.column_stack([cia, *(t[c].to_numpy() for c in CATEGORICAS[1:])]).astype(np.int8)


class CodigoTemporal(nn.Module):
    """Tempo → cossenos de várias frequências, de minutos a um dia, com frequência e fase aprendidas."""

    def __init__(self, campos: int, dim: int):
        super().__init__()
        periodos = torch.logspace(math.log10(15), math.log10(1440), dim)
        self.frequencia = nn.Parameter((2 * math.pi / periodos).repeat(campos, 1))
        self.fase = nn.Parameter(torch.zeros(campos, dim))

    def forward(self, t: torch.Tensor) -> torch.Tensor:
        return torch.cos(t.unsqueeze(-1) * self.frequencia + self.fase).flatten(-2)


class CamadaGCN(nn.Module):
    """Média do nó com os vizinhos e um único peso para todos."""

    def __init__(self, d: int):
        super().__init__()
        self.peso = nn.Linear(d, d)

    def forward(self, h, viz, existe):
        m = existe.unsqueeze(-1).to(h.dtype)
        return self.peso((h + (viz * m).sum(-2)) / (1 + m.sum(-2)))


class CamadaSAGE(nn.Module):
    """Pesos separados para o nó e para a média dos vizinhos."""

    def __init__(self, d: int):
        super().__init__()
        self.proprio, self.vizinhos = nn.Linear(d, d), nn.Linear(d, d, bias=False)

    def forward(self, h, viz, existe):
        m = existe.unsqueeze(-1).to(h.dtype)
        return self.proprio(h) + self.vizinhos((viz * m).sum(-2) / m.sum(-2).clamp(min=1))


class CamadaGAT(nn.Module):
    """Média ponderada por atenção (forma GATv2), com o próprio nó entre os vizinhos."""

    def __init__(self, d: int, cabecas: int = 4):
        super().__init__()
        self.cabecas = cabecas
        self.destino, self.origem, self.saida = nn.Linear(d, d), nn.Linear(d, d, bias=False), nn.Linear(d, d)
        self.nota = nn.Parameter(torch.randn(cabecas, d // cabecas) / math.sqrt(d // cabecas))

    def forward(self, h, viz, existe):
        todos = torch.cat([h.unsqueeze(-2), viz], -2)
        mascara = torch.cat([torch.ones_like(existe[..., :1]), existe], -1)
        o = self.origem(todos).unflatten(-1, (self.cabecas, -1))
        a = (F.leaky_relu(o + self.destino(h).unsqueeze(-2).unflatten(-1, (self.cabecas, -1)), 0.2) * self.nota).sum(-1)
        a = a.masked_fill(~mascara.unsqueeze(-1), -1e9).softmax(-2)
        return self.saida((a.unsqueeze(-1) * o).sum(-3).flatten(-2))


CAMADAS = {"gcn": CamadaGCN, "graphsage": CamadaSAGE, "gat": CamadaGAT, "temporal": CamadaGAT}
MODELOS = ("mlp", "lstm", *CAMADAS)


class Rede(nn.Module):
    def __init__(self, tipo: str, n_numeros: int, n_companhias: int, oculta: int = 64, dropout: float = 0.1):
        super().__init__()
        if tipo not in MODELOS:
            raise ValueError(f"rede desconhecida: {tipo}")
        self.tipo, d = tipo, oculta
        self.embutidos = nn.ModuleList(nn.Embedding(n, k) for n, k in ((n_companhias + 1, 8), (24, 8), (8, 4), (13, 4)))
        self.tabular = nn.Sequential(nn.Linear(n_numeros + 24, 2 * d), nn.ReLU(), nn.Dropout(dropout), nn.Linear(2 * d, d))
        n_estado = N_ESTADO + 1  # a marca vira partiu e chegou
        if tipo == "lstm":
            self.lstm = nn.LSTM(n_estado + len(CAMPOS) - N_ESTADO, d, batch_first=True)
        elif tipo != "mlp":
            diretos = [i for r in RELACOES for i in _posicoes([r])[: RECENTES_NO_GRAFO if r == "recentes" else None]]
            relacao = [k for k, r in enumerate(RELACOES) for _ in _posicoes([r])]
            pais = _posicoes(COM_ANTERIOR)
            usados = diretos + [N_DIRETOS + k for k in range(N_INDIRETOS)]
            self.register_buffer("usados", torch.tensor(usados), persistent=False)
            tipos = [relacao[i] for i in diretos] + [len(RELACOES)] * N_INDIRETOS
            self.register_buffer("relacao", torch.tensor(tipos), persistent=False)
            self.register_buffer("pais", torch.tensor([diretos.index(i) for i in pais]), persistent=False)
            self.n_diretos = len(diretos)
            self.tempo = CodigoTemporal(len(CAMPOS) - N_ESTADO, 8) if tipo == "temporal" else None
            self.vizinho = nn.Linear(n_estado + (8 * (len(CAMPOS) - N_ESTADO) if self.tempo else 0), d)
            self.tipo_relacao = nn.Embedding(len(RELACOES) + 1, d)
            self.camada1, self.camada2 = CAMADAS[tipo](d), CAMADAS[tipo](d)
        self.cabeca = nn.Sequential(nn.Dropout(dropout), nn.Linear(d if tipo == "mlp" else 2 * d, d), nn.ReLU(), nn.Linear(d, 4))

    def _estado(self, s: torch.Tensor) -> torch.Tensor:
        marcas = s[..., 0].to(torch.uint8)
        numeros = s[..., 1:N_ESTADO].float() / 60
        return torch.cat([(marcas & 2 > 0).float().unsqueeze(-1), (marcas & 4 > 0).float().unsqueeze(-1), numeros], -1)

    def _sequencia(self, s: torch.Tensor) -> torch.Tensor:
        s = s[:, _posicoes(["recentes"])]
        x = torch.cat([self._estado(s), s[..., N_ESTADO:].float() / 60], -1)
        n = (s[..., 0] > 0).sum(1)
        # Da mais antiga para a mais nova, com as ausentes no fim: a saída é lida na última partida que existe.
        k = torch.arange(s.shape[1], device=s.device)
        ordem = torch.where(k < n[:, None], n[:, None] - 1 - k, k.expand(len(s), -1))
        h, _ = self.lstm(x.gather(1, ordem.unsqueeze(-1).expand_as(x)))
        ultimo = h[torch.arange(len(h), device=h.device), (n - 1).clamp(min=0)]
        return ultimo * (n > 0).unsqueeze(-1)

    def _grafo(self, h0: torch.Tensor, s: torch.Tensor) -> torch.Tensor:
        s = s[:, self.usados]
        x = self._estado(s)
        if self.tempo is not None:
            x = torch.cat([x, self.tempo(s[..., N_ESTADO:].float())], -1)
        existe = s[..., 0] > 0
        u = torch.relu(self.vizinho(x) + self.tipo_relacao(self.relacao))
        diretos, indiretos = u[:, : self.n_diretos], u[:, self.n_diretos :]
        ha_direto, ha_indireto = existe[:, : self.n_diretos], existe[:, self.n_diretos :]
        # 1ª camada: cada vizinho ouve o seu voo anterior e o voo previsto ouve os vizinhos. 2ª: ouve os vizinhos já atualizados.
        h1 = torch.relu(self.camada1(h0, diretos, ha_direto))
        ouvidos = torch.relu(self.camada1(diretos[:, self.pais], indiretos.unsqueeze(-2), ha_indireto.unsqueeze(-1)))
        diretos = diretos.index_copy(1, self.pais, ouvidos)
        return torch.relu(self.camada2(h1, diretos, ha_direto))

    def forward(self, numeros: torch.Tensor, categorias: torch.Tensor, simbolos: torch.Tensor | None) -> torch.Tensor:
        """[voos, 4]: P10 ≤ P50 ≤ P90 em minutos e o logito de atraso ≥ 15 min."""
        c = [e(categorias[:, k].long()) for k, e in enumerate(self.embutidos)]
        h = torch.relu(self.tabular(torch.cat([numeros.float(), *c], 1)))
        if self.tipo == "lstm":
            h = torch.cat([h, self._sequencia(simbolos)], 1)
        elif self.tipo != "mlp":
            h = torch.cat([h, self._grafo(h, simbolos)], 1)
        s = self.cabeca(h)
        p50 = s[:, 1]
        quantis = torch.stack([p50 - F.softplus(s[:, 0]), p50, p50 + F.softplus(s[:, 2])], 1) * ESCALA_ALVO
        return torch.cat([quantis, s[:, 3:]], 1)


def perda(saida: torch.Tensor, y: torch.Tensor) -> torch.Tensor:
    """Pinball dos três quantis (em unidades de saída) mais entropia cruzada do evento de atraso."""
    erro = (y.unsqueeze(1) - saida[:, :3]) / ESCALA_ALVO
    q = torch.tensor(QUANTIS, device=y.device)
    return torch.maximum(q * erro, (q - 1) * erro).sum(1).mean() + F.binary_cross_entropy_with_logits(
        saida[:, 3], (y >= ATRASO_LIMITE).float()
    )


def _dispositivo() -> torch.device:
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def treinar(
    tipo: str, numeros: np.ndarray, categorias: np.ndarray, simbolos_: np.ndarray | None, y: np.ndarray, n_companhias: int,
    semente: int, epocas: int, lote: int, taxa: float, decaimento: float, oculta: int, dropout: float,
    linhas: np.ndarray | None = None, inicial: dict | None = None,
) -> tuple[Rede, dict]:  # fmt: skip
    """Número fixo de épocas com taxa em ciclo único. `linhas` restringe o treino sem copiar os vetores.

    `inicial` são os pesos de uma rede já treinada: o treino continua dela (ajuste).
    """
    torch.manual_seed(semente)
    dev, sorteio = _dispositivo(), np.random.default_rng(semente)
    rede = Rede(tipo, numeros.shape[1], n_companhias, oculta, dropout).to(dev)
    if inicial is not None:
        rede.load_state_dict(inicial)
    linhas = np.arange(len(y)) if linhas is None else linhas
    passos = max(len(linhas) // lote, 1)
    otimizador = torch.optim.AdamW(rede.parameters(), lr=taxa, weight_decay=decaimento)
    ritmo = torch.optim.lr_scheduler.OneCycleLR(otimizador, taxa, total_steps=epocas * passos, pct_start=0.15)
    rede.train()
    inicio, historico = time.time(), []
    for _ in range(epocas):
        ordem, soma = sorteio.permutation(linhas), 0.0
        for k in range(passos):
            i = np.sort(ordem[k * lote : (k + 1) * lote])  # leitura em ordem é mais rápida; dentro do lote tanto faz
            saida = rede(*_lote(numeros, categorias, simbolos_, i, dev))
            custo = perda(saida, torch.from_numpy(y[i]).to(dev))
            otimizador.zero_grad(set_to_none=True)
            custo.backward()
            nn.utils.clip_grad_norm_(rede.parameters(), 1.0)
            otimizador.step()
            ritmo.step()
            soma += custo.item()
        historico.append(round(soma / passos, 5))
    return rede, {
        "parametros": sum(p.numel() for p in rede.parameters()),
        "perda_por_epoca": historico,
        "treino_s": round(time.time() - inicio, 1),
        "dispositivo": str(dev),
    }


def memoria_do_passo(rede: Rede, numeros: np.ndarray, categorias: np.ndarray, simbolos_: np.ndarray | None) -> int:
    """Bytes por voo que a rede guarda para a retropropagação, fora os pesos. Não depende da máquina."""
    guardados, pesos = {}, {p.untyped_storage().data_ptr() for p in rede.parameters()}

    def guardar(t: torch.Tensor) -> torch.Tensor:
        s = t.untyped_storage()
        if s.data_ptr() not in pesos:
            guardados[s.data_ptr()] = s.nbytes()
        return t

    rede.train()
    with torch.autograd.graph.saved_tensors_hooks(guardar, lambda t: t):
        saida = rede(*_lote(numeros, categorias, simbolos_, slice(None), next(rede.parameters()).device))
    del saida
    return sum(guardados.values()) // len(numeros)


def _lote(numeros, categorias, simbolos_, i, dev):
    s = None if simbolos_ is None else torch.from_numpy(np.array(simbolos_[i])).to(dev)
    return torch.from_numpy(numeros[i]).to(dev), torch.from_numpy(categorias[i]).to(dev), s


@torch.no_grad()
def prever(
    rede: Rede, numeros: np.ndarray, categorias: np.ndarray, simbolos_: np.ndarray | None, lote: int = 16_384
) -> np.ndarray:
    """[voos, 4]: P10, P50, P90 e probabilidade de atraso ≥ 15 min."""
    rede.eval()
    dev, partes = next(rede.parameters()).device, []
    for k in range(0, len(numeros), lote):
        s = rede(*_lote(numeros, categorias, simbolos_, slice(k, k + lote), dev))
        partes.append(torch.cat([s[:, :3], torch.sigmoid(s[:, 3:])], 1).cpu().numpy())
    return np.concatenate(partes).astype(np.float32)
