"""Download dos arquivos mensais da ANAC usados na fase do Brasil (v0.5.1), com manifesto e SHA-256.

Dois conjuntos do portal de dados abertos:

- **VRA** (Voo Regular Ativo): uma linha por voo, com horários previstos e reais e cancelamentos, sem matrícula.
- **Movimentação Aeroportuária** (RIMA): uma linha por pouso ou decolagem, com a matrícula da aeronave.

Os arquivos ficam em `bronze/anac/<conjunto>/AAAA-MM.csv`, byte a byte, e o manifesto em
`manifests/anac/<conjunto>/AAAA-MM.json`. Como no BTS, um arquivo que mudou na fonte para a execução em vez de ser trocado
em silêncio. A exceção é a republicação com as mesmas linhas em outra ordem e outra data na primeira linha, que a ANAC faz de
tempos em tempos: `sha256_conteudo` a reconhece. Meses de 2025 em diante são recusados: o teste final é bloqueado também aqui.
"""

from __future__ import annotations

import csv
import hashlib
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import quote

from daedalus.ingestion.bts import Baixador, ErroIngestao, Mes, _agora, baixar_https
from daedalus.storage.arquivos import escrita_atomica, gravar_json, ler_json, sha256_arquivo

PORTAL = "https://sistemas.anac.gov.br/dadosabertos/"
LICENCA = "Dados abertos do governo federal (Decreto 8.777/2016); o portal não publica licença por conjunto"
PRIMEIRO_MES, ULTIMO_MES = Mes(2019, 3), Mes(2024, 12)
NOMES_MESES = (
    "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
    "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
)  # fmt: skip

VRA, MOVIMENTACAO = "vra", "movimentacao"
COLUNAS = {
    VRA: (
        "ICAO Empresa Aérea",
        "Número Voo",
        "ICAO Aeródromo Origem",
        "ICAO Aeródromo Destino",
        "Partida Prevista",
        "Partida Real",
        "Chegada Prevista",
        "Chegada Real",
        "Situação Voo",
    ),
    MOVIMENTACAO: (
        "ANO",
        "MES",
        "NR_AEROPORTO_REFERENCIA",
        "NR_MOVIMENTO_TIPO",
        "NR_AERONAVE_MARCAS",
        "NR_AERONAVE_OPERADOR",
        "NR_VOO_NUMERO",
        "DT_PREVISTO",
        "HH_PREVISTO",
        "DT_CALCO",
        "HH_CALCO",
    ),
}


def url(conjunto: str, m: Mes) -> str:
    if conjunto == VRA:
        pasta = f"Voos e operações aéreas/Voo Regular Ativo (VRA)/{m.ano}/{m.mes:02d} - {NOMES_MESES[m.mes - 1]}"
        nome = f"VRA_{m.ano}{m.mes}.csv"  # mês sem zero à esquerda, como a ANAC publica
    elif conjunto == MOVIMENTACAO:
        pasta = f"Operador Aeroportuário/Dados de Movimentação Aeroportuárias/{m.ano}"
        nome = f"Movimentacoes_Aeroportuarias_{m.ano}{m.mes:02d}.csv"
    else:
        raise ValueError(f"conjunto desconhecido: {conjunto}")
    return PORTAL + quote(f"{pasta}/{nome}")


def caminho_csv(raiz: Path, conjunto: str, m: Mes) -> Path:
    return raiz / "bronze" / "anac" / conjunto / f"{m}.csv"


def caminho_manifesto(raiz: Path, conjunto: str, m: Mes) -> Path:
    return raiz / "manifests" / "anac" / conjunto / f"{m}.json"


def conferir_periodo(m: Mes) -> None:
    if not (PRIMEIRO_MES.ano, PRIMEIRO_MES.mes) <= (m.ano, m.mes) <= (ULTIMO_MES.ano, ULTIMO_MES.mes):
        raise ValueError(f"{m} fora do recorte {PRIMEIRO_MES} a {ULTIMO_MES} (2025 é o teste final e fica bloqueado)")


def baixar(raiz: Path, conjunto: str, m: Mes, baixador: Baixador = baixar_https) -> dict:
    """Garante o CSV original e o manifesto do mês; devolve o manifesto."""
    conferir_periodo(m)
    destino, manifesto = caminho_csv(raiz, conjunto, m), ler_json(caminho_manifesto(raiz, conjunto, m))
    if destino.exists():
        sha = sha256_arquivo(destino)
        if manifesto and not _confere(destino, sha, manifesto):
            raise ErroIngestao(f"{destino} não confere com o manifesto ({sha} ≠ {manifesto['sha256']}); apague um dos dois")
    else:
        with escrita_atomica(destino) as tmp:
            baixador(url(conjunto, m), tmp)
            _cabecalho(tmp, conjunto)
            sha = sha256_arquivo(tmp)
            if manifesto and not _confere(tmp, sha, manifesto):
                raise ErroIngestao(
                    f"a ANAC publicou {conjunto} {m} com conteúdo diferente do manifesto ({sha} ≠ {manifesto['sha256']}). "
                    "Revise a mudança e apague o manifesto antigo para aceitar a nova versão."
                )
    if manifesto:
        return manifesto
    manifesto = {
        "fonte": f"anac_{conjunto}",
        "periodo": str(m),
        "url": url(conjunto, m),
        "publicado_em": _cabecalho(destino, conjunto)[0],
        "adquirido_em": _agora(),
        "sha256": sha,
        "sha256_conteudo": sha256_conteudo(destino),
        "tamanho_bytes": destino.stat().st_size,
        "licenca": LICENCA,
    }
    gravar_json(caminho_manifesto(raiz, conjunto, m), manifesto)
    return manifesto


def sha256_conteudo(caminho: Path) -> str:
    """Hash das linhas em ordem alfabética, sem a data de publicação: igual para o mesmo conteúdo em outra ordem."""
    linhas = caminho.read_bytes().removeprefix(b"\xef\xbb\xbf").splitlines()
    if linhas and linhas[0].strip(b'"').lower().startswith(b"atualizado em"):
        del linhas[0]
    return hashlib.sha256(b"\n".join(sorted(linhas))).hexdigest()


def _confere(caminho: Path, sha: str, manifesto: dict) -> bool:
    return sha == manifesto["sha256"] or manifesto.get("sha256_conteudo") == sha256_conteudo(caminho)


def ingerir(lista: list[Mes], raiz: Path, baixador: Baixador = baixar_https, avisar=print) -> None:
    """Garante os dois arquivos e os manifestos de cada mês. O CSV original já é a camada bronze."""
    for m in lista:
        conferir_periodo(m)
    for m in lista:
        shas = {c: baixar(raiz, c, m, baixador)["sha256"][:12] for c in (VRA, MOVIMENTACAO)}
        avisar(f"{m}: " + ", ".join(f"{c} sha256 {sha}…" for c, sha in shas.items()))


def _cabecalho(caminho: Path, conjunto: str) -> tuple[str | None, int, list[str]]:
    """Devolve (data de publicação, linhas a pular, colunas). A primeira linha costuma ser `Atualizado em: AAAA-MM-DD`."""
    with open(caminho, encoding="utf-8-sig", errors="replace", newline="") as f:
        primeira, segunda = f.readline().strip(), f.readline().strip()
    publicado, pular, linha = None, 0, primeira
    if primeira.strip('"').lower().startswith("atualizado em"):
        publicado, pular, linha = primeira.strip('"').split(":", 1)[1].strip(), 1, segunda
    colunas = next(csv.reader([linha], delimiter=";"), [])
    faltando = [c for c in COLUNAS[conjunto] if c not in colunas]
    if faltando:
        raise ErroIngestao(f"colunas ausentes em {conjunto} ({caminho.name}): {faltando}")
    return publicado, pular, colunas


def ler(caminho: Path, conjunto: str, usadas: tuple[str, ...] | None = None) -> Iterator[dict[str, str]]:
    """Linhas do CSV como dicionário, só com as colunas usadas. `null` da fonte vira texto vazio."""
    usadas = usadas or COLUNAS[conjunto]
    _, pular, colunas = _cabecalho(caminho, conjunto)
    if faltando := [c for c in usadas if c not in colunas]:
        raise ErroIngestao(f"colunas ausentes em {conjunto} ({caminho.name}): {faltando}")
    indices = [(c, colunas.index(c)) for c in usadas]
    with open(caminho, encoding="utf-8-sig", newline="") as f:
        leitor = csv.reader(f, delimiter=";")
        for _ in range(pular + 1):
            next(leitor)
        for n, linha in enumerate(leitor, start=pular + 2):
            if len(linha) != len(colunas):
                raise ErroIngestao(f"{caminho.name}, linha {n}: {len(linha)} campos, esperados {len(colunas)}")
            yield {c: "" if (v := linha[i].strip()) == "null" else v for c, i in indices}
