# notebooks

Exploração (exploration, quality, network, baselines, graph_ml). Só para explorar; a lógica reutilizável vai para `src/`.

## Treino na GPU do Colab

[![Abrir no Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/YUCAVALCANTE/project-daedalus/blob/main/notebooks/colab/treino_gnn.ipynb)

[`colab/treino_gnn.ipynb`](colab/treino_gnn.ipynb) treina a GNN numa GPU T4 gratuita: escolha **GPU** no tipo de ambiente
e rode tudo. Ele clona este repositório num commit exato, não instala nada, não pede token e grava modelo, métricas e um
manifesto com SHA-256 na sessão ou no seu Drive. Decisão e limites do Colab no [ADR 0007](../docs/adr/0007-treino-gnn-na-gpu-do-colab.md).

Para disparar do terminal, sem abrir o navegador, use a CLI oficial do Colab (Linux e macOS):

```bash
uv tool install google-colab-cli==0.8.1
colab auth                                   # uma vez; o token fica no seu chaveiro
python ferramentas/colab/disparar_treino.py  # treina o commit atual numa T4 e traz artefatos/ de volta
```

O mesmo treino roda na CPU local: `python -m daedalus.machine_learning.treino --saida artefatos/local`.

Regras: notebook entra no Git **sem saídas** e sem segredos (o CI confere), e o teste final (2025) nunca é usado em treino.
Até a v0.3, os dados são sintéticos e servem só para validar o caminho.
