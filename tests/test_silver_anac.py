"""Testes da silver do Brasil (VRA + RIMA) com registros sintéticos: fuso, junção, matrícula e quarentena."""

import csv
from datetime import UTC, date, datetime

import pyarrow.parquet as pq
import pytest

from daedalus.cli.main import main
from daedalus.domain import contratos
from daedalus.ingestion import anac, silver_anac
from daedalus.ingestion.bts import Mes, Pastas
from daedalus.ingestion.silver_bts import Quarentena, caminho_quarentena, caminho_silver
from daedalus.storage.arquivos import gravar_json, sha256_arquivo
from daedalus.temporal_graph.rotacoes import caminho_arestas

ABR = Mes(2022, 4)


def _vra(numero, origem, destino, pp, pr, cp, cr, situacao="REALIZADO", companhia="GLO"):
    horarios = [f"2022-04-{h}:00" if h else "null" for h in (pp, pr, cp, cr)]
    valores = [companhia, numero, origem, destino, *horarios, situacao, "0"]
    return dict(zip(silver_anac.COLUNAS_VRA, valores, strict=True))


def _mov(tipo, aeroporto, outro, marca, numero, previsto, calco, toque, companhia="GLO"):
    (dp, hp), (dc, hc), (dt, ht) = (h.split(" ") for h in (previsto, calco, toque))
    valores = ["2022", "4", aeroporto, tipo, marca, companhia, numero, f"2022-04-{dp}", f"{hp}:00", f"2022-04-{dc}", f"{hc}:00"]
    return dict(zip(silver_anac.COLUNAS_MOVIMENTACAO, [*valores, outro, f"2022-04-{dt}", f"{ht}:00"], strict=True))


# GRU → MAO → BSB com a mesma aeronave. Manaus está uma hora atrás de Brasília: o RIMA de lá vem em horário local.
VOOS = [
    _vra("1000", "SBGR", "SBEG", "10 08:00", "10 08:10", "10 12:00", "10 12:05"),
    _vra("1001", "SBEG", "SBBR", "10 13:00", "10 13:20", "10 16:00", "10 16:15"),
    _vra("1002", "SBBR", "SBGR", "10 17:00", "", "10 18:30", "", "CANCELADO"),
    _vra("Z1003", "SBBR", "SBGR", "", "10 19:00", "", "10 20:40"),  # sem previsto no VRA
]
MOVIMENTOS = [
    _mov("D", "SBGR", "SBEG", "PRABC", "01000", "10 08:00", "10 08:10", "10 08:25"),
    _mov("P", "SBEG", "SBGR", "PRABC", "1000", "10 11:00", "10 11:05", "10 11:00"),
    _mov("D", "SBEG", "SBBR", "PRABC", "1001", "10 12:00", "10 12:20", "10 12:32"),
    _mov("P", "SBBR", "SBEG", "PRABC", "1001", "10 16:00", "10 16:15", "10 16:09"),
    _mov("D", "SBBR", "SBGR", "PRABC", "1003", "10 18:50", "10 19:00", "10 19:10"),
    _mov("P", "SBGR", "SBBR", "PRABC", "1003", "10 20:20", "10 20:40", "10 20:35"),
]


def _silver(voos, movimentos):
    ligados = silver_anac.juntar(voos, silver_anac.indexar(movimentos))
    return [silver_anac.transformar(r, ABR, ligados.get((i, "D")), ligados.get((i, "P"))) for i, r in enumerate(voos)]


def test_horarios_em_utc_e_matricula():
    ida, volta, cancelado, extra = _silver(VOOS, MOVIMENTOS)
    assert ida["scheduled_dep_utc"] == datetime(2022, 4, 10, 11, 0, tzinfo=UTC)  # Brasília = UTC−3
    assert ida["aircraft_registration"] == "PRABC" and ida["quality_flags"] == []
    assert (ida["departure_delay_min"], ida["arrival_delay_min"]) == (10, 5)
    assert (ida["taxi_out_min"], ida["taxi_in_min"]) == (15, 5)
    assert volta["origin_iata"] == "MAO" and volta["operation_date_local"] == date(2022, 4, 10)
    assert cancelado["status"] == "cancelled" and cancelado["actual_dep_utc"] is None and cancelado["quality_flags"] == []
    assert extra["flight_number"] == 1003 and extra["departure_delay_min"] == 10
    assert extra["quality_flags"] == ["numero_com_letra", "programado_do_rima"]


def test_matriculas_diferentes_nao_escolhe_nenhuma():
    movimentos = [MOVIMENTOS[0], {**MOVIMENTOS[1], "NR_AERONAVE_MARCAS": "PRXYZ"}]
    [voo] = _silver(VOOS[:1], movimentos)
    assert voo["aircraft_registration"] is None and voo["quality_flags"] == ["matricula_divergente"]
    [voo] = _silver(VOOS[:1], MOVIMENTOS[:1])
    assert voo["aircraft_registration"] == "PRABC" and voo["quality_flags"] == ["matricula_em_uma_ponta"]
    [voo] = _silver(VOOS[:1], [])
    assert voo["quality_flags"] == ["matricula_ausente"]


def test_movimento_serve_a_um_voo_so():
    outro = _vra("1000", "SBGR", "SBEG", "10 09:00", "10 09:10", "10 13:00", "10 13:05")
    perto, longe = _silver([VOOS[0], outro], MOVIMENTOS[:1])
    assert perto["aircraft_registration"] == "PRABC" and longe["aircraft_registration"] is None


@pytest.mark.parametrize(
    ("voo", "movimentos", "motivo"),
    [
        (_vra("1", "SBGR", "XXXX", "10 08:00", "10 08:00", "10 09:00", "10 09:00"), [], "aeroporto_sem_fuso"),
        (_vra("1", "SBGR", "SBBR", "10 08:00", "10 08:00", "10 07:00", "10 09:00"), [], "duracao_programada_invalida"),
        (_vra("1", "SBGR", "SBBR", "10 08:00", "10 08:00", "10 09:00", "10 07:00"), [], "chegada_antes_da_partida"),
        (_vra("1", "SBGR", "SBBR", "11 23:50", "10 23:55", "12 01:30", "11 01:35"), [], "previsto_incompativel_com_real"),
        (VOOS[3], [], "partida_programada_ausente"),
        (VOOS[3], [MOVIMENTOS[4], {**MOVIMENTOS[5], "HH_PREVISTO": "23:20:00"}], "programado_do_rima_incoerente"),
    ],
)
def test_quarentena(voo, movimentos, motivo):
    with pytest.raises(Quarentena) as erro:
        _silver([voo], movimentos)
    assert erro.value.motivo == motivo


def test_fora_do_mes_vai_para_quarentena():
    with pytest.raises(Quarentena, match="fora_do_mes"):
        silver_anac.transformar(VOOS[0], Mes(2022, 5), None, None)


def _preparar(raiz, m, voos, movimentos):
    for conjunto, linhas in ((anac.VRA, voos), (anac.MOVIMENTACAO, movimentos)):
        caminho = anac.caminho_csv(raiz, conjunto, m)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        with open(caminho, "w", encoding="utf-8-sig", newline="") as f:
            f.write("Atualizado em: 2026-11-28\r\n")
            w = csv.DictWriter(f, fieldnames=list(linhas[0]), delimiter=";", quoting=csv.QUOTE_ALL)
            w.writeheader()
            w.writerows(linhas)
        gravar_json(anac.caminho_manifesto(raiz, conjunto, m), {"sha256": sha256_arquivo(caminho)})


def test_ponta_a_ponta_sem_tocar_na_pasta_do_bts(tmp_path):
    _preparar(tmp_path, ABR, VOOS, MOVIMENTOS)
    _preparar(tmp_path, Mes(2022, 5), VOOS, MOVIMENTOS)  # vizinho; nenhuma linha de borda
    periodo = ["--inicio", "2022-04", "--fim", "2022-04", "--dados", str(tmp_path)]
    for comando in ("silver", "rotacoes", "auditoria"):
        assert main([comando, "anac", *periodo]) == 0
    pastas = Pastas(tmp_path, "anac")
    assert pq.read_metadata(caminho_quarentena(pastas, ABR)).num_rows == 0
    campos = contratos.carregar_schema("flight_leg")["properties"]
    silver = pq.read_table(caminho_silver(pastas, ABR)).to_pylist()
    for r in silver:
        registro = {k: v for k, v in r.items() if k in campos}
        for k, v in registro.items():
            if isinstance(v, datetime):
                registro[k] = v.strftime("%Y-%m-%dT%H:%M:%SZ")
            elif isinstance(v, date):
                registro[k] = v.isoformat()
        assert contratos.validar("flight_leg", registro) == []
    arestas = pq.read_table(caminho_arestas(pastas, ABR)).to_pylist()
    assert [(a["airport_iata"], a["scheduled_ground_min"]) for a in arestas] == [("MAO", 60), ("BSB", 170)]
    assert silver_anac.silver_mes(ABR, pastas)[0] == "em_dia"
    assert not list(tmp_path.rglob("*bts*"))


def test_2025_e_meses_fora_do_recorte_sao_recusados(tmp_path):
    for m in (Mes(2025, 1), Mes(2022, 3)):
        with pytest.raises(ValueError, match="recorte"):
            silver_anac.silver_mes(m, Pastas(tmp_path, "anac"))
    assert main(["ingest", "anac", "--inicio", "2025-01", "--fim", "2025-01", "--dados", str(tmp_path)]) == 1
