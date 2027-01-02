"""Benchmarks E03, E04, E05 e E08: XGBoost × redes neurais, com e sem grafo e rotação (ADR 0011).

Cada modelo treinado grava as previsões de 2024 em disco, então uma execução interrompida continua de onde parou, desde que
código, configuração e dados sejam os mesmos. As métricas e o relatório saem só dessas previsões.
"""

from __future__ import annotations

import hashlib
import shutil
import tomllib
from datetime import date
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv

from daedalus.domain.contratos import validar
from daedalus.evaluation import metricas, particoes
from daedalus.evaluation.baselines_partida import _agora, _commit, _ic, _ler, _n, _semanas, _subgrupos, _versao_dos_dados
from daedalus.ingestion.bts import Mes, Pastas
from daedalus.machine_learning import features_grafo
from daedalus.machine_learning.baselines import XGBoost, alvo
from daedalus.machine_learning.features import ATRASO_LIMITE, HORIZONTES
from daedalus.storage.arquivos import escrita_atomica, gravar_json, ler_json, sha256_arquivo
from daedalus.temporal_graph import malha as mg

CONFIG_PADRAO = Path("configs/experiments/e03-e08.toml")
CHAVES = {
    "": {"horizonte_principal", "outros_horizontes", "sementes", "selecao_inicio", "xgboost", "rede", "bootstrap"},
    "xgboost": {"max_depth", "eta", "min_child_weight", "subsample", "colsample_bytree", "rodadas_maximas", "paciencia"},
    "rede": {"oculta", "dropout", "epocas", "lote", "taxa", "decaimento"},
    "bootstrap": {"reamostras"},
}
# XGBoost: nome → (usa a vizinhança?, rotação)
ARVORES = {
    "xgboost": (False, None),
    "xgboost_viz": (True, None),
    "xgboost_grafo": (True, "inferida"),
    "xgboost_teto": (True, "observada"),
}
COM_QUANTIS = ("xgboost", "xgboost_grafo")  # só no horizonte principal: é o alvo mais caro de treinar nas árvores
CANDIDATAS = ("gcn", "graphsage", "gat")
NOMES = {
    "xgboost": "XGBoost (v0.4)",
    "xgboost_viz": "XGBoost + vizinhos",
    "xgboost_grafo": "XGBoost + vizinhos + rotação inferida",
    "xgboost_teto": "XGBoost + vizinhos + rotação observada (teto)",
    "mlp": "MLP (sem vizinhos)",
    "lstm": "LSTM",
    "gcn": "GCN",
    "graphsage": "GraphSAGE",
    "gat": "GAT",
    "temporal": "GAT temporal",
}


def nome_legivel(modelo: str) -> str:
    base, _, rotacao = modelo.partition(":")
    sufixo = {"": "", "sem": " sem rotação", "observada": " com rotação observada (teto)"}[rotacao]
    return NOMES[base] + sufixo


def carregar_config(caminho: Path) -> dict:
    with open(caminho, "rb") as f:
        config = tomllib.load(f)
    for secao, esperadas in CHAVES.items():
        achadas = set(config if not secao else config.get(secao, {}))
        if achadas != esperadas:
            raise ValueError(f"configuração {secao or 'raiz'}: chaves diferentes do esperado {sorted(achadas ^ esperadas)}")
    horizontes = [config["horizonte_principal"], *config["outros_horizontes"]]
    if set(horizontes) - set(HORIZONTES) or len(set(horizontes)) != len(horizontes):
        raise ValueError(f"horizontes sem features ou repetidos: {horizontes}")
    if not config["sementes"]:
        raise ValueError("é preciso ao menos uma semente")
    if particoes.particao(Mes.de_texto(config["selecao_inicio"])) != "treino":
        raise ValueError("a seleção precisa usar meses de treino")
    return config


def comparacoes(principal: bool, representante: str) -> list[tuple[str, str, str]]:
    """(benchmark, de, para) de cada horizonte."""
    comuns = [
        ("E03", "xgboost", "lstm"),
        ("E04", "xgboost_grafo", representante),
        ("Grafo no XGBoost", "xgboost", "xgboost_grafo"),
    ]
    if not principal:
        return comuns
    return [
        comuns[0],
        *(("E04", "xgboost_grafo", c) for c in CANDIDATAS),
        ("E05", "gat", "temporal"),
        ("E08", "xgboost_viz", "xgboost_grafo"),
        ("E08", "xgboost_grafo", "xgboost_teto"),
        ("E08", f"{representante}:sem", representante),
        ("E08", representante, f"{representante}:observada"),
        comuns[2],
        ("Grafo na rede", "mlp", representante),
        ("Rede × árvores, sem grafo", "xgboost", "mlp"),
        ("Extra", "xgboost_grafo", "temporal"),
    ]


class Dados:
    """Treino e validação de um horizonte. Os símbolos das redes ficam em disco, lidos por mapeamento de memória."""

    def __init__(self, h: int, malha: mg.Malha, resumo: dict, pastas: Pastas, rascunho: Path, selecao_inicio: str,
                 treino: list[Mes] | None = None, filtro=lambda t: t):  # fmt: skip
        self.h, self.malha, self.rascunho = h, malha, rascunho
        self.tabela, self.linhas = {}, {}
        for parte, meses in (("treino", treino or particoes.meses_treino(False)), ("valida", particoes.meses_validacao())):
            por_mes = [(m, filtro(_ler([m], h, pastas))) for m in meses]
            self.tabela[parte] = pa.concat_tables([t for _, t in por_mes]).combine_chunks()
            self.linhas[parte] = np.concatenate([mg.linhas_de(t["flight_id"], m, pastas, resumo) for m, t in por_mes])
        m = Mes.de_texto(selecao_inicio)
        self.parada = pc.greater_equal(self.tabela["treino"]["data_local"], pa.scalar(date(m.ano, m.mes, 1))).to_numpy()
        self.y = {p: alvo(t) for p, t in self.tabela.items()}
        self._rede = None

    def grafo(self, parte: str, rotacao: str | None) -> tuple[list[str], np.ndarray]:
        nomes, x = features_grafo.montar(self.malha, self.linhas[parte], self.h, rotacao)
        self.malha.liberar_indices()
        return nomes, x

    def liberar_entradas(self) -> None:
        """Solta as entradas das redes antes de treinar árvores, para os dois não disputarem a memória."""
        self._rede = None

    def simbolos(self, parte: str, rotacao: str) -> np.ndarray:
        from daedalus.machine_learning import redes

        caminho = self.rascunho / f"{self.h:03d}-{parte}-{rotacao}.npy"
        if not caminho.exists():
            linhas = self.linhas[parte]
            with escrita_atomica(caminho) as tmp:
                forma = (len(linhas), redes.N_DIRETOS + redes.N_INDIRETOS, len(redes.CAMPOS))
                saida = np.lib.format.open_memmap(tmp, mode="w+", dtype=np.int16, shape=forma)
                for i in range(0, len(linhas), 500_000):
                    saida[i : i + 500_000] = redes.simbolos(self.malha, linhas[i : i + 500_000], self.h, rotacao)
                saida.flush()
                del saida
            self.malha.liberar_indices()
        return np.load(caminho, mmap_mode="r")

    def entradas(self, parte: str) -> tuple[np.ndarray, np.ndarray]:
        """Números e categorias das redes. A padronização vem do treino."""
        from daedalus.machine_learning import redes

        if self._rede is None:
            entrada = redes.Entrada(self.tabela["treino"])
            self._rede = (
                entrada,
                {
                    p: (entrada.numeros(t, self.malha.fonte[self.linhas[p]]), entrada.categorias(t))
                    for p, t in self.tabela.items()
                },
            )
        return self._rede[1][parte]

    def companhias(self) -> int:
        self.entradas("treino")
        return len(self._rede[0].companhias)


def _arvore(modelo: str, d: Dados, config: dict, quantis: bool) -> tuple[np.ndarray, dict]:
    from daedalus.machine_learning.gnn import QUANTIS

    d.liberar_entradas()
    com_grafo, rotacao = ARVORES[modelo]
    nomes, extra = d.grafo("treino", rotacao) if com_grafo else ((), None)
    x = XGBoost(semente=config["sementes"][0], nomes_extra=nomes, quantis=QUANTIS if quantis else (), **config["xgboost"])
    x.treinar(d.tabela["treino"], d.parada, extra)
    del extra
    p = x.prever(d.tabela["valida"], d.grafo("valida", rotacao)[1] if com_grafo else None)
    info = {"rodadas": x.rodadas, "importancia": x.importancia()}
    return np.column_stack(p).astype(np.float32), info


def _numeros_sem_fonte(numeros: np.ndarray, rotacao: str) -> np.ndarray:
    """A fonte da rotação inferida só vale para quem usa a rotação inferida."""
    if rotacao == "inferida":
        return numeros
    numeros = numeros.copy()
    numeros[:, -2:] = 0
    return numeros


def _rede(modelo: str, semente: int, d: Dados, config: dict, selecao: bool = False) -> tuple[np.ndarray, dict]:
    from daedalus.machine_learning import redes

    tipo, _, rotacao = modelo.partition(":")
    # MLP e LSTM não recebem nada da rotação.
    rotacao = rotacao or ("inferida" if tipo in redes.CAMADAS else "sem")
    numeros, categorias = d.entradas("treino")
    numeros = _numeros_sem_fonte(numeros, rotacao)
    simbolos = None if tipo == "mlp" else d.simbolos("treino", "inferida" if tipo == "lstm" else rotacao)
    linhas = np.flatnonzero(~d.parada) if selecao else None
    rede, info = redes.treinar(
        tipo, numeros, categorias, simbolos, d.y["treino"], d.companhias(), semente, linhas=linhas, **config["rede"]
    )
    amostra = slice(0, 256)
    info["memoria_bytes_por_voo"] = redes.memoria_do_passo(
        rede, numeros[amostra], categorias[amostra], None if simbolos is None else simbolos[amostra]
    )
    if selecao:
        onde = np.flatnonzero(d.parada)
        inicio = onde[0]  # os meses estão em ordem: a seleção é o fim do treino
        s = None if simbolos is None else simbolos[inicio:]
        return redes.prever(rede, numeros[inicio:], categorias[inicio:], s), info
    del numeros
    numeros, categorias = d.entradas("valida")
    numeros = _numeros_sem_fonte(numeros, rotacao)
    simbolos = None if tipo == "mlp" else d.simbolos("valida", "inferida" if tipo == "lstm" else rotacao)
    p = redes.prever(rede, numeros, categorias, simbolos)
    return np.column_stack([p[:, 1], p[:, 3], p[:, :3]]), info


class Previsoes:
    """Previsões de 2024 por (horizonte, modelo, semente): atraso, probabilidade e, se houver, P10, P50 e P90."""

    def __init__(self, pasta: Path):
        self.pasta = pasta

    def _base(self, h: int, modelo: str, semente: int) -> Path:
        return self.pasta / f"{h:03d}-{modelo.replace(':', '_')}-{semente}"

    def obter(self, h: int, modelo: str, semente: int, treinar, avisar) -> tuple[np.ndarray, dict]:
        base = self._base(h, modelo, semente)
        dados, info = base.with_suffix(".npy"), base.with_suffix(".json")
        if not info.exists():
            p, i = treinar()
            with escrita_atomica(dados) as tmp, open(tmp, "wb") as f:
                np.save(f, p)
            gravar_json(info, i)
            avisar(f"{h} min, {modelo}, semente {semente}: treinado")
        return np.load(dados), ler_json(info)


def _escolher(d: Dados, config: dict, pasta: Path, avisar) -> dict:
    """Rede representante: menor MAE no fim do treino, com treino até antes dele. Não olha 2024."""
    caminho = pasta / "selecao.json"
    if (pronto := ler_json(caminho)) is not None:
        return pronto
    y, r = d.y["treino"][d.parada], {}
    for c in CANDIDATAS:
        p, info = _rede(c, config["sementes"][0], d, config, selecao=True)
        r[c] = {"mae_min": metricas.erros(y, p[:, 1])["mae_min"], "treino_s": info["treino_s"]}
        avisar(f"seleção em {config['selecao_inicio']} ou depois, {c}: MAE {r[c]['mae_min']:.3f}")
    escolha = {"representante": min(r, key=lambda c: r[c]["mae_min"]), "candidatas": r}
    gravar_json(caminho, escolha)
    return escolha


def _avaliar(p: np.ndarray, y: np.ndarray, atrasado: np.ndarray, bloco: np.ndarray, pesos: np.ndarray) -> tuple[dict, dict]:
    atraso, prob, quantis = p[:, 0].astype(np.float64), p[:, 1].astype(np.float64), p[:, 2:].astype(np.float64)
    r = metricas.erros(y, atraso) | {"pr_auc": metricas.pr_auc(atrasado, prob)}
    if quantis.shape[1]:
        r |= metricas.dos_quantis(y, quantis)
    amostras = {
        "mae": metricas.mae_reamostrado(y, atraso, bloco, pesos),
        "pr_auc": metricas.pr_auc_reamostrada(atrasado, prob, bloco, pesos),
    }
    return r, amostras


def _horizonte(h: int, principal: bool, representante: str, d: Dados, config: dict, previsoes: Previsoes, avisar) -> dict:
    y = d.y["valida"].astype(np.float64)
    atrasado, bloco = y >= ATRASO_LIMITE, _semanas(d.tabela["valida"]["data_local"])
    pesos = metricas.pesos_bootstrap(int(bloco.max()) + 1, config["bootstrap"]["reamostras"], config["sementes"][0])
    pares = comparacoes(principal, representante)
    linhas, amostras, grupos = {}, {}, []
    for modelo in dict.fromkeys(m for _, *par in pares for m in par):
        arvore = modelo in ARVORES
        sementes = config["sementes"][:1] if arvore or not principal else config["sementes"]
        por_semente, reamostras, infos = [], [], []
        for s in sementes:
            treinar = (
                (lambda m=modelo: _arvore(m, d, config, principal and m in COM_QUANTIS))
                if arvore
                else (lambda m=modelo, s=s: _rede(m, s, d, config))
            )
            p, info = previsoes.obter(h, modelo, s, treinar, avisar)
            r, a = _avaliar(p, y, atrasado, bloco, pesos)
            por_semente.append(r)
            reamostras.append(a)
            infos.append(info)
            if s == sementes[0] and modelo in ("xgboost", "xgboost_grafo", representante):
                base = {"horizonte_min": h, "semente": s}
                grupos += _subgrupos(d.tabela["valida"], y, {modelo: (p[:, 0].astype(np.float64), None)}, base)
        # A média das sementes, em cada métrica e em cada reamostra: o que se espera de um treino.
        amostras[modelo] = {k: np.mean([a[k] for a in reamostras], axis=0) for k in ("mae", "pr_auc")}
        media = {k: float(np.mean([r[k] for r in por_semente])) for k in por_semente[0]}
        linhas[modelo] = {
            "horizonte_min": h, "modelo": modelo, "voos_treino": len(d.y["treino"]), "voos_validacao": len(y), **media,
            "mae_ic95": metricas.intervalo(amostras[modelo]["mae"]),
            "pr_auc_ic95": metricas.intervalo(amostras[modelo]["pr_auc"]),
            "sementes": list(sementes), "mae_por_semente": [r["mae_min"] for r in por_semente], "treino": infos,
        }  # fmt: skip
        avisar(f"{h} min, {modelo}: MAE {media['mae_min']:.2f}, PR-AUC {media['pr_auc']:.3f}")
    diferencas = [
        {
            "benchmark": b, "de": de, "para": para,
            "mae_diferenca": linhas[para]["mae_min"] - linhas[de]["mae_min"],
            "mae_ic95": metricas.intervalo(amostras[para]["mae"] - amostras[de]["mae"]),
            "pr_auc_diferenca": linhas[para]["pr_auc"] - linhas[de]["pr_auc"],
            "pr_auc_ic95": metricas.intervalo(amostras[para]["pr_auc"] - amostras[de]["pr_auc"]),
        }
        for b, de, para in pares
    ]  # fmt: skip
    return {
        "resultados": list(linhas.values()),
        "comparacoes": diferencas,
        "subgrupos": grupos,
        "taxa_atrasados": float(atrasado.mean()),
        "rotacao_inferida": d.malha.acerto_da_inferencia(d.linhas["valida"]),
    }


def _milhar(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def relatorio(r: dict, execucao: dict) -> str:
    md = [
        "# E03, E04, E05 e E08: redes em grafo e XGBoost",
        "",
        "Resultado observado na validação (2024). Protocolo nos ADR 0010 e 0011; o teste final (2025) não foi lido.",
        f"Execução `{execucao['run_id']}` · código `{execucao['code_commit'][:12]}` · dados `{execucao['data_version'][:12]}`.",
        "",
        f"Rede representante, escolhida no fim do treino: **{nome_legivel(r['selecao']['representante'])}** ("
        + ", ".join(f"{nome_legivel(c)} {_n(v['mae_min'], 3)}" for c, v in r["selecao"]["candidatas"].items())
        + " min de MAE).",
        "",
    ]
    for h, bloco in r["por_horizonte"].items():
        md += [
            f"## {h} minutos antes da partida", "",
            "| Modelo | MAE (min) | IC 95% | Entre sementes | PR-AUC ≥ 15 min | IC 95% | Pinball | Cobertura P10–P90 | Largura |",
            "|---|---:|---|---|---:|---|---:|---:|---:|",
        ]  # fmt: skip
        for x in bloco["resultados"]:
            s = x["mae_por_semente"]
            intervalo = "— | — | —"
            if "pinball_min" in x:
                intervalo = f"{_n(x['pinball_min'])} | {_n(100 * x['cobertura'], 1)}% | {_n(x['largura_min'], 1)}"
            faixa = f"{_n(min(s), 3)} a {_n(max(s), 3)}" if len(s) > 1 else "uma só"
            md.append(
                f"| {nome_legivel(x['modelo'])} | {_n(x['mae_min'])} | {_ic(x['mae_ic95'])} | {faixa} | {_n(x['pr_auc'], 3)} | "
                f"{_ic(x['pr_auc_ic95'], 3)} | {intervalo} |"
            )
        md += [
            "", "Diferença pareada nas mesmas semanas (MAE negativo e PR-AUC positiva favorecem o segundo modelo):", "",
            "| Benchmark | Diferença de MAE | IC 95% | Diferença de PR-AUC | IC 95% |", "|---|---:|---|---:|---|",
        ]  # fmt: skip
        for c in bloco["comparacoes"]:
            md.append(
                f"| {c['benchmark']}: {nome_legivel(c['de'])} → {nome_legivel(c['para'])} | {_n(c['mae_diferenca'])} | "
                f"{_ic(c['mae_ic95'])} | {_n(c['pr_auc_diferenca'], 3)} | {_ic(c['pr_auc_ic95'], 3)} |"
            )
        redes = [x for x in bloco["resultados"] if "parametros" in x["treino"][0]]
        md += ["", "| Rede | Parâmetros | Memória por voo no treino | Tempo de treino |", "|---|---:|---:|---:|"]
        for x in redes:
            i, t = x["treino"][0], np.mean([i["treino_s"] for i in x["treino"]]) / 60
            memoria = _n(i["memoria_bytes_por_voo"] / 1024, 1)
            md.append(f"| {nome_legivel(x['modelo'])} | {_milhar(i['parametros'])} | {memoria} KiB | {_n(t, 1)} min |")
        a = bloco["rotacao_inferida"]
        certo, repetida, parcela = (_n(100 * a[k], 1) for k in ("acerto", "acerto_repetida", "parcela_repetida"))
        md += [
            "",
            f"Rotação inferida: acerta {certo}% dos {_milhar(a['voos_com_rotacao'])} voos com rotação observada "
            f"({repetida}% quando há ligação repetida, que cobre {parcela}% deles).",
            "",
        ]
    return "\n".join(md) + "\n"


def _identidade(config_caminho: Path, resumo: dict, config: dict, pastas: Pastas) -> dict:
    horizontes = [config["horizonte_principal"], *config["outros_horizontes"]]
    dados = hashlib.sha256(f"{_versao_dos_dados(horizontes, pastas)} {resumo['origem']}".encode()).hexdigest()
    return {"data_version": dados, "config_hash": sha256_arquivo(config_caminho), "code_commit": _commit()}


def executar(config_caminho: Path, pastas: Pastas, avisar=print) -> Path:
    config = carregar_config(config_caminho)
    malha, resumo = mg.carregar(pastas)
    identidade = _identidade(config_caminho, resumo, config, pastas)
    raiz = pastas.raiz / "reports" / "experimentos"
    for pasta in sorted(raiz.glob("e03-e08-*")):
        execucao = ler_json(pasta / "execucao.json")
        if execucao and execucao["status"] == "running" and all(execucao[k] == v for k, v in identidade.items()):
            avisar(f"continuando {pasta.name}")
            break
    else:
        inicio = _agora()
        run_id = f"e03-e08-{inicio.replace(':', '').replace('-', '')}"
        pasta = raiz / run_id
        execucao = {"run_id": run_id, **identidade, "seed": config["sementes"][0], "status": "running", "started_at": inicio}
        gravar_json(pasta / "execucao.json", execucao)
    previsoes, rascunho = Previsoes(pasta / "previsoes"), pastas.raiz / "tmp" / pasta.name
    r, selecao = {"config": config, "por_horizonte": {}}, None
    for h in (config["horizonte_principal"], *config["outros_horizontes"]):
        d = Dados(h, malha, resumo, pastas, rascunho, config["selecao_inicio"])
        if selecao is None:
            selecao = r["selecao"] = _escolher(d, config, pasta, avisar)
        principal = h == config["horizonte_principal"]
        r["por_horizonte"][str(h)] = _horizonte(h, principal, selecao["representante"], d, config, previsoes, avisar)
        del d
        shutil.rmtree(rascunho, ignore_errors=True)
    grupos = [g for b in r["por_horizonte"].values() for g in b.pop("subgrupos")]
    gravar_json(pasta / "metricas.json", r)
    with escrita_atomica(pasta / "subgrupos.csv") as tmp:
        pacsv.write_csv(pa.Table.from_pylist(grupos), tmp)
    with escrita_atomica(pasta / "relatorio.md") as tmp:
        tmp.write_text(relatorio(r, execucao), encoding="utf-8")
    artefatos = [{"path": n, "sha256": sha256_arquivo(pasta / n)} for n in ("metricas.json", "relatorio.md", "subgrupos.csv")]
    execucao |= {"status": "finished", "finished_at": _agora(), "artifacts": artefatos}
    if erros := validar("experiment_run", execucao):
        raise ValueError(f"experiment_run inválido: {erros}")
    gravar_json(pasta / "execucao.json", execucao)
    return pasta / "relatorio.md"
