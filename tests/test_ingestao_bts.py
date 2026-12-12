"""Testes da ingestão BTS com um ZIP sintético no formato do PREZIP (nenhum acesso à rede)."""

import csv
import io
import json
import zipfile

import pyarrow.parquet as pq
import pytest

from daedalus.cli.main import main
from daedalus.ingestion import bts

# Cabeçalho no formato do BTS: mais colunas que as usadas, aspas e vírgula final.
EXTRAS = ["Year", "Quarter", "Month", "DayofMonth", "OriginCityName", "DestCityName", "Flights"]
CABECALHO = EXTRAS[:4] + list(bts.COLUNAS) + EXTRAS[4:] + [""]


def _linha(data="2024-01-15", cauda="N12345", dep="0905", arr="1130", cancelado="0.00", **extra):
    base = dict.fromkeys(CABECALHO, "")
    base.update(
        Year=data[:4], Month=str(int(data[5:7])), FlightDate=data, Reporting_Airline="UA", DOT_ID_Reporting_Airline="19977",
        IATA_CODE_Reporting_Airline="UA", Tail_Number=cauda, Flight_Number_Reporting_Airline="1234", OriginAirportID="13930",
        Origin="ORD", DestAirportID="12892", Dest="LAX", CRSDepTime=dep, DepTime="0912", DepDelay="7.00", TaxiOut="18.00",
        CRSArrTime=arr, ArrTime="1140", ArrDelay="10.00", Cancelled=cancelado, Diverted="0.00", Distance="1744.00",
        OriginCityName="Chicago, IL", DestCityName="Los Angeles, CA", Flights="1.00",
    )  # fmt: skip
    base.update(extra)
    return base


def _zip(caminho, linhas, nome="On_Time_Reporting_Carrier_On_Time_Performance_(1987_present)_2024_1.csv"):
    texto = io.StringIO()
    w = csv.DictWriter(texto, fieldnames=CABECALHO, quoting=csv.QUOTE_NONNUMERIC)
    w.writeheader()
    w.writerows(linhas)
    with zipfile.ZipFile(caminho, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(nome, texto.getvalue())
        zf.writestr("readme.html", "<html></html>")


LINHAS_JAN = [
    _linha(),
    _linha(cauda="", dep="2359", arr="2400"),
    _linha(data="2024-01-31", cancelado="1.00", CancellationCode="B", DepTime="", ArrTime="", DepDelay="", ArrDelay=""),
]


class FonteFalsa:
    """Substitui o download: guarda as URLs pedidas e grava o ZIP sintético."""

    def __init__(self, linhas=LINHAS_JAN):
        self.urls, self.linhas = [], linhas

    def __call__(self, url, destino):
        self.urls.append(url)
        _zip(destino, self.linhas)


JAN = bts.Mes(2024, 1)


def test_url_e_meses():
    assert bts.url_do_mes(JAN).endswith("_1987_present_2024_1.zip")
    assert [str(m) for m in bts.meses(bts.Mes(2023, 12), bts.Mes(2024, 2))] == ["2023-12", "2024-01", "2024-02"]
    with pytest.raises(ValueError):
        bts.meses(JAN, bts.Mes(2023, 12))
    with pytest.raises(ValueError):
        bts.Mes.de_texto("2024-13")


def test_baixa_grava_manifesto_e_parquet(tmp_path):
    fonte = FonteFalsa()
    resumo = bts.ingerir(JAN, JAN, tmp_path, baixador=fonte, avisar=lambda _: None)
    assert resumo[0]["zip"] == "baixado" and resumo[0]["parquet"] == "convertido" and resumo[0]["linhas"] == 3
    manifesto = json.loads((tmp_path / "manifests/bts/2024-01.json").read_text())
    assert manifesto["sha256"] == bts.sha256_arquivo(tmp_path / "bronze/bts/zip/2024-01.zip")
    assert manifesto["url"] == fonte.urls[0] and manifesto["adquirido_em"].endswith("Z")
    assert "Domínio público" in manifesto["licenca"]

    tabela = pq.read_table(tmp_path / "bronze/bts/parquet/ano=2024/mes=01/parte.parquet")
    assert tabela.column_names == list(bts.COLUNAS)
    assert tabela.column("CRSArrTime").to_pylist() == ["1130", "2400", "1130"]  # "2400" e zeros à esquerda preservados
    assert tabela.column("CRSDepTime").to_pylist()[0] == "0905"
    assert tabela.column("Tail_Number").to_pylist()[1] is None  # matrícula ausente fica nula, nunca inventada
    assert tabela.column("ArrDelay").to_pylist() == [10.0, 10.0, None]
    assert tabela.schema.metadata[b"daedalus.sha256_origem"].decode() == manifesto["sha256"]


def test_reexecucao_nao_baixa_nem_reescreve(tmp_path):
    fonte = FonteFalsa()
    bts.ingerir(JAN, JAN, tmp_path, baixador=fonte, avisar=lambda _: None)
    parquet = tmp_path / "bronze/bts/parquet/ano=2024/mes=01/parte.parquet"
    antes = (parquet.stat().st_mtime_ns, (tmp_path / "manifests/bts/2024-01.json").read_text())
    resumo = bts.ingerir(JAN, JAN, tmp_path, baixador=fonte, avisar=lambda _: None)
    assert len(fonte.urls) == 1
    assert resumo[0]["zip"] == "em_dia" and resumo[0]["parquet"] == "em_dia"
    assert (parquet.stat().st_mtime_ns, (tmp_path / "manifests/bts/2024-01.json").read_text()) == antes


def test_zip_apagado_e_baixado_de_novo_com_mesmo_hash(tmp_path):
    fonte = FonteFalsa()
    bts.ingerir(JAN, JAN, tmp_path, baixador=fonte, avisar=lambda _: None)
    (tmp_path / "bronze/bts/zip/2024-01.zip").unlink()
    resumo = bts.ingerir(JAN, JAN, tmp_path, baixador=fonte, avisar=lambda _: None)
    assert resumo[0]["zip"] == "baixado" and resumo[0]["parquet"] == "em_dia"


def test_fonte_republicada_com_outro_conteudo_para(tmp_path):
    bts.ingerir(JAN, JAN, tmp_path, baixador=FonteFalsa(), avisar=lambda _: None)
    (tmp_path / "bronze/bts/zip/2024-01.zip").unlink()
    with pytest.raises(bts.ErroIngestao, match="conteúdo diferente"):
        bts.ingerir(JAN, JAN, tmp_path, baixador=FonteFalsa(LINHAS_JAN[:1]), avisar=lambda _: None)
    assert not (tmp_path / "bronze/bts/zip/2024-01.zip").exists()  # nada pela metade


def test_zip_alterado_localmente_para(tmp_path):
    bts.ingerir(JAN, JAN, tmp_path, baixador=FonteFalsa(), avisar=lambda _: None)
    _zip(tmp_path / "bronze/bts/zip/2024-01.zip", LINHAS_JAN[:2])
    with pytest.raises(bts.ErroIngestao, match="não confere"):
        bts.ingerir(JAN, JAN, tmp_path, baixador=FonteFalsa(), avisar=lambda _: None)


def test_zip_colocado_a_mao_e_registrado_offline(tmp_path):
    zip_ = tmp_path / "bronze/bts/zip/2024-01.zip"
    zip_.parent.mkdir(parents=True)
    _zip(zip_, LINHAS_JAN)
    resumo = bts.ingerir(JAN, JAN, tmp_path, offline=True, avisar=lambda _: None)
    assert resumo[0]["zip"] == "registrado" and resumo[0]["linhas"] == 3


def test_offline_sem_zip_falha(tmp_path):
    with pytest.raises(bts.ErroIngestao, match="offline"):
        bts.ingerir(JAN, JAN, tmp_path, offline=True, avisar=lambda _: None)


def test_download_que_nao_e_zip_e_recusado(tmp_path):
    def html(url, destino):
        destino.write_text("<html>manutenção</html>")

    with pytest.raises(bts.ErroIngestao, match="ZIP válido"):
        bts.ingerir(JAN, JAN, tmp_path, baixador=html, avisar=lambda _: None)
    assert not (tmp_path / "manifests/bts/2024-01.json").exists()


def test_coluna_ausente_e_data_fora_do_mes(tmp_path):
    with pytest.raises(bts.ErroIngestao, match="fora de 2024-01"):
        bts.ingerir(JAN, JAN, tmp_path, baixador=FonteFalsa([_linha(data="2024-02-01")]), avisar=lambda _: None)

    def sem_matricula(url, destino):
        with zipfile.ZipFile(destino, "w") as zf:
            zf.writestr("x.csv", "FlightDate,Origin\n2024-01-01,ORD\n")

    with pytest.raises(bts.ErroIngestao, match="colunas ausentes"):
        bts.ingerir(bts.Mes(2024, 3), bts.Mes(2024, 3), tmp_path, baixador=sem_matricula, avisar=lambda _: None)


def test_so_https():
    with pytest.raises(bts.ErroIngestao, match="HTTPS"):
        bts.baixar_https("http://transtats.bts.gov/x.zip", None)


def test_cli(tmp_path, capsys):
    zip_ = tmp_path / "bronze/bts/zip/2024-01.zip"
    zip_.parent.mkdir(parents=True)
    _zip(zip_, LINHAS_JAN)
    assert main(["ingest", "bts", "--inicio", "2024-01", "--fim", "2024-01", "--dados", str(tmp_path), "--offline"]) == 0
    assert "2024-01: zip registrado, parquet convertido, 3 linhas" in capsys.readouterr().out
    assert main(["ingest", "bts", "--inicio", "2024-02", "--fim", "2024-02", "--dados", str(tmp_path), "--offline"]) == 1
    assert "erro:" in capsys.readouterr().err
