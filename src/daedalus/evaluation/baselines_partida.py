"""Benchmarks E01 (mediana × regressão) e E02 (regressão × XGBoost) do atraso de partida.

Treina com as features de 2019–2023, mede em 2024 e grava métricas, relatório e a proveniência no contrato `experiment_run`.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import tomllib
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

from daedalus.domain.contratos import validar
from daedalus.evaluation import metricas, particoes
from daedalus.ingestion.bts import Mes, Pastas
from daedalus.machine_learning.baselines import MedianaHistorica, Regressao, XGBoost, alvo
from daedalus.machine_learning.features import ATRASO_LIMITE, HORIZONTES, caminho_features
from daedalus.storage.arquivos import escrita_atomica, gravar_json, sha256_arquivo

CONFIG_PADRAO = Path("configs/experiments/e01-e02.toml")
CHAVES = {
    "": {"semente", "horizontes", "treinos", "mediana", "regressao", "xgboost", "bootstrap"},
    "mediana": {"minimo_observacoes"},
    "regressao": {"iteracoes", "penalidade"},
    "xgboost": {
        "max_depth", "eta", "min_child_weight", "subsample", "colsample_bytree", "rodadas_maximas", "paciencia", "parada_inicio",
    },
    "bootstrap": {"reamostras"},
}  # fmt: skip
TREINOS = {"sem_pandemia": False, "todos": True}
MODELOS = ("mediana", "regressao", "xgboost")
COMPARACOES = (("E01", "mediana", "regressao"), ("E02", "regressao", "xgboost"))


def carregar_config(caminho: Path) -> dict:
    """Lê o TOML e exige exatamente as chaves esperadas: um typo ou uma chave faltando é erro."""
    with open(caminho, "rb") as f:
        config = tomllib.load(f)
    for secao, esperadas in CHAVES.items():
        achadas = set(config if not secao else config.get(secao, {}))
        if achadas != esperadas:
            raise ValueError(f"configuração {secao or 'raiz'}: chaves diferentes do esperado {sorted(achadas ^ esperadas)}")
    if fora := set(config["horizontes"]) - set(HORIZONTES):
        raise ValueError(f"horizontes sem features: {sorted(fora)}")
    if fora := set(config["treinos"]) - set(TREINOS):
        raise ValueError(f"treinos desconhecidos: {sorted(fora)}")
    if particoes.particao(Mes.de_texto(config["xgboost"]["parada_inicio"])) != "treino":
        raise ValueError("a parada antecipada precisa usar meses de treino")
    return config


def _ler(meses: list[Mes], h: int, pastas: Pastas) -> pa.Table:
    particoes.exigir_desbloqueado(meses, "o experimento")
    caminhos = [caminho_features(pastas, m, h) for m in meses]
    if faltam := [c for c in caminhos if not c.exists()]:
        raise FileNotFoundError(f"{faltam[0]} não existe; rode `daedalus features {pastas.fonte}` antes")
    return pa.concat_tables([pq.read_table(c, partitioning=None) for c in caminhos]).combine_chunks()


def _semanas(datas: pa.ChunkedArray) -> np.ndarray:
    """Bloco de sete dias a que cada voo pertence, a partir de 1º de janeiro de 2024."""
    dias = pc.cast(datas, pa.int32()).to_numpy() - (date(2024, 1, 1) - date(1970, 1, 1)).days
    return np.unique(dias // 7, return_inverse=True)[1]


def _treinar(nome: str, treino: pa.Table, config: dict):
    if nome == "mediana":
        return MedianaHistorica(**config["mediana"]).treinar(treino)
    if nome == "regressao":
        return Regressao(**config["regressao"]).treinar(treino)
    opcoes = dict(config["xgboost"])
    m = Mes.de_texto(opcoes.pop("parada_inicio"))
    parada = pc.greater_equal(treino["data_local"], pa.scalar(date(m.ano, m.mes, 1))).to_numpy()
    return XGBoost(semente=config["semente"], **opcoes).treinar(treino, parada)


def _subgrupos(valida: pa.Table, y: np.ndarray, previstos: dict, base: dict) -> list[dict]:
    linhas = []
    mes = pc.cast(valida["prog_mes"], pa.string())
    for tipo, coluna in (("companhia", valida["operator_code"]), ("mes", mes)):
        for valor in sorted(pc.unique(coluna).to_pylist()):
            s = pc.equal(coluna, valor).to_numpy()
            for modelo, (atraso, _) in previstos.items():
                r = {**base, "modelo": modelo, "grupo": tipo, "valor": valor, "voos": int(s.sum())}
                linhas.append({**r, **metricas.erros(y[s], atraso[s])})
    return linhas


def _horizonte(h: int, treinos: list[str], config: dict, pastas: Pastas, avisar) -> tuple[list[dict], list[dict], dict]:
    valida = _ler(particoes.meses_validacao(), h, pastas)
    y = alvo(valida).astype(np.float64)
    atrasado, bloco = y >= ATRASO_LIMITE, _semanas(valida["data_local"])
    pesos = metricas.pesos_bootstrap(int(bloco.max()) + 1, config["bootstrap"]["reamostras"], config["semente"])
    linhas, grupos, extras = [], [], {}
    for nome_treino in treinos:
        treino = _ler(particoes.meses_treino(TREINOS[nome_treino]), h, pastas)
        base = {"horizonte_min": h, "treino": nome_treino}
        previstos, amostras = {}, {}
        for nome in MODELOS:
            modelo = _treinar(nome, treino, config)
            previstos[nome] = atraso, prob = modelo.prever(valida)
            amostras[nome] = {
                "mae": metricas.mae_reamostrado(y, atraso, bloco, pesos),
                "pr_auc": metricas.pr_auc_reamostrada(atrasado, prob, bloco, pesos),
            }
            r = {**base, "modelo": nome, "voos_treino": treino.num_rows, "voos_validacao": len(y)}
            r |= metricas.erros(y, atraso)
            r |= {"mae_ic95": metricas.intervalo(amostras[nome]["mae"]), "pr_auc": metricas.pr_auc(atrasado, prob)}
            r |= {"pr_auc_ic95": metricas.intervalo(amostras[nome]["pr_auc"]), "taxa_atrasados": float(atrasado.mean())}
            linhas.append(r)
            avisar(f"{h} min, {nome_treino}, {nome}: MAE {r['mae_min']:.2f}, PR-AUC {r['pr_auc']:.3f}")
            if nome == "xgboost":
                extras[nome_treino] = {"rodadas": modelo.rodadas, "importancia": modelo.importancia()}
        por_nome = {r["modelo"]: r for r in linhas if r["treino"] == nome_treino}
        extras.setdefault(nome_treino, {})["comparacoes"] = {
            e: {
                "de": a,
                "para": b,
                "mae_diferenca": por_nome[b]["mae_min"] - por_nome[a]["mae_min"],
                "mae_ic95": metricas.intervalo(amostras[b]["mae"] - amostras[a]["mae"]),
                "pr_auc_diferenca": por_nome[b]["pr_auc"] - por_nome[a]["pr_auc"],
                "pr_auc_ic95": metricas.intervalo(amostras[b]["pr_auc"] - amostras[a]["pr_auc"]),
            }
            for e, a, b in COMPARACOES
        }
        grupos += _subgrupos(valida, y, previstos, base)
    return linhas, grupos, extras


def _versao_dos_dados(horizontes: list[int], pastas: Pastas) -> str:
    h = hashlib.sha256()
    for m in particoes.meses_treino(True) + particoes.meses_validacao():
        for hz in horizontes:
            caminho = caminho_features(pastas, m, hz)
            if caminho.exists():
                meta = {k.decode(): v.decode() for k, v in (pq.read_schema(caminho).metadata or {}).items()}
                h.update(json.dumps([str(m), hz, meta], sort_keys=True).encode())
    return h.hexdigest()


def _commit() -> str:
    """Commit atual, exigindo que o código versionado não tenha mudança pendente."""
    raiz = Path(__file__).parent

    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(raiz), *args], check=True, capture_output=True, text=True).stdout.strip()

    if git("status", "--porcelain", "--untracked-files=no", "--", str(raiz.parent)):
        raise ValueError("há mudanças sem commit em src/daedalus; faça o commit antes para o resultado ser rastreável")
    return git("rev-parse", "HEAD")


def _agora() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _n(v: float, casas: int = 2) -> str:
    return f"{v:.{casas}f}".replace(".", ",").replace("-", "−")


def _ic(par: list[float], casas: int = 2) -> str:
    return f"[{_n(par[0], casas)}; {_n(par[1], casas)}]"


def relatorio(linhas: list[dict], extras: dict, execucao: dict) -> str:
    md = [
        "# E01 e E02: atraso de partida",
        "",
        "Resultado observado na validação (2024). Protocolo no ADR 0010; o teste final (2025) não foi lido.",
        f"Execução `{execucao['run_id']}` · código `{execucao['code_commit'][:12]}` · dados `{execucao['data_version'][:12]}`.",
        "",
    ]
    nomes = {"mediana": "Mediana histórica", "regressao": "Regressão linear", "xgboost": "XGBoost"}
    titulos = {"sem_pandemia": "Treino principal (sem mar/2020 a dez/2021)", "todos": "Sensibilidade: treino com todos os meses"}
    for treino in dict.fromkeys(r["treino"] for r in linhas):
        md += [
            f"## {titulos[treino]}", "",
            "| Horizonte | Modelo | MAE (min) | IC 95% | RMSE | Viés | PR-AUC ≥ 15 min | IC 95% |",
            "|---|---|---:|---|---:|---:|---:|---|",
        ]  # fmt: skip
        for r in (r for r in linhas if r["treino"] == treino):
            md.append(
                f"| {r['horizonte_min']} min | {nomes[r['modelo']]} | {_n(r['mae_min'])} | {_ic(r['mae_ic95'])} | "
                f"{_n(r['rmse_min'])} | {_n(r['vies_min'])} | {_n(r['pr_auc'], 3)} | {_ic(r['pr_auc_ic95'], 3)} |"
            )
        md += [
            "", "Diferença pareada nas mesmas semanas (MAE negativo e PR-AUC positiva favorecem o segundo modelo):", "",
            "| Benchmark | Horizonte | Diferença de MAE | IC 95% | Diferença de PR-AUC | IC 95% |", "|---|---|---:|---|---:|---|",
        ]  # fmt: skip
        for e, _, _ in COMPARACOES:
            for h, por_treino in extras.items():
                c = por_treino[treino]["comparacoes"][e]
                md.append(
                    f"| {e} {nomes[c['de']]} → {nomes[c['para']]} | {h} min | {_n(c['mae_diferenca'])} | {_ic(c['mae_ic95'])} | "
                    f"{_n(c['pr_auc_diferenca'], 3)} | {_ic(c['pr_auc_ic95'], 3)} |"
                )
        md.append("")
    base = {r["horizonte_min"]: r for r in linhas}
    md += ["## Voos avaliados", "", "| Horizonte | Voos em 2024 | Com atraso ≥ 15 min |", "|---|---:|---:|"]
    for h, r in base.items():
        voos = f"{r['voos_validacao']:,}".replace(",", ".")
        md.append(f"| {h} min | {voos} | {_n(100 * r['taxa_atrasados'], 1)}% |")
    return "\n".join(md) + "\n"


def executar(config_caminho: Path, pastas: Pastas, avisar=print) -> Path:
    config = carregar_config(config_caminho)
    commit, inicio = _commit(), _agora()
    run_id = f"e01-e02-{inicio.replace(':', '').replace('-', '')}"
    pasta = pastas.raiz / "reports" / "experimentos" / run_id
    execucao = {
        "run_id": run_id,
        "data_version": _versao_dos_dados(config["horizontes"], pastas),
        "config_hash": sha256_arquivo(config_caminho),
        "code_commit": commit,
        "seed": config["semente"],
        "status": "running",
        "started_at": inicio,
    }
    linhas, grupos, extras = [], [], {}
    for h in config["horizontes"]:
        a, b, extras[str(h)] = _horizonte(h, config["treinos"], config, pastas, avisar)
        linhas, grupos = linhas + a, grupos + b
    gravar_json(pasta / "metricas.json", {"resultados": linhas, "por_horizonte": extras, "config": config})
    with escrita_atomica(pasta / "subgrupos.csv") as tmp:
        pacsv.write_csv(pa.Table.from_pylist(grupos), tmp)
    with escrita_atomica(pasta / "relatorio.md") as tmp:
        tmp.write_text(relatorio(linhas, extras, execucao), encoding="utf-8")
    artefatos = [{"path": n, "sha256": sha256_arquivo(pasta / n)} for n in ("metricas.json", "relatorio.md", "subgrupos.csv")]
    execucao |= {"status": "finished", "finished_at": _agora(), "artifacts": artefatos}
    if erros := validar("experiment_run", execucao):
        raise ValueError(f"experiment_run inválido: {erros}")
    gravar_json(pasta / "execucao.json", execucao)
    return pasta / "relatorio.md"
