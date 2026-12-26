"""Baselines tabulares da v0.4: mediana histórica, regressão linear e XGBoost.

Cada modelo prevê duas coisas: o atraso de partida em minutos, minimizando o erro absoluto, e a probabilidade de atraso de
15 minutos ou mais. Todos recebem as mesmas colunas de `features.colunas_de_entrada`, menos a mediana, que só olha
companhia, aeroporto de origem e hora local.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from daedalus.machine_learning.features import ATRASO_LIMITE, CATEGORICAS, colunas_de_entrada

ALVO = "atraso_partida_min"
BLOCO = 50_000  # cabe no cache e mantém pequena a soma em precisão simples
TOLERANCIA = 1e-3  # variação típica da previsão entre duas voltas, em minutos ou em log-chances


def alvo(t: pa.Table) -> np.ndarray:
    return t[ALVO].to_numpy().astype(np.float32)


class MedianaHistorica:
    """Mediana do treino por (companhia, origem, hora), com recuo para (companhia, hora), (companhia) e global."""

    NIVEIS = (("operator_code", "origin_iata", "prog_hora_local"), ("operator_code", "prog_hora_local"), ("operator_code",))

    def __init__(self, minimo_observacoes: int = 100):
        self.minimo = minimo_observacoes

    def treinar(self, t: pa.Table) -> MedianaHistorica:
        y = alvo(t)
        t = t.select(["operator_code", "origin_iata", "prog_hora_local", ALVO])
        t = t.append_column("_atrasado", pa.array((y >= ATRASO_LIMITE).astype(np.float64)))
        self.global_ = (float(np.median(y)), float(np.mean(y >= ATRASO_LIMITE)))
        self.tabelas = []
        for chaves in self.NIVEIS:
            # Mediana exata por grupo: ordena por grupo e valor e pega o meio de cada trecho.
            ordenada = t.sort_by([*((c, "ascending") for c in chaves), (ALVO, "ascending")])
            g = ordenada.group_by(list(chaves), use_threads=False).aggregate([(ALVO, "count"), ("_atrasado", "mean")])
            n = g[f"{ALVO}_count"].to_numpy()
            inicio, valores = np.concatenate([[0], np.cumsum(n)[:-1]]), ordenada[ALVO].to_numpy()
            mediana = (valores[inicio + (n - 1) // 2].astype(np.float64) + valores[inicio + n // 2]) / 2
            g = g.append_column("_mediana", pa.array(mediana)).filter(pc.greater_equal(g[f"{ALVO}_count"], self.minimo))
            self.tabelas.append((chaves, g.select([*chaves, "_mediana", "_atrasado_mean"])))
        return self

    def prever(self, t: pa.Table) -> tuple[np.ndarray, np.ndarray]:
        atraso, prob = np.full(t.num_rows, np.nan), np.full(t.num_rows, np.nan)
        base = t.select(["operator_code", "origin_iata", "prog_hora_local"])
        base = base.append_column("_linha", pa.array(np.arange(t.num_rows)))
        for chaves, tabela in self.tabelas:
            j = base.join(tabela, list(chaves)).sort_by("_linha")
            falta = np.isnan(atraso)
            atraso[falta] = j["_mediana"].to_numpy()[falta]
            prob[falta] = j["_atrasado_mean"].to_numpy()[falta]
        return np.where(np.isnan(atraso), self.global_[0], atraso), np.where(np.isnan(prob), self.global_[1], prob)


class Desenho:
    """Matriz da regressão: numéricas padronizadas, indicador de ausência e uma coluna por categoria vista no treino."""

    def __init__(self, t: pa.Table):
        self.numericas = [c for c in colunas_de_entrada() if c not in CATEGORICAS]
        self.categorias = {c: sorted(pc.unique(t[c]).to_pylist()) for c in CATEGORICAS}
        self.estat = {}
        for c in self.numericas:
            v = t[c].to_numpy().astype(np.float64)
            self.estat[c] = (float(np.nanmean(v)), float(np.nanstd(v)) or 1.0, bool(np.isnan(v).any()))

    def matriz(self, t: pa.Table) -> np.ndarray:
        partes = [np.ones(t.num_rows, np.float32)]
        for c in self.numericas:
            media, desvio, tem_nulo = self.estat[c]
            v = t[c].to_numpy()
            nulo = np.isnan(v)
            partes.append(np.where(nulo, 0, (v - media) / desvio).astype(np.float32))
            if tem_nulo:
                partes.append(nulo.astype(np.float32))
        for c, valores in self.categorias.items():
            codigos = pc.fill_null(pc.index_in(t[c], value_set=pa.array(valores, t[c].type)), -1).to_numpy()
            partes.extend((codigos == k).astype(np.float32) for k in range(len(valores)))
        return np.column_stack(partes)


def _minimos_quadrados(x: np.ndarray, passo: Callable, iteracoes: int, penalidade: float) -> np.ndarray:
    """Mínimos quadrados reponderados: `passo(eta, bloco)` devolve pesos e resposta de trabalho. Soma por blocos."""
    beta, reg = np.zeros(x.shape[1]), np.eye(x.shape[1]) * penalidade
    reg[0, 0] = 0  # intercepto sem penalidade
    for k in range(iteracoes):
        a, b = reg.copy(), np.zeros(x.shape[1])
        for i in range(0, len(x), BLOCO):
            xb = x[i : i + BLOCO]
            w, z = passo(xb @ beta, slice(i, i + BLOCO), k)
            # Precisão simples dentro do bloco, dupla na soma entre blocos.
            raiz = np.sqrt(w)
            xw = xb * raiz.astype(np.float32)[:, None]
            a += xw.T @ xw
            b += (raiz * z).astype(np.float32) @ xw
        novo = np.linalg.solve(a + np.eye(len(b)) * 1e-6, b)
        mudanca = novo - beta
        beta = novo
        if np.sqrt(mudanca @ a @ mudanca / a[0, 0]) < TOLERANCIA:  # a[0, 0] é a soma dos pesos
            break
    return beta


class Regressao:
    """Regressão linear da mediana (erro absoluto) e regressão logística, as duas por mínimos quadrados reponderados."""

    def __init__(self, iteracoes: int = 25, penalidade: float = 1.0):
        self.iteracoes, self.penalidade = iteracoes, penalidade

    def treinar(self, t: pa.Table) -> Regressao:
        self.desenho = Desenho(t)
        x, y = self.desenho.matriz(t), alvo(t).astype(np.float64)
        atrasado = (y >= ATRASO_LIMITE).astype(np.float64)

        def absoluto(eta, s, k):
            # Na primeira volta não há resíduo ainda: mínimos quadrados comuns.
            return (np.ones(len(eta)) if k == 0 else 1 / np.maximum(np.abs(y[s] - eta), 0.5)), y[s]

        def logistico(eta, s, k):
            p = 1 / (1 + np.exp(-np.clip(eta, -30, 30)))
            w = np.maximum(p * (1 - p), 1e-6)
            return w, eta + (atrasado[s] - p) / w

        self.beta = _minimos_quadrados(x, absoluto, self.iteracoes, self.penalidade)
        self.beta_prob = _minimos_quadrados(x, logistico, self.iteracoes, self.penalidade)
        return self

    def prever(self, t: pa.Table) -> tuple[np.ndarray, np.ndarray]:
        atraso, eta = np.empty(t.num_rows), np.empty(t.num_rows)
        for i in range(0, t.num_rows, BLOCO):
            x = self.desenho.matriz(t.slice(i, BLOCO))
            atraso[i : i + BLOCO], eta[i : i + BLOCO] = x @ self.beta, x @ self.beta_prob
        return atraso, 1 / (1 + np.exp(-np.clip(eta, -30, 30)))


class XGBoost:
    """Árvores com boosting. A rodada de parada sai do fim do treino; o modelo final usa o treino inteiro.

    `extra` são colunas a mais, na ordem de `nomes_extra` (v0.5: features de grafo). Com `quantis`, um terceiro modelo prevê P10,
    P50 e P90.
    """

    def __init__(self, rodadas_maximas: int, paciencia: int, semente: int, nomes_extra=(), quantis=(), **parametros):
        self.rodadas_maximas, self.paciencia, self.quantis = rodadas_maximas, paciencia, tuple(quantis)
        self.colunas = [*colunas_de_entrada(), *nomes_extra]
        self.parametros = {**parametros, "tree_method": "hist", "seed": semente}

    def _matriz(self, t: pa.Table, extra: np.ndarray | None) -> np.ndarray:
        x = np.empty((t.num_rows, len(self.colunas)), np.float32)
        for k, c in enumerate(colunas_de_entrada()):
            if c == "operator_code":
                codigos = pc.index_in(t[c], value_set=pa.array(self.companhias, pa.string()))
                x[:, k] = pc.cast(codigos, pa.float32()).to_numpy()  # companhia nova → ausente
            else:
                x[:, k] = t[c].to_numpy()
        if len(self.colunas) > len(colunas_de_entrada()):
            x[:, len(colunas_de_entrada()) :] = extra
        return x

    def _dados(self, x: np.ndarray, y: np.ndarray | None = None, ref=None):
        import xgboost as xgb

        opcoes = {
            "label": y,
            "feature_names": self.colunas,
            "feature_types": ["c" if c == "operator_code" else "q" for c in self.colunas],
            "enable_categorical": True,
        }
        return xgb.QuantileDMatrix(x, ref=ref, **opcoes)

    def treinar(self, t: pa.Table, parada: np.ndarray, extra: np.ndarray | None = None, base: XGBoost | None = None) -> XGBoost:
        """`parada` marca as linhas do fim do treino que só decidem o número de rodadas.

        Com `base`, as árvores novas somam-se às de um modelo já treinado (ajuste), e `rodadas` conta só as novas.
        """
        import xgboost as xgb

        self.companhias = sorted(pc.unique(t["operator_code"]).to_pylist())
        x, y = self._matriz(t, extra), alvo(t)
        alvos = {
            "atraso": (y, {"objective": "reg:absoluteerror", "eval_metric": "mae"}),
            "prob": ((y >= ATRASO_LIMITE).astype(np.float32), {"objective": "binary:logistic", "eval_metric": "aucpr"}),
        }
        if self.quantis:
            objetivo = {"objective": "reg:quantileerror", "quantile_alpha": list(self.quantis), "eval_metric": "quantile"}
            alvos["quantis"] = (y, objetivo)
        self.modelos, self.rodadas = {}, {}
        for nome, (rotulo, objetivo) in alvos.items():
            parametros, inicio = {**self.parametros, **objetivo}, None if base is None else base.modelos[nome]
            ajuste = self._dados(x[~parada], rotulo[~parada])
            conferencia = self._dados(x[parada], rotulo[parada], ref=ajuste)
            teste = xgb.train(
                parametros, ajuste, self.rodadas_maximas, evals=[(conferencia, "parada")],
                early_stopping_rounds=self.paciencia, verbose_eval=False, xgb_model=inicio,
            )  # fmt: skip
            self.rodadas[nome] = teste.best_iteration + 1 - (0 if inicio is None else inicio.num_boosted_rounds())
            del ajuste, conferencia
            self.modelos[nome] = xgb.train(parametros, self._dados(x, rotulo), self.rodadas[nome], xgb_model=inicio)
        return self

    def prever(self, t: pa.Table, extra: np.ndarray | None = None) -> tuple[np.ndarray, ...]:
        """Atraso, probabilidade e, se pedidos, os quantis [voos, quantis] em ordem crescente."""
        partes = []
        for i in range(0, t.num_rows, 1_000_000):  # em blocos, para a matriz de 2024 não precisar caber inteira
            s = slice(i, i + 1_000_000)
            x = self._matriz(t.slice(i, 1_000_000), None if extra is None else extra[s])
            partes.append([m.inplace_predict(x, validate_features=False).astype(np.float64) for m in self.modelos.values()])
        p = [np.concatenate(q) for q in zip(*partes, strict=True)]
        return (*p[:2], *(np.sort(q, axis=1) for q in p[2:]))

    def importancia(self, nome: str = "atraso") -> dict[str, float]:
        ganho = self.modelos[nome].get_score(importance_type="total_gain")
        total = sum(ganho.values()) or 1.0
        return {c: g / total for c, g in sorted(ganho.items(), key=lambda i: -i[1])}
