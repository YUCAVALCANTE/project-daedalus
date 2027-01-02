"""Ponto de entrada do comando `daedalus`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from daedalus.data_quality import completude, viabilidade_anac
from daedalus.evaluation import baselines_partida, comparacao_grafo, particoes, transferencia
from daedalus.ingestion import anac, bts, silver_anac, silver_bts
from daedalus.machine_learning import features, features_grafo
from daedalus.propagation import dpe
from daedalus.temporal_graph import auditoria, malha, rotacoes

# Recorte de configs/data_sources/bts.yaml: 2024 com um mês vizinho de cada lado para resolver rotações na borda.
INICIO_PADRAO, FIM_PADRAO = "2023-12", "2025-01"


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="daedalus", description="Project Daedalus: propagação de atrasos na aviação.")
    sub = p.add_subparsers(dest="comando", required=True)
    ingest = sub.add_parser("ingest", help="baixa uma fonte e grava a camada bronze")
    fontes = ingest.add_subparsers(dest="fonte", required=True)
    b = fontes.add_parser("bts", help="BTS Reporting Carrier On-Time Performance, um ZIP por mês")
    _periodo(b)
    b.add_argument("--offline", action="store_true", help="não baixa nada; usa só os ZIP já presentes")
    _periodo_anac(fontes.add_parser("anac", help="ANAC: VRA e Movimentação Aeroportuária, dois CSV por mês"))
    silver = sub.add_parser("silver", help="gera a camada silver (modelo canônico, UTC) e o relatório de completude")
    fontes_silver = silver.add_subparsers(dest="fonte", required=True)
    _periodo(fontes_silver.add_parser("bts", help="BTS: bronze → flight_leg em UTC, quarentena e completude"))
    _periodo_anac(fontes_silver.add_parser("anac", help="ANAC: VRA + RIMA → flight_leg em UTC, quarentena e completude"))
    rot = sub.add_parser("rotacoes", help="reconstrói as rotações por matrícula (rotation_edge)")
    fontes_rot = rot.add_subparsers(dest="fonte", required=True)
    _periodo(fontes_rot.add_parser("bts", help="BTS: silver → rotation_edge com motivos de recusa"))
    _periodo_anac(fontes_rot.add_parser("anac", help="ANAC: silver → rotation_edge com as mesmas regras"))
    aud = sub.add_parser("auditoria", help="auditoria estratificada das rotações (mês, companhia, aeroporto)")
    fontes_aud = aud.add_subparsers(dest="fonte", required=True)
    _periodo(fontes_aud.add_parser("bts", help="BTS: relatório de consistência"))
    _periodo_anac(fontes_aud.add_parser("anac", help="ANAC: relatório de consistência"))
    d = sub.add_parser("dpe", help="DPE baseline (margem de solo, atraso residual) comparado com LateAircraftDelay")
    b = d.add_subparsers(dest="fonte", required=True).add_parser("bts", help="BTS: calibra T_min e compara")
    b.add_argument("--calibracao", default=":".join(dpe.CALIBRACAO_PADRAO), help="meses de calibração, AAAA-MM:AAAA-MM")
    b.add_argument("--avaliacao", default=":".join(dpe.AVALIACAO_PADRAO), help="meses de avaliação, AAAA-MM:AAAA-MM")
    b.add_argument("--dados", type=Path, default=Path("data"), help="pasta raiz dos dados (padrão data/)")
    f = sub.add_parser("features", help="features point-in-time para prever o atraso de partida (ADR 0010)")
    fontes_f = f.add_subparsers(dest="fonte", required=True)
    for fonte, primeiro, fracao, ajuda in (
        ("bts", particoes.TREINO[0], 0.2, "BTS: silver → gold, um arquivo por horizonte e mês"),
        ("anac", particoes.TREINO_COMUM[0], 1.0, "ANAC: as mesmas features, só com voos domésticos"),
    ):
        b = fontes_f.add_parser(fonte, help=ajuda)
        _periodo(b, str(primeiro), str(particoes.VALIDACAO[1]))
        b.add_argument(
            "--fracao-treino", type=float, default=fracao, help=f"amostra do treino (padrão {fracao}); validação é completa"
        )
        b.add_argument("--conferir", action="store_true", help="só refaz as contas com o futuro adulterado; não grava nada")
    g = sub.add_parser("malha", help="grafo de voos da v0.5: rotação observada e inferida, vizinhos de cada voo (ADR 0011)")
    fontes_g = g.add_subparsers(dest="fonte", required=True)
    for fonte, primeiro in (("bts", "2018-12"), ("anac", str(silver_anac.RECORTE[0]))):
        b = fontes_g.add_parser(fonte, help=f"{fonte.upper()}: silver → vetores da malha")
        _periodo(b, primeiro, str(particoes.VALIDACAO[1]))
        b.add_argument("--conferir", action="store_true", help="só refaz as contas com o futuro adulterado; não grava nada")
    e = sub.add_parser("experimento", help="treina e avalia um benchmark; a validação é 2024 e 2025 fica bloqueado")
    benchmarks = e.add_subparsers(dest="benchmark", required=True)
    for nome, modulo, ajuda in (
        ("e01-e02", baselines_partida, "mediana × regressão × XGBoost"),
        ("e03-e08", comparacao_grafo, "XGBoost × LSTM e redes em grafo, com e sem rotação (E03, E04, E05 e E08)"),
        ("e11", transferencia, "transferência EUA–Brasil: modelos e DPE (E11)"),
    ):
        b = benchmarks.add_parser(nome, help=ajuda)
        b.add_argument("--config", type=Path, default=modulo.CONFIG_PADRAO, help="arquivo TOML do experimento")
        b.add_argument("--dados", type=Path, default=Path("data"), help="pasta raiz dos dados (padrão data/)")
        b.set_defaults(modulo=modulo)
    v = sub.add_parser("viabilidade", help="mede se a matrícula pode ser recuperada voo a voo (ADR 0009)")
    a = v.add_subparsers(dest="fonte", required=True).add_parser("anac", help="ANAC: VRA × Movimentação Aeroportuária")
    _periodo(a, str(anac.PRIMEIRO_MES), str(anac.ULTIMO_MES))
    a.add_argument("--descartar", action="store_true", help="apaga cada CSV depois de medir; o manifesto fica")
    return p


def _intervalo(texto: str) -> list[bts.Mes]:
    inicio, _, fim = texto.partition(":")
    return bts.meses(bts.Mes.de_texto(inicio), bts.Mes.de_texto(fim or inicio))


def _periodo(p: argparse.ArgumentParser, padrao_inicio: str = INICIO_PADRAO, padrao_fim: str = FIM_PADRAO) -> None:
    p.add_argument("--inicio", default=padrao_inicio, help=f"primeiro mês, AAAA-MM (padrão {padrao_inicio})")
    p.add_argument("--fim", default=padrao_fim, help=f"último mês, AAAA-MM (padrão {padrao_fim})")
    p.add_argument("--dados", type=Path, default=Path("data"), help="pasta raiz dos dados (padrão data/)")


def _periodo_anac(p: argparse.ArgumentParser) -> None:
    _periodo(p, *map(str, silver_anac.RECORTE))


def _silver(inicio: bts.Mes, fim: bts.Mes, pastas: bts.Pastas) -> None:
    lista, modulo = bts.meses(inicio, fim), silver_anac if pastas.fonte == "anac" else silver_bts
    for m in lista:
        situacao, stats = modulo.silver_mes(m, pastas)
        q = sum(stats["quarentena"].values())
        print(f"{m}: silver {situacao}, {stats['linhas_silver']} etapas, {q} em quarentena")
    print(f"relatório: {completude.gerar(lista, pastas)}")


def _rotacoes(inicio: bts.Mes, fim: bts.Mes, pastas: bts.Pastas) -> None:
    situacao, r = rotacoes.gerar(bts.meses(inicio, fim), pastas)
    recusas = sum(r["recusas"].values())
    print(f"rotações {situacao}: {r['etapas_elegiveis']} etapas elegíveis, {r['pares_candidatos']} pares candidatos")
    print(f"  {r['arestas']} arestas aceitas, {recusas} recusadas: " + ", ".join(f"{k} {v}" for k, v in r["recusas"].items()))
    print(f"  fora: {r['etapas_canceladas']} canceladas, {r['etapas_sem_matricula']} sem matrícula")
    print(f"resumo: {rotacoes.caminho_resumo(pastas)}")


def _features(lista: list[bts.Mes], pastas: bts.Pastas, fracao: float, conferir: bool) -> None:
    particoes.exigir_desbloqueado(lista, "features")
    for m in lista:
        if conferir:
            print(f"{m}: sem vazamento em {features.conferir_mes(m, pastas)} linhas comparadas")
            continue
        situacao, r = features.gerar_mes(m, pastas, fracao)
        gravadas = ", ".join(f"{h} min {c['gravadas']}" for h, c in r["por_horizonte"].items())
        print(f"{m} ({r['particao']}): features {situacao}; {r['etapas']} etapas; gravadas: {gravadas}")


def _malha(lista: list[bts.Mes], pastas: bts.Pastas, conferir: bool) -> None:
    if conferir:
        print(f"sem vazamento em {features_grafo.conferir_meses(lista, pastas)} linhas comparadas")
        return
    situacao, r = malha.gerar(lista, pastas)
    print(f"malha {situacao}: {r['etapas']} etapas")
    for m, c in r["por_mes"].items():
        if "acerto" in c:
            print(f"{m}: rotação inferida acerta {100 * c['acerto']:.1f}% de {c['voos_com_rotacao']} voos")


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.comando == "dpe":
            print(f"relatório: {dpe.gerar(_intervalo(args.calibracao), _intervalo(args.avaliacao), bts.Pastas(args.dados))}")
            return 0
        if args.comando == "experimento":
            print(f"relatório: {args.modulo.executar(args.config, bts.Pastas(args.dados))}")
            return 0
        inicio, fim = bts.Mes.de_texto(args.inicio), bts.Mes.de_texto(args.fim)
        pastas = bts.Pastas(args.dados, args.fonte)
        if args.comando == "ingest" and args.fonte == "anac":
            anac.ingerir(bts.meses(inicio, fim), args.dados)
        elif args.comando == "ingest":
            bts.ingerir(inicio, fim, args.dados, offline=args.offline)
        elif args.comando == "silver":
            _silver(inicio, fim, pastas)
        elif args.comando == "rotacoes":
            _rotacoes(inicio, fim, pastas)
        elif args.comando == "features":
            _features(bts.meses(inicio, fim), pastas, args.fracao_treino, args.conferir)
        elif args.comando == "malha":
            _malha(bts.meses(inicio, fim), pastas, args.conferir)
        elif args.comando == "auditoria":
            print(f"relatório: {auditoria.gerar(bts.meses(inicio, fim), pastas)}")
        elif args.comando == "viabilidade":
            decisao = viabilidade_anac.gerar(bts.meses(inicio, fim), args.dados, descartar=args.descartar)
            print(f"decisão (ADR 0009): {decisao}")
    except (bts.ErroIngestao, ValueError, FileNotFoundError) as e:
        print(f"erro: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
