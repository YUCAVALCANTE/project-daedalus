"""Testes da camada silver do BTS: UTC, virada de dia, horário de verão, quarentena, contrato e completude."""

from datetime import UTC, date, datetime

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from daedalus.cli.main import main
from daedalus.data_quality import completude
from daedalus.domain import contratos
from daedalus.ingestion import bts, silver_bts


def _bronze(**mudancas):
    r = dict.fromkeys(bts.COLUNAS)
    r.update(
        FlightDate=date(2024, 1, 15), Reporting_Airline="UA", DOT_ID_Reporting_Airline="19977", IATA_CODE_Reporting_Airline="UA",
        Tail_Number="N12345", Flight_Number_Reporting_Airline="1234", OriginAirportID="13930", Origin="ORD",
        DestAirportID="12892", Dest="LAX", CRSDepTime="0905", DepTime="0912", DepDelay=7.0, TaxiOut=18.0, TaxiIn=6.0,
        CRSArrTime="1130", ArrTime="1140", ArrDelay=10.0, Cancelled=0.0, Diverted=0.0, CRSElapsedTime=265.0,
        CarrierDelay=None,
    )  # fmt: skip
    r.update(mudancas)
    return r


def _utc(*args):
    return datetime(*args, tzinfo=UTC)


def _q(**mudancas):
    with pytest.raises(silver_bts.Quarentena) as e:
        silver_bts.transformar_linha(_bronze(**mudancas))
    return e.value.motivo


def test_horarios_em_utc_a_partir_do_fuso_do_aeroporto():
    s = silver_bts.transformar_linha(_bronze())
    assert s["scheduled_dep_utc"] == _utc(2024, 1, 15, 15, 5)  # 09:05 CST = UTC-6
    assert s["scheduled_arr_utc"] == _utc(2024, 1, 15, 19, 30)  # 11:30 PST = UTC-8
    assert s["actual_dep_utc"] == _utc(2024, 1, 15, 15, 12)
    assert s["actual_arr_utc"] == _utc(2024, 1, 15, 19, 40)
    assert s["status"] == "operated" and s["quality_flags"] == []
    assert s["flight_id"] == "bts:2024-01-15:UA:1234:ORD:0905"


def test_2400_e_meia_noite_do_dia_seguinte():
    s = silver_bts.transformar_linha(_bronze(CRSDepTime="2400", DepTime="0007", CRSArrTime="0225", ArrTime="0235"))
    assert s["scheduled_dep_utc"] == _utc(2024, 1, 16, 6, 0)
    assert "horario_2400" in s["quality_flags"] and "partida_real_diverge" not in s["quality_flags"]


def test_voo_noturno_vira_o_dia_e_troca_de_fuso():
    s = silver_bts.transformar_linha(
        _bronze(
            Origin="LAX", Dest="JFK", CRSDepTime="2300", DepTime="2307", CRSArrTime="0630", ArrTime="0640", CRSElapsedTime=330.0
        )
    )
    assert s["scheduled_dep_utc"] == _utc(2024, 1, 16, 7, 0)
    assert s["scheduled_arr_utc"] == _utc(2024, 1, 16, 12, 30)  # 07:30 EST do dia 16
    assert "chegada_programada_diverge" in s["quality_flags"]  # o BTS diz 06:30; a duração diz 07:30


def test_horario_de_verao():
    assert _q(FlightDate=date(2024, 3, 10), CRSDepTime="0230", DepTime=None, DepDelay=None) == "horario_local_inexistente"
    s = silver_bts.transformar_linha(_bronze(FlightDate=date(2024, 11, 3), CRSDepTime="0130", DepTime="0137", CRSArrTime="0355"))
    assert "horario_local_ambiguo" in s["quality_flags"]
    assert s["scheduled_dep_utc"] == _utc(2024, 11, 3, 6, 30)  # primeira ocorrência, ainda CDT (UTC-5)


def test_cancelado_e_desviado_nao_tem_chegada():
    c = silver_bts.transformar_linha(
        _bronze(Cancelled=1.0, CancellationCode="B", DepTime=None, DepDelay=None, ArrTime=None, ArrDelay=None, TaxiOut=None)
    )
    assert c["status"] == "cancelled" and c["cancellation_code"] == "B"
    assert c["actual_arr_utc"] is None and c["arrival_delay_min"] is None
    d = silver_bts.transformar_linha(_bronze(Diverted=1.0, ArrTime=None, ArrDelay=None))
    assert d["status"] == "diverted" and d["arrival_delay_min"] is None and d["actual_arr_utc"] is None
    assert "atraso_chegada_ausente" not in d["quality_flags"]


def test_matricula_nunca_e_inventada():
    assert silver_bts.transformar_linha(_bronze(Tail_Number=None))["quality_flags"] == ["matricula_ausente"]
    s = silver_bts.transformar_linha(_bronze(Tail_Number="??"))
    assert s["aircraft_registration"] is None and "matricula_invalida" in s["quality_flags"]
    assert silver_bts.transformar_linha(_bronze(Tail_Number=" n123ab "))["aircraft_registration"] == "N123AB"


def test_codigo_historico_pbi_tem_fuso():
    # Na quarentena real de 2023-12 a 2025-01, 100% dos "aeroporto_sem_fuso" (70.463 linhas) eram PBI.
    s = silver_bts.transformar_linha(_bronze(Origin="PBI", OriginAirportID="14027", CRSDepTime="0905", DepTime="0912"))
    assert s["scheduled_dep_utc"] == _utc(2024, 1, 15, 14, 5)  # 09:05 EST = UTC-5
    assert silver_bts.fusos()["PBI"] == "America/New_York"


def test_motivos_de_quarentena():
    assert _q(Origin="ZZZ") == "aeroporto_sem_fuso"
    assert _q(CRSDepTime="9:05") == "horario_ilegivel"
    assert _q(CRSDepTime="0975") == "horario_ilegivel"
    assert _q(CRSDepTime=None) == "partida_programada_ausente"
    assert _q(CRSElapsedTime=0.0) == "duracao_programada_invalida"
    assert _q(Flight_Number_Reporting_Airline="ABC") == "numero_de_voo_ilegivel"
    assert _q(DepDelay=300.0, ArrDelay=-10.0) == "chegada_antes_da_partida"


def _json(s):
    r = dict(s)
    for k, v in r.items():
        if isinstance(v, datetime):
            r[k] = v.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        elif isinstance(v, date):
            r[k] = v.isoformat()
    r.pop("operator_code"), r.pop("origin_iata"), r.pop("destination_iata")
    return r


@pytest.mark.parametrize(
    "mudancas",
    [{}, {"Tail_Number": None}, {"Diverted": 1.0, "ArrTime": None, "ArrDelay": None}, {"CRSDepTime": "2400", "DepTime": "0007"}],
)
def test_silver_respeita_o_contrato_flight_leg(mudancas):
    assert contratos.validar("flight_leg", _json(silver_bts.transformar_linha(_bronze(**mudancas)))) == []


def test_contrato_do_cancelado():
    s = silver_bts.transformar_linha(_bronze(Cancelled=1.0, CancellationCode="A", DepTime=None, DepDelay=None, ArrDelay=None))
    assert contratos.validar("flight_leg", _json(s)) == []


JAN = bts.Mes(2024, 1)


def _gravar_bronze(raiz, linhas, sha="a" * 64):
    pastas = bts.Pastas(raiz)
    destino = pastas.parquet(JAN)
    destino.parent.mkdir(parents=True)
    schema = pa.schema(list(bts.COLUNAS.items()))
    tabela = pa.Table.from_pylist(linhas, schema=schema).replace_schema_metadata({"daedalus.sha256_origem": sha})
    pq.write_table(tabela, destino)
    return pastas


LINHAS = [
    _bronze(),
    _bronze(),  # duplicada
    _bronze(Origin="ZZZ"),
    _bronze(Flight_Number_Reporting_Airline="77", Tail_Number=None, Reporting_Airline="DL"),
    _bronze(
        Flight_Number_Reporting_Airline="78",
        Cancelled=1.0,
        CancellationCode="C",
        DepTime=None,
        DepDelay=None,
        ArrTime=None,
        ArrDelay=None,
    ),
]


def test_silver_do_mes_quarentena_e_idempotencia(tmp_path):
    pastas = _gravar_bronze(tmp_path, LINHAS)
    situacao, stats = silver_bts.silver_mes(JAN, pastas)
    assert situacao == "gerado"
    assert stats["linhas_bronze"] == 5 and stats["linhas_silver"] == 3
    assert stats["quarentena"] == {"aeroporto_sem_fuso": 1, "chave_duplicada": 1}
    assert stats["flags"] == {"matricula_ausente": 1}
    tabela = pq.read_table(silver_bts.caminho_silver(pastas, JAN))
    assert tabela.schema.field("scheduled_dep_utc").type == pa.timestamp("ms", tz="UTC")
    assert tabela.schema.metadata[b"daedalus.versao_fusos"].startswith(b"airportsdata ")
    q = pq.read_table(silver_bts.caminho_quarentena(pastas, JAN)).to_pylist()
    assert sorted(r["linha_bronze"] for r in q) == [1, 2]

    mtime = silver_bts.caminho_silver(pastas, JAN).stat().st_mtime_ns
    assert silver_bts.silver_mes(JAN, pastas)[0] == "em_dia"
    assert silver_bts.caminho_silver(pastas, JAN).stat().st_mtime_ns == mtime


def test_bronze_novo_refaz_a_silver(tmp_path):
    pastas = _gravar_bronze(tmp_path, LINHAS)
    silver_bts.silver_mes(JAN, pastas)
    pq.write_table(
        pq.read_table(pastas.parquet(JAN)).replace_schema_metadata({"daedalus.sha256_origem": "b" * 64}), pastas.parquet(JAN)
    )
    assert silver_bts.silver_mes(JAN, pastas)[0] == "gerado"


def test_relatorio_de_completude(tmp_path):
    pastas = _gravar_bronze(tmp_path, LINHAS)
    silver_bts.silver_mes(JAN, pastas)
    md = completude.gerar([JAN], pastas).read_text(encoding="utf-8")
    assert "| 2024-01 | 5 | 2 (40.00%) | aeroporto_sem_fuso: 1, chave_duplicada: 1 |" in md
    assert "| DL | 1 | 0.00% | 0.00% | 100.00% |" in md
    assert "| UA | 2 | 50.00% | 0.00% | 0.00% |" in md
    csv = (tmp_path / "reports/bts/completude_por_aeroporto.csv").read_text()
    assert csv.splitlines()[0].startswith('"aeroporto","voos","cancelado","desviado","matricula_ausente"')


def test_cli_silver(tmp_path, capsys):
    _gravar_bronze(tmp_path, LINHAS)
    assert main(["silver", "bts", "--inicio", "2024-01", "--fim", "2024-01", "--dados", str(tmp_path)]) == 0
    saida = capsys.readouterr().out
    assert "2024-01: silver gerado, 3 etapas, 2 em quarentena" in saida and "completude.md" in saida
    assert main(["silver", "bts", "--inicio", "2024-02", "--fim", "2024-02", "--dados", str(tmp_path)]) == 1
