# ADR 0007: Treino das GNN na GPU do Google Colab, disparado pela pessoa e nunca pelo CI

- **Status:** aceita (v0.5, preparação)
- **Data:** 2026-12-12

## Contexto

O processamento do Daedalus é local e em lote ([ADR 0002](0002-persistencia-colunar.md), [ADR 0006](0006-sem-infra-distribuida-no-mvp.md)).
Os baselines tabulares rodam bem na CPU, mas a v0.5 (GCN, GraphSAGE, GAT, modelo temporal, várias sementes e intervalos de
confiança) pode precisar de GPU. Não há GPU local nem orçamento previsto. O Google Colab oferece uma T4 gratuita.

O que vale saber sobre o Colab, conferido em dezembro de 2026:

- **Gratuito tem limite e não tem garantia.** A sessão dura no máximo 12 horas, cai por ociosidade, e o tipo e a
  disponibilidade de GPU variam ([FAQ do Colab](https://research.google.com/colaboratory/faq.html)). Treinos longos precisam
  gravar checkpoints.
- **Existe CLI oficial.** A [`google-colab-cli`](https://github.com/googlecolab/google-colab-cli) (Google, versão 0.8.1 de
  5/12/2026, ainda 0.x) cria uma VM com GPU, roda um script ou notebook local, baixa arquivos e desliga a VM (`colab new`,
  `colab exec`, `colab download`, `colab stop`). Autentica com OAuth da conta Google (ou ADC do gcloud) e roda em Linux e
  macOS. Só a T4 é gratuita; L4, A100 e H100 gastam unidades de computação pagas.
- **Uso automatizado no plano gratuito é tolerado, não garantido.** O FAQ diz que runtimes gratuitos podem ser encerrados
  sem aviso quando usados sem a interface do notebook ou por controle remoto, e prioriza quem está programando
  interativamente.

## Decisão

Dois caminhos, ambos com a credencial só na máquina de quem dispara:

1. **Notebook versionado com botão "Abrir no Colab"** (`notebooks/colab/treino_gnn.ipynb`). Clona o repositório público
   num commit exato, usa o PyTorch que já vem no Colab (nada é instalado), treina e grava os artefatos na sessão ou no
   Drive de quem abriu. Caminho principal: gratuito e dentro do uso que o Colab prioriza.
2. **Disparo pelo terminal** (`ferramentas/colab/disparar_treino.py`, com a CLI oficial). Treina o commit atual (limpo e já
   enviado ao GitHub), baixa `artefatos.tar.gz`, confere os SHA-256 do manifesto e desliga a VM mesmo em caso de erro.

O código de treino é um só (`python -m daedalus.machine_learning.treino`) e roda igual no Colab, em outra nuvem ou na CPU
local. Cada execução grava `manifesto.json` com commit, versões, dispositivo e hash de cada arquivo.

**O GitHub Actions não dispara treino no Colab.** Para isso o repositório público guardaria como segredo um token OAuth da
conta Google com escopos `colaboratory` e `cloud-platform`, que dá acesso a muito mais do que o treino precisa, e um job sem
pessoa na frente é justamente o uso que o plano gratuito pode encerrar.

## Alternativas para quando precisar de "disparar e esquecer"

| Opção | Custo | Disparo automático | Credencial | Quando faz sentido |
|---|---|---|---|---|
| Colab + notebook (escolhida) | grátis (T4) | não, uma pessoa clica | nenhuma no repositório | experimentos e ajustes da v0.5 |
| Colab + CLI (escolhida) | grátis (T4) ou unidades pagas | do terminal, não do CI | OAuth no chaveiro local | rodadas repetidas a partir do commit atual |
| Kaggle Notebooks + API oficial (`kaggle kernels push` com GPU ligada) | grátis, cota semanal de GPU (cerca de 30 h) | sim, por `workflow_dispatch` | token da API Kaggle, restrito à conta Kaggle | lote de sementes sem ninguém olhando |
| GPU alugada por hora (RunPod, Lambda, Vast.ai, Modal e afins) | pago por hora | sim, por API | chave do provedor com limite de gasto | benchmark final da v1.0 com prazo |

Se um treino sem pessoa na frente virar necessidade medida, a ordem é: Kaggle em `workflow_dispatch`, com o token num
*environment* protegido que exige aprovação manual e nunca disponível para pull requests; depois GPU alugada com limite de
gasto. Qualquer uma delas entra por um novo ADR.

## Consequências

- Zero custo e nenhum segredo no repositório ou no CI.
- Resultado sempre ligado a um commit público e conferível por hash; o teste final (2025) nunca entra num treino, porque o
  carregador recusa a partição `teste`.
- O Colab gratuito pode cair no meio: treinos longos precisam de checkpoint e de dados no Drive.
- A CLI do Colab é 0.x e pode mudar; a versão fica fixada na documentação e o disparador falha cedo se não a encontrar.
- Até a v0.3 entregar as rotações reais, o treino usa um grafo sintético que valida o caminho, não o modelo.
