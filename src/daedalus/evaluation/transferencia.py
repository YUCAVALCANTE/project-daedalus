"""Benchmark E11: os modelos treinados nos EUA funcionam no Brasil? (RQ08, ADR 0012)

Compara, nos voos domésticos brasileiros de 2024, o modelo americano sem mudança, o americano ajustado com voos brasileiros e o
treinado só no Brasil. As previsões e os modelos ficam em disco e uma execução interrompida continua de onde parou.
"""

from __future__ import annotations

import hashlib
import pickle
import shutil
import tomllib
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv

from daedalus.domain.contratos import validar
from daedalus.evaluation import metricas, particoes
from daedalus.evaluation.baselines_partida import _agora, _commit, _ic, _n, _semanas, _subgrupos, _versao_dos_dados
from daedalus.evaluation.comparacao_grafo import NOMES as NOMES_V05
from daedalus.evaluation.comparacao_grafo import Dados, Previsoes, _milhar
from daedalus.ingestion.bts import Mes, Pastas
from daedalus.machine_learning.baselines import MedianaHistorica, Regressao, XGBoost
from daedalus.machine_learning.features import ATRASO_LIMITE, HORIZONTES
from daedalus.propagation import dpe_observado
from daedalus.storage.arquivos import escrita_atomica, gravar_json, ler_json, sha256_arquivo
from daedalus.temporal_graph import malha as mg

CONFIG_PADRAO = Path("configs/experiments/e11.toml")
CHAVES = {
    "": {
        "horizonte_principal", "outros_horizontes", "sementes", "selecao_inicio", "janelas_meses", "mediana", "regressao",
        "xgboost", "rede", "selecao", "bootstrap",
    },
    "mediana": {"minimo_observacoes"},
    "regressao": {"iteracoes", "penalidade"},
    "xgboost": {"max_depth", "eta", "min_child_weight", "subsample", "colsample_bytree", "rodadas_maximas", "paciencia"},
    "rede": {"oculta", "dropout", "epocas", "lote", "taxa", "decaimento"},
    "selecao": {"epocas_brasil", "taxas_ajuste"},
    "bootstrap": {"reamostras"},
}  # fmt: skip
# Cobertura de matrícula abaixo de 90% em 2024 (ADR 0009, docs/data_dictionary/viabilidade-anac.md).
COMPANHIAS_FORA = ("PAM", "TPA", "LAE", "LCO", "CQB", "GEC", "CLX")
ORIGENS_FORA = (
    "SBJE", "SBJD", "SBUY", "SBAX", "SBPB", "SWKO", "SBSJ", "SNPD", "SBIH", "SBMY", "SSOU", "SSRS", "SBMD", "SWCA", "SBTB",
    "SDSC", "SWLB",
)  # fmt: skip
NOMES = {**NOMES_V05, "mediana": "Mediana histórica", "regressao": "Regressão linear", "xgboost_grafo": "XGBoost com grafo"}
VERSOES = {
    "eua": "treino nos EUA",
    "ajustada": "EUA + ajuste no Brasil",
    "brasil": "treino no Brasil",
    "brasil_cia": "treino no Brasil, com o código da companhia",
}
PISO = "mediana:brasil"
TRANSFERIVEIS = ("xgboost", "xgboost_grafo", "gat")


def nome_legivel(modelo: str) -> str:
    base, versao, *janela = modelo.split(":")
    ultimos = "" if not janela else ", só o último mês" if janela[0] == "1" else f", só os últimos {janela[0]} meses"
    return f"{NOMES[base]} · {VERSOES[versao]}{ultimos}"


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
    if not config["sementes"] or not all(config["selecao"].values()):
        raise ValueError("é preciso ao menos uma semente e um candidato em cada seleção")
    if Mes.de_texto(config["selecao_inicio"]) not in particoes.meses_treino_comum()[1:]:
        raise ValueError("a seleção precisa usar meses da janela comum de treino")
    if any(not 1 <= k < len(particoes.meses_treino_comum()) for k in config["janelas_meses"]):
        raise ValueError(f"janelas fora do treino: {config['janelas_meses']}")
    return config


def modelos_do_horizonte(principal: bool, janelas: list[int]) -> list[str]:
    if not principal:
        return [f"{m}:{v}" for m in TRANSFERIVEIS for v in ("eua", "ajustada", "brasil")]
    return [
        PISO, "regressao:eua", "regressao:brasil",
        *(f"{m}:{v}" for m in TRANSFERIVEIS for v in VERSOES),
        *(f"xgboost_grafo:{v}:{k}" for k in janelas for v in ("ajustada", "brasil")),
    ]  # fmt: skip


def comparacoes(modelos: list[str]) -> list[tuple[str, str, str]]:
    """(pergunta, de, para) entre os modelos presentes."""
    pares = [("Transfere direto?", PISO, m) for m in modelos if m.endswith(":eua")]
    pares += [("Distância até treinar aqui", m.replace(":eua", ":brasil"), m) for m in modelos if m.endswith(":eua")]
    pares += [("O treino americano ajuda?", m.replace(":ajustada", ":brasil"), m) for m in modelos if ":ajustada" in m]
    pares += [
        ("A arquitetura transfere? Grafo", "xgboost:brasil", "xgboost_grafo:brasil"),
        ("A arquitetura transfere? Rede", "xgboost_grafo:brasil", "gat:brasil"),
    ]
    pares += [("Código da companhia", m.replace("_cia", ""), m) for m in modelos if m.endswith(":brasil_cia")]
    pares += [("Quantos meses superam o modelo americano?", "xgboost_grafo:eua", m) for m in modelos if ":brasil:" in m]
    return [p for p in pares if p[1] in modelos and p[2] in modelos]


def _alvos_do_brasil(t: pa.Table) -> pa.Table:
    companhia = pc.is_in(t["operator_code"], value_set=pa.array(COMPANHIAS_FORA))
    origem = pc.is_in(t["origin_iata"], value_set=pa.array(ORIGENS_FORA))
    return t.filter(pc.invert(pc.or_(companhia, origem)))


def sem_companhia(t: pa.Table) -> pa.Table:
    """Todas as companhias viram a mesma: o modelo não aprende nada com o código."""
    iguais = pa.array(["*"]).take(pa.array(np.zeros(t.num_rows, np.int8)))
    return t.set_column(t.schema.get_field_index("operator_code"), "operator_code", iguais)


class Treinador:
    """Treina e guarda os modelos de um horizonte. `prever` devolve [voos, atraso, prob, (P10, P50, P90)] e informações."""

    def __init__(self, h: int, dados: dict[str, Dados], config: dict, pasta: Path):
        self.h, self.dados, self.config, self.pasta = h, dados, config, pasta
        self.escolha: dict | None = None

    # modelos americanos, usados em três papéis: no Brasil, nos EUA e como ponto de partida do ajuste
    def _americano(self, nome: str, semente: int):
        caminho = self.pasta / f"{self.h:03d}-{nome}-{semente}.pkl"
        if not caminho.exists():
            modelo = self._treinar(nome, "eua", semente)
            with escrita_atomica(caminho) as tmp, open(tmp, "wb") as f:
                pickle.dump(modelo, f)
        with open(caminho, "rb") as f:  # gravado por esta mesma execução
            return pickle.load(f)

    def _tabela(self, pais: str, parte: str, versao: str) -> pa.Table:
        t = self.dados[pais].tabela[parte]
        return t if versao == "brasil_cia" else sem_companhia(t)

    def _grafo(self, nome: str, pais: str, parte: str) -> tuple[list[str], np.ndarray | None]:
        return self.dados[pais].grafo(parte, "inferida") if nome == "xgboost_grafo" else ([], None)

    def _treinar(self, nome: str, versao: str, semente: int, meses: int | None = None):
        pais = "eua" if versao == "eua" else "brasil"
        if nome == "gat":
            return self._treinar_rede(pais, versao, semente)
        t, parada = self._tabela(pais, "treino", versao), self.dados[pais].parada
        if nome in ("mediana", "regressao"):
            # A mediana olha a companhia: é o piso de quem só tem o histórico brasileiro.
            t = self.dados[pais].tabela["treino"] if nome == "mediana" else t
            return {"mediana": MedianaHistorica, "regressao": Regressao}[nome](**self.config[nome]).treinar(t)
        base = self._americano(nome, semente) if versao == "ajustada" else None
        nomes, extra = self._grafo(nome, pais, "treino")
        if meses is not None:
            t, parada, extra = _ultimos_meses(t, extra, meses)
        x = XGBoost(semente=semente, nomes_extra=nomes, **self.config["xgboost"])
        return x.treinar(t, parada, extra, base)

    def _treinar_rede(self, pais: str, versao: str, semente: int, epocas=None, taxa=None, selecao: bool = False):
        from daedalus.machine_learning import redes

        d, opcoes = self.dados[pais], dict(self.config["rede"])
        t = self._tabela(pais, "treino", versao)
        inicial = None
        if versao == "ajustada":
            pronta = self._americano("gat", semente)
            entrada, inicial = pronta["entrada"], pronta["pesos"]  # a escala das entradas continua a americana
            opcoes["taxa"] = taxa or self.escolha["taxa_ajuste"]
        else:
            entrada = redes.Entrada(t)
            if pais == "brasil":
                opcoes["epocas"] = epocas or self.escolha["epocas_brasil"]
        rede, info = redes.treinar(
            "gat", entrada.numeros(t, d.malha.fonte[d.linhas["treino"]]), entrada.categorias(t), d.simbolos("treino", "inferida"),
            d.y["treino"], len(entrada.companhias), semente, linhas=np.flatnonzero(~d.parada) if selecao else None,
            inicial=inicial, **opcoes,
        )  # fmt: skip
        pesos = {k: v.cpu() for k, v in rede.state_dict().items()}
        return {"entrada": entrada, "pesos": pesos, "info": {**info, "epocas": opcoes["epocas"], "taxa": opcoes["taxa"]}}

    def _prever_rede(self, m: dict, pais: str, parte: str, versao: str, linhas: np.ndarray | None = None) -> np.ndarray:
        from daedalus.machine_learning import redes

        d, entrada = self.dados[pais], m["entrada"]
        s = slice(None) if linhas is None else slice(linhas[0], None)
        t = self._tabela(pais, parte, versao)[s]
        numeros = entrada.numeros(t, d.malha.fonte[d.linhas[parte][s]])
        rede = redes.Rede("gat", numeros.shape[1], len(entrada.companhias), self.config["rede"]["oculta"], 0.0)
        rede.load_state_dict(m["pesos"])
        p = redes.prever(rede.to(redes._dispositivo()), numeros, entrada.categorias(t), d.simbolos(parte, "inferida")[s])
        return np.column_stack([p[:, 1], p[:, 3], p[:, :3]])

    def escolher(self, avisar) -> dict:
        """Épocas da GAT brasileira e taxa do ajuste, pelo MAE no fim do treino. Não olha 2024."""
        caminho = self.pasta / "selecao.json"
        self.escolha = ler_json(caminho)
        if self.escolha is None:
            d, semente = self.dados["brasil"], self.config["sementes"][0]
            onde = np.flatnonzero(d.parada)  # os meses estão em ordem: a seleção é o fim do treino
            r = {"epocas_brasil": {}, "taxa_ajuste": {}}
            for chave, versao, opcao, valores in (
                ("epocas_brasil", "brasil", "epocas", self.config["selecao"]["epocas_brasil"]),
                ("taxa_ajuste", "ajustada", "taxa", self.config["selecao"]["taxas_ajuste"]),
            ):
                for v in valores:
                    m = self._treinar_rede("brasil", versao, semente, selecao=True, **{opcao: v})
                    p = self._prever_rede(m, "brasil", "treino", versao, onde)
                    r[chave][str(v)] = metricas.erros(d.y["treino"][onde], p[:, 0])["mae_min"]
                    avisar(f"seleção, GAT {versao}, {opcao} {v}: MAE {r[chave][str(v)]:.3f}")
            melhor = {k: min(v, key=v.get) for k, v in r.items()}
            self.escolha = {
                "epocas_brasil": int(melhor["epocas_brasil"]), "taxa_ajuste": float(melhor["taxa_ajuste"]), "mae_min": r,
            }  # fmt: skip
            gravar_json(caminho, self.escolha)
        return self.escolha

    def prever(self, modelo: str, semente: int, onde: str) -> tuple[np.ndarray, dict]:
        nome, versao, *janela = modelo.split(":")
        guardar = versao == "eua" and nome in TRANSFERIVEIS
        m = self._americano(nome, semente) if guardar else self._treinar(nome, versao, semente, *map(int, janela))
        if nome == "gat":
            return self._prever_rede(m, onde, "valida", versao), m["info"]
        if nome == "mediana":
            t, extra = self.dados[onde].tabela["valida"], ()
        else:
            t, extra = self._tabela(onde, "valida", versao), ()
            if nome in ("xgboost", "xgboost_grafo"):
                extra = (self._grafo(nome, onde, "valida")[1],)
        p = m.prever(t, *extra)
        info = {"rodadas": m.rodadas, "importancia": m.importancia()} if isinstance(m, XGBoost) else {}
        return np.column_stack(p).astype(np.float32), info


def _ultimos_meses(t: pa.Table, extra: np.ndarray | None, meses: int) -> tuple[pa.Table, np.ndarray, np.ndarray | None]:
    """Só os últimos `meses` do treino; o último quarto dos dias decide as rodadas."""
    dias = pc.cast(t["data_local"], pa.int32()).to_numpy()
    validos = particoes.meses_treino_comum()[-meses:]
    numero = pc.add(pc.multiply(pc.year(t["data_local"]), 100), pc.month(t["data_local"])).to_numpy()
    fica = np.flatnonzero(numero >= validos[0].ano * 100 + validos[0].mes)
    dias = dias[fica]
    parada = dias > dias.max() - (dias.max() - dias.min() + 1) // 4
    return t.take(pa.array(fica)), parada, None if extra is None else extra[fica]


def _medir(p: np.ndarray, y: np.ndarray, bloco: np.ndarray, pesos: np.ndarray) -> tuple[dict, dict]:
    atraso, prob, quantis = p[:, 0].astype(np.float64), p[:, 1].astype(np.float64), p[:, 2:].astype(np.float64)
    atrasado = y >= ATRASO_LIMITE
    r = metricas.erros(y, atraso) | {"pr_auc": metricas.pr_auc(atrasado, prob), "roc_auc": metricas.roc_auc(atrasado, prob)}
    r["prob_media"] = float(prob.mean())
    if quantis.shape[1]:
        r |= metricas.dos_quantis(y, quantis)
    amostras = {
        "mae": metricas.mae_reamostrado(y, atraso, bloco, pesos),
        "pr_auc": metricas.pr_auc_reamostrada(atrasado, prob, bloco, pesos),
    }
    return r, amostras


def _pais(d: Dados) -> dict:
    """Retrato dos voos avaliados: o que muda de um país para o outro antes de qualquer modelo."""
    y = d.y["valida"].astype(np.float64)
    return {
        "voos_treino": len(d.y["treino"]),
        "voos_validacao": len(y),
        "taxa_atrasados": float((y >= ATRASO_LIMITE).mean()),
        "adiantado": float((y < 0).mean()),
        "exatamente_no_horario": float((y == 0).mean()),
        "media_min": float(y.mean()),
        "quantis_min": dict(zip(("p10", "p50", "p90", "p99"), np.quantile(y, [0.1, 0.5, 0.9, 0.99]).tolist(), strict=True)),
        "rotacao_inferida": d.malha.acerto_da_inferencia(d.linhas["valida"]),
        "com_rotacao_observada": float((d.malha.observado[d.linhas["valida"]] >= 0).mean()),
    }


def _horizonte(h: int, principal: bool, treinador: Treinador, previsoes: Previsoes, avisar) -> dict:
    config, dados = treinador.config, treinador.dados
    modelos = modelos_do_horizonte(principal, config["janelas_meses"])
    medidos = [(m, "brasil") for m in modelos] + [(m, "eua") for m in ("mediana:eua", *modelos) if m.endswith(":eua")]
    base = {}
    for pais, d in dados.items():
        bloco = _semanas(d.tabela["valida"]["data_local"])
        pesos = metricas.pesos_bootstrap(int(bloco.max()) + 1, config["bootstrap"]["reamostras"], config["sementes"][0])
        base[pais] = d.y["valida"].astype(np.float64), bloco, pesos
    linhas, amostras, grupos = {p: {} for p in dados}, {p: {} for p in dados}, []
    for modelo, onde in medidos:
        y, bloco, pesos = base[onde]
        sementes = config["sementes"] if principal and modelo.startswith("gat:") else config["sementes"][:1]
        por_semente, reamostras, infos = [], [], []
        for s in sementes:
            chave = modelo if onde == "brasil" else f"{modelo}:nos_eua"
            p, info = previsoes.obter(h, chave, s, lambda m=modelo, s=s, o=onde: treinador.prever(m, s, o), avisar)
            r, a = _medir(p, y, bloco, pesos)
            por_semente.append(r)
            reamostras.append(a)
            infos.append(info)
            if s == sementes[0] and onde == "brasil" and modelo.count(":") == 1 and not modelo.endswith("_cia"):
                b = {"horizonte_min": h, "semente": s}
                grupos += _subgrupos(dados[onde].tabela["valida"], y, {modelo: (p[:, 0].astype(np.float64), None)}, b)
        amostras[onde][modelo] = {k: np.mean([a[k] for a in reamostras], axis=0) for k in ("mae", "pr_auc")}
        media = {k: float(np.mean([r[k] for r in por_semente])) for k in por_semente[0]}
        linhas[onde][modelo] = {
            "horizonte_min": h, "modelo": modelo, "avaliado_em": onde, **media,
            "mae_ic95": metricas.intervalo(amostras[onde][modelo]["mae"]),
            "pr_auc_ic95": metricas.intervalo(amostras[onde][modelo]["pr_auc"]),
            "sementes": list(sementes), "mae_por_semente": [r["mae_min"] for r in por_semente], "treino": infos,
        }  # fmt: skip
        avisar(f"{h} min, {modelo} em voos {onde}: MAE {media['mae_min']:.2f}, PR-AUC {media['pr_auc']:.3f}")
    a, x = amostras["brasil"], linhas["brasil"]
    diferencas = [
        {
            "pergunta": pergunta, "de": de, "para": para,
            **{f"{k}_diferenca": x[para][c] - x[de][c] for k, c in (("mae", "mae_min"), ("pr_auc", "pr_auc"))},
            **{f"{k}_ic95": metricas.intervalo(a[para][k] - a[de][k]) for k in ("mae", "pr_auc")},
        }
        for pergunta, de, para in comparacoes(modelos)
    ]  # fmt: skip
    return {
        "resultados": [r for por_modelo in linhas.values() for r in por_modelo.values()],
        "comparacoes": diferencas,
        "paises": {p: _pais(d) for p, d in dados.items()},
        "subgrupos": grupos,
    }


def _pct(v: float) -> str:
    return f"{_n(100 * v, 1)}%"


def _tabela_resultados(resultados: list[dict]) -> list[str]:
    md = [
        "| Modelo | MAE (min) | IC 95% | Viés | PR-AUC ≥ 15 min | IC 95% | ROC-AUC | Cobertura P10–P90 |",
        "|---|---:|---|---:|---:|---|---:|---:|",
    ]
    for x in resultados:
        cobertura = _pct(x["cobertura"]) if "cobertura" in x else "—"
        md.append(
            f"| {nome_legivel(x['modelo'])} | {_n(x['mae_min'])} | {_ic(x['mae_ic95'])} | {_n(x['vies_min'])} | "
            f"{_n(x['pr_auc'], 3)} | {_ic(x['pr_auc_ic95'], 3)} | {_n(x['roc_auc'], 3)} | {cobertura} |"
        )
    return md


def _tabela_dpe(r: dict) -> list[str]:
    casos = [r[k] for k in ("eua", "brasil", "brasil_tmin_eua")]
    linhas = [
        ("Arestas avaliadas", lambda x: _milhar(x["arestas"])),
        ("Solo previsto, mediana", lambda x: f"{_n(x['solo_previsto_mediano_min'], 0)} min"),
        ("T_min aplicado, mediana", lambda x: f"{_n(x['tmin_mediano_min'], 0)} min"),
        ("MAE do DPE", lambda x: f"{_n(x['mae_min']['dpe'])} {_ic(x['mae_ic95']['dpe'])}"),
        ("MAE se nada passasse adiante", lambda x: _n(x["mae_min"]["nada_passa"])),
        ("MAE se tudo passasse adiante", lambda x: _n(x["mae_min"]["tudo_passa"])),
        ("Correlação com o atraso observado", lambda x: _n(x["correlacao"])),
        ("Etapas com residual acima de zero", lambda x: _pct(x["parcela_com_residual"])),
        ("Atrasaram ≥ 15 min, com residual", lambda x: _pct(x["atrasou_quando_passou"])),
        ("Atrasaram ≥ 15 min, sem residual", lambda x: _pct(x["atrasou_quando_nao_passou"])),
        ("Atrasos ≥ 15 min com residual da etapa anterior", lambda x: _pct(x["atrasos_com_residual"])),
        ("Minutos de atraso que cabem no residual", lambda x: _pct(x["minutos_explicados"])),
        ("Com residual, saiu antes do que o DPE previa", lambda x: _pct(x["saiu_antes_do_previsto_pelo_dpe"])),
    ]
    return [
        "| | EUA | Brasil | Brasil com T_min dos EUA |", "|---|---:|---:|---:|",
        *(f"| {nome} | " + " | ".join(f(x) for x in casos) + " |" for nome, f in linhas),
    ]  # fmt: skip


def relatorio(r: dict, execucao: dict) -> str:
    s = r["selecao"]
    md = [
        "# E11: transferência EUA–Brasil",
        "",
        "Resultado observado na validação (2024), em voos domésticos. Protocolo no ADR 0012; o teste final (2025) não foi lido.",
        f"Execução `{execucao['run_id']}` · código `{execucao['code_commit'][:12]}` · dados `{execucao['data_version'][:12]}`.",
        "",
        f"Escolhido no 2º semestre de 2023: {s['epocas_brasil']} épocas na GAT brasileira, taxa {s['taxa_ajuste']:g} no ajuste.",
        "",
    ]
    for k, (h, bloco) in enumerate(r["por_horizonte"].items()):
        eua, brasil = bloco["paises"]["eua"], bloco["paises"]["brasil"]
        if k == 0:
            itens = [
                ("Voos de treino (mai/2022 a dez/2023)", lambda x: _milhar(x["voos_treino"])),
                ("Voos avaliados (2024)", lambda x: _milhar(x["voos_validacao"])),
                ("Atraso de 15 min ou mais", lambda x: _pct(x["taxa_atrasados"])),
                ("Saíram antes do horário", lambda x: _pct(x["adiantado"])),
                ("Saíram no minuto exato", lambda x: _pct(x["exatamente_no_horario"])),
                ("Atraso médio", lambda x: f"{_n(x['media_min'], 1)} min"),
                ("P10 / P50 / P90 / P99", lambda x: " / ".join(_n(v, 0) for v in x["quantis_min"].values())),
                ("Com voo anterior da aeronave identificado", lambda x: _pct(x["com_rotacao_observada"])),
                ("Acerto da rotação inferida", lambda x: _pct(x["rotacao_inferida"]["acerto"])),
            ]
            md += ["## Os dois países", "", f"Voos previstos {h} minutos antes da partida.", "", "| | EUA | Brasil |"]
            md += ["|---|---:|---:|", *(f"| {n} | {f(eua)} | {f(brasil)} |" for n, f in itens), ""]
        md += [f"## {h} minutos antes da partida", "", "### No Brasil", ""]
        md += _tabela_resultados([x for x in bloco["resultados"] if x["avaliado_em"] == "brasil"])
        md += [
            "", "Diferença pareada nas mesmas semanas (MAE negativo e PR-AUC positiva favorecem o segundo modelo):", "",
            "| Pergunta | De → para | Diferença de MAE | IC 95% | Diferença de PR-AUC | IC 95% |", "|---|---|---:|---|---:|---|",
        ]  # fmt: skip
        for c in bloco["comparacoes"]:
            md.append(
                f"| {c['pergunta']} | {nome_legivel(c['de'])} → {nome_legivel(c['para'])} | {_n(c['mae_diferenca'])} | "
                f"{_ic(c['mae_ic95'])} | {_n(c['pr_auc_diferenca'], 3)} | {_ic(c['pr_auc_ic95'], 3)} |"
            )
        md += ["", "### Referência: os modelos americanos nos EUA", ""]
        md += [*_tabela_resultados([x for x in bloco["resultados"] if x["avaliado_em"] == "eua"]), ""]
    md += ["## DPE contra o atraso observado na etapa seguinte", "", *_tabela_dpe(r["dpe"])]
    return "\n".join(md) + "\n"


def _identidade(config_caminho: Path, config: dict, pastas: dict[str, Pastas], resumos: dict[str, dict]) -> dict:
    horizontes = [config["horizonte_principal"], *config["outros_horizontes"]]
    versoes = [f"{p} {_versao_dos_dados(horizontes, x)} {resumos[p]['origem']}" for p, x in pastas.items()]
    dados = hashlib.sha256("\n".join(versoes).encode()).hexdigest()
    return {"data_version": dados, "config_hash": sha256_arquivo(config_caminho), "code_commit": _commit()}


def _abrir(identidade: dict, raiz: Path, semente: int, avisar) -> tuple[Path, dict]:
    """Retoma uma execução interrompida com a mesma identidade ou começa outra."""
    for pasta in sorted(raiz.glob("e11-*")):
        execucao = ler_json(pasta / "execucao.json")
        if execucao and execucao["status"] == "running" and all(execucao[k] == v for k, v in identidade.items()):
            avisar(f"continuando {pasta.name}")
            return pasta, execucao
    inicio = _agora()
    run_id = f"e11-{inicio.replace(':', '').replace('-', '')}"
    execucao = {"run_id": run_id, **identidade, "seed": semente, "status": "running", "started_at": inicio}
    gravar_json(raiz / run_id / "execucao.json", execucao)
    return raiz / run_id, execucao


def executar(config_caminho: Path, pastas: Pastas, avisar=print) -> Path:
    config = carregar_config(config_caminho)
    por_pais = {"eua": Pastas(pastas.raiz, "bts"), "brasil": Pastas(pastas.raiz, "anac")}
    malhas = {p: mg.carregar(x) for p, x in por_pais.items()}
    identidade = _identidade(config_caminho, config, por_pais, {p: r for p, (_, r) in malhas.items()})
    pasta, execucao = _abrir(identidade, pastas.raiz / "reports" / "experimentos", config["sementes"][0], avisar)
    previsoes, rascunho = Previsoes(pasta / "previsoes"), pastas.raiz / "tmp" / pasta.name
    r, escolha = {"config": config, "por_horizonte": {}}, None
    if (dpe := ler_json(pasta / "dpe.json")) is None:
        dpe = dpe_observado.comparar(*por_pais.values(), config["bootstrap"]["reamostras"], config["sementes"][0])
        gravar_json(pasta / "dpe.json", dpe)
        avisar(f"DPE: {dpe}")
    filtros = {"eua": lambda t: t, "brasil": _alvos_do_brasil}
    for h in (config["horizonte_principal"], *config["outros_horizontes"]):
        dados = {
            p: Dados(
                h, *malhas[p], por_pais[p], rascunho / p, config["selecao_inicio"], particoes.meses_treino_comum(), filtros[p]
            )
            for p in por_pais
        }
        treinador = Treinador(h, dados, config, pasta / "modelos")
        treinador.escolha = escolha
        if escolha is None:
            escolha = r["selecao"] = treinador.escolher(avisar)
        r["por_horizonte"][str(h)] = _horizonte(h, h == config["horizonte_principal"], treinador, previsoes, avisar)
        del dados, treinador
        shutil.rmtree(rascunho, ignore_errors=True)
    r["dpe"] = dpe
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
