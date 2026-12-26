"""Redes da v0.5: forma da saída, uso de cada vizinho, sentido das mensagens e treino num sinal conhecido."""

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from daedalus.machine_learning import redes  # noqa: E402

N_VIZ = redes.N_DIRETOS + redes.N_INDIRETOS
GRAFOS = tuple(redes.CAMADAS)


def _entradas(n=64, semente=0):
    rng = np.random.default_rng(semente)
    s = rng.integers(-120, 240, (n, N_VIZ, len(redes.CAMPOS))).astype(np.int16)
    s[..., 0] = rng.choice([0, 1, 3, 7], (n, N_VIZ))
    s[s[..., 0] == 0] = 0
    numeros = rng.normal(size=(n, 10)).astype(np.float32)
    categorias = np.column_stack([rng.integers(0, k, n) for k in (5, 24, 7, 12)]).astype(np.int8)
    return numeros, categorias, s


def _rede(tipo):
    torch.manual_seed(0)
    return redes.Rede(tipo, 10, 4, oculta=16).eval()


@pytest.mark.parametrize("tipo", redes.MODELOS)
def test_quantis_em_ordem_e_probabilidade(tipo):
    p = redes.prever(_rede(tipo), *_entradas())
    assert p.shape == (64, 4) and (np.diff(p[:, :3], axis=1) >= 0).all() and ((p[:, 3] > 0) & (p[:, 3] < 1)).all()


@pytest.mark.parametrize("tipo", redes.MODELOS)
def test_cada_rede_so_ve_os_vizinhos_que_lhe_cabem(tipo):
    rede, (numeros, categorias, s) = _rede(tipo), _entradas()
    s[..., 0] = 7
    antes = redes.prever(rede, numeros, categorias, s)
    recentes = redes._posicoes(["recentes"])
    if tipo == "mlp":
        vistos = set()
    elif tipo == "lstm":
        vistos = set(recentes)
    else:
        vistos = set(range(N_VIZ)) - set(recentes[redes.RECENTES_NO_GRAFO :])
    for k in range(N_VIZ):
        outro = s.copy()
        outro[:, k, 1:4] += 500
        assert np.array_equal(antes, redes.prever(rede, numeros, categorias, outro)) == (k not in vistos), k


@pytest.mark.parametrize("tipo", GRAFOS)
def test_ausente_nao_conta_e_so_a_temporal_ve_o_tempo(tipo):
    rede, (numeros, categorias, s) = _rede(tipo), _entradas()
    antes = redes.prever(rede, numeros, categorias, s)
    lixo = s.copy()
    lixo[s[..., 0] == 0, 1:] = 999  # vizinho sem a marca de existência
    assert np.allclose(antes, redes.prever(rede, numeros, categorias, lixo), atol=1e-5)
    tempo = s.copy()
    tempo[..., redes.N_ESTADO :] += 300
    assert np.allclose(antes, redes.prever(rede, numeros, categorias, tempo)) == (tipo != "temporal")


def test_lstm_le_da_partida_mais_antiga_para_a_mais_nova():
    rede = _rede("lstm")
    _, _, s = _entradas(4)
    r = redes._posicoes(["recentes"])
    s[:, r] = 0
    s[:, r[0], :] = [7, 30, 30, 0, 0, 0, 10, -60, 30]
    s[:, r[1], :] = [7, 90, 90, 0, 0, 0, 50, -90, 0]
    recebido = {}
    rede.lstm.register_forward_hook(lambda m, e, saida: recebido.update(x=e[0]))
    rede._sequencia(torch.from_numpy(s))
    assert recebido["x"][0, :2, 2].tolist() == [1.5, 0.5] and not recebido["x"][0, 2:].any()


@pytest.mark.parametrize("tipo", GRAFOS)
def test_aprende_um_atraso_que_so_existe_no_grafo(tipo):
    numeros, categorias, s = _entradas(6000)
    s[..., 0], s[..., 1:] = 0, 0
    atraso = np.random.default_rng(1).integers(0, 120, 6000)
    s[:, 0, 0], s[:, 0, 2] = 7, atraso  # só o voo anterior carrega o sinal
    y = (atraso + np.random.default_rng(2).normal(0, 2, 6000)).astype(np.float32)
    opcoes = {"epocas": 12, "lote": 256, "taxa": 5e-3, "decaimento": 0.0, "oculta": 16, "dropout": 0.0}
    rede, info = redes.treinar(tipo, numeros, categorias, s, y, 4, semente=0, **opcoes)
    p = redes.prever(rede, numeros, categorias, s)
    assert np.abs(p[:, 1] - y).mean() < 8 < np.abs(np.median(y) - y).mean() / 3
    assert info["parametros"] > 0 and info["perda_por_epoca"][-1] < info["perda_por_epoca"][0]


def test_simbolos_seguem_a_malha():
    from daedalus.temporal_graph.malha import montar
    from test_malha import _silver

    m, _ = montar(_silver(dias=33))
    linhas = np.arange(m.n - 200, m.n)
    s = {r: redes.simbolos(m, linhas, 60, r) for r in redes.ROTACOES}
    assert np.array_equal(s["inferida"][:, 0, 0] > 0, m.inferido[linhas] >= 0)
    assert np.array_equal(s["observada"][:, 0, 0] > 0, m.observado[linhas] >= 0)
    assert not s["sem"][:, 0].any() and not s["sem"][:, redes.N_DIRETOS :].any()
    outros = slice(1, redes.N_DIRETOS)  # a rotação não muda os demais vizinhos
    assert np.array_equal(s["sem"][:, outros], s["inferida"][:, outros])
    folga, solo = s["observada"][:, 0, redes.CAMPOS.index("folga")], s["observada"][:, 0, redes.CAMPOS.index("solo")]
    atraso = s["observada"][:, 0, redes.CAMPOS.index("atraso_min")]
    assert np.array_equal(folga, solo - atraso)
