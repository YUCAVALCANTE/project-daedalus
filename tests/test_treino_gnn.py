"""Treino da GNN: configuração, notebook do Colab, disparador e (com PyTorch instalado) o treino em si."""

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

from daedalus.machine_learning.treino import carregar_config

RAIZ = Path(__file__).resolve().parent.parent
NOTEBOOK = RAIZ / "notebooks/colab/treino_gnn.ipynb"
CONFIG = RAIZ / "configs/models/gnn-graphsage.toml"
BADGE = "https://colab.research.google.com/github/YUCAVALCANTE/project-daedalus/blob/main/notebooks/colab/treino_gnn.ipynb"
SEGREDO = re.compile(r"(ghp_|github_pat_|AKIA|AIza|ya29\.|sk-[A-Za-z0-9]{20}|-----BEGIN|KAGGLE_KEY|userdata\.get)")


def carregar_modulo(caminho: Path):
    spec = importlib.util.spec_from_file_location(caminho.stem, caminho)
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[caminho.stem] = modulo
    spec.loader.exec_module(modulo)
    return modulo


def test_config_versionada_carrega_e_rejeita_chave_desconhecida(tmp_path):
    config = carregar_config(CONFIG)
    assert config["dados"]["origem"] == "sintetico"
    errada = tmp_path / "errada.toml"
    errada.write_text("[treino]\nepocass = 10\n")
    with pytest.raises(ValueError, match="treino.epocass"):
        carregar_config(errada)


def test_notebook_limpo_sem_segredos_e_com_badge():
    texto = NOTEBOOK.read_text(encoding="utf-8")
    nb = json.loads(texto)
    for celula in nb["cells"]:
        if celula["cell_type"] == "code":
            assert celula["outputs"] == [] and celula["execution_count"] is None, "notebook com saída commitada"
    assert not SEGREDO.search(texto)
    assert "pip install" not in texto, "o notebook usa o PyTorch do Colab; dependência nova entra pelo repositório"
    assert BADGE in texto
    for doc in ("notebooks/README.md", "README.md"):
        assert BADGE in (RAIZ / doc).read_text(encoding="utf-8"), doc


def test_job_valida_parametros():
    job = carregar_modulo(RAIZ / "ferramentas/colab/job_treino.py")
    assert job.PARAMETROS is None
    job.validar(job.argparse.Namespace(commit="a" * 40, config="configs/models/gnn-graphsage.toml", dados="sintetico"))
    for ruim in (
        {"commit": "main"},
        {"config": "../segredo.toml"},
        {"config": "configs/../../x.toml"},
        {"dados": "/etc/passwd"},
        {"dados": "/content/drive/MyDrive/../x"},
    ):
        args = {"commit": "a" * 40, "config": "configs/models/gnn-graphsage.toml", "dados": "sintetico", **ruim}
        with pytest.raises(SystemExit):
            job.validar(job.argparse.Namespace(**args))


def test_disparador_fixa_parametros_como_literal(tmp_path):
    disparar = carregar_modulo(RAIZ / "ferramentas/colab/disparar_treino.py")
    parametros = ["--commit", "b" * 40, "--dados", "/content/drive/MyDrive/x'); import os #"]
    caminho = disparar.montar_job(parametros, tmp_path)
    gerado = carregar_modulo(caminho)
    assert gerado.PARAMETROS == parametros


def test_treino_sintetico_grava_artefatos_conferiveis(tmp_path):
    pytest.importorskip("torch")
    from daedalus.machine_learning.treino import treinar

    config = carregar_config(CONFIG)
    config["treino"]["epocas"] = 40
    metricas = treinar(config, "sintetico", tmp_path, commit="c" * 40, dispositivo="cpu")
    assert metricas["validacao"]["mae_p50"] < metricas["baseline_mediana_treino"]["mae_p50"]
    disparar = carregar_modulo(RAIZ / "ferramentas/colab/disparar_treino.py")
    manifesto = disparar.conferir(tmp_path)
    assert manifesto["commit"] == "c" * 40
    assert set(manifesto["arquivos"]) == {"modelo.pt", "metricas.json", "config.json"}


def test_quantis_monotonicos_e_sem_mensagem_do_futuro():
    torch = pytest.importorskip("torch")
    from daedalus.machine_learning.gnn import GraphSAGEQuantis

    torch.manual_seed(0)
    modelo = GraphSAGEQuantis(3, oculta=8).eval()
    x = torch.randn(4, 3)
    arestas = torch.tensor([[0, 1, 2], [1, 2, 3]])  # rotação 0 -> 1 -> 2 -> 3
    saida = modelo(x, arestas)
    assert (saida[:, 1:] >= saida[:, :-1]).all()
    x2 = x.clone()
    x2[3] += 100  # mudar o último voo não pode afetar os anteriores
    assert torch.allclose(modelo(x2, arestas)[:3], saida[:3])


def test_parquet_recusa_teste_final(tmp_path):
    pd = pytest.importorskip("pandas")
    pytest.importorskip("pyarrow")
    pytest.importorskip("torch")
    from daedalus.machine_learning.treino import carregar_parquet

    pd.DataFrame({"id": [1, 2], "alvo": [5.0, 9.0], "particao": ["treino", "teste"], "margem": [30, 40]}).to_parquet(
        tmp_path / "voos.parquet"
    )
    pd.DataFrame({"origem": [1], "destino": [2]}).to_parquet(tmp_path / "conexoes.parquet")
    with pytest.raises(ValueError, match="teste"):
        carregar_parquet(tmp_path)
