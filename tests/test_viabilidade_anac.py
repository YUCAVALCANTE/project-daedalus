"""Testes da viabilidade da ANAC com arquivos sintéticos no formato do portal (nenhum acesso à rede)."""

import csv
import io
import json
from datetime import datetime

import pytest

from daedalus.data_quality import viabilidade_anac as via
from daedalus.ingestion import anac, bts
from daedalus.ingestion.bts import ErroIngestao, Mes

JAN = Mes(2024, 1)


def _vra(numero, origem, destino, partida, chegada, situacao="REALIZADO", real=True):
    return dict(
        zip(
            anac.COLUNAS[anac.VRA],
            [
                "GLO",
                numero,
                origem,
                destino,
                partida,
                partida if real else "null",
                chegada,
                chegada if real else "null",
                situacao,
            ],
            strict=True,
        )
    )


def _mov(tipo, aeroporto, marca, numero, quando, mes="1"):
    data, hora = quando.split(" ")
    return dict(
        zip(
            anac.COLUNAS[anac.MOVIMENTACAO],
            ["2024", mes, aeroporto, tipo, marca, "GLO", numero, data, hora, data, hora],
            strict=True,
        )
    )


VOOS = [
    _vra("1000", "SBGR", "SBBR", "2024-01-10 08:00:00", "2024-01-10 10:00:00"),
    _vra("1001", "SBBR", "SBRF", "2024-01-10 11:00:00", "2024-01-10 13:30:00"),
    _vra("1002", "SBRF", "SWXX", "2024-01-10 15:00:00", "2024-01-10 16:00:00"),
    _vra("1003", "SBRF", "SBSV", "2024-01-10 18:00:00", "2024-01-10 19:00:00", "CANCELADO", real=False),
]
MOVIMENTOS = [
    _mov("D", "SBGR", "PRABC", "01000", "2024-01-10 08:00:00"),
    _mov("P", "SBBR", "PRABC", "1000", "2024-01-10 10:05:00"),
    _mov("D", "SBGR", "PRZZZ", "1000", "2024-01-11 08:00:00"),  # mesmo número, outro dia
    _mov("D", "SBBR", "PRABC", "1001", "2024-01-10 11:00:00"),
    _mov("P", "SBRF", "MAR/50", "1001", "2024-01-10 13:30:00"),  # matrícula estragada na fonte
]


def _gravar(destino, linhas):
    with open(destino, "w", encoding="utf-8-sig", newline="") as f:
        f.write("Atualizado em: 2026-11-28\r\n")
        w = csv.DictWriter(f, fieldnames=list(linhas[0]), delimiter=";", quoting=csv.QUOTE_ALL)
        w.writeheader()
        w.writerows(linhas)


class FonteFalsa:
    def __init__(self, voos=VOOS):
        self.urls, self.voos = [], voos

    def __call__(self, url, destino):
        self.urls.append(url)
        _gravar(destino, self.voos if "VRA_" in url else MOVIMENTOS)


def test_urls_seguem_os_nomes_da_anac():
    assert anac.url(anac.VRA, Mes(2024, 3)).endswith("/2024/03%20-%20Mar%C3%A7o/VRA_20243.csv")
    assert anac.url(anac.MOVIMENTACAO, Mes(2024, 3)).endswith("/2024/Movimentacoes_Aeroportuarias_202403.csv")


def test_mede_um_mes(tmp_path):
    r, estratos = via.medir_mes(tmp_path, JAN, FonteFalsa())
    assert r["voos_domesticos"] == 3  # o cancelado fica fora
    assert r["cobertura"] == pytest.approx(2 / 3)  # o voo saindo de um aeroporto sem registro não ganha matrícula
    assert r["duas_pontas"] == pytest.approx(1 / 3) and r["concordancia"] == 1.0
    assert (r["pares"], r["continuidade"]) == (1, 1.0)
    assert r["mov_matricula_invalida"] == 1 and not r["aprovado"]
    assert estratos["origem"]["SBRF", "voos"] == 1 and estratos["origem"]["SBRF", "com_matricula"] == 0
    manifesto = json.loads((tmp_path / "manifests/anac/vra/2024-01.json").read_text())
    assert manifesto["sha256"] == r["sha256_vra"] and manifesto["publicado_em"] == "2026-11-28"


def test_horario_longe_demais_nao_casa():
    voos, _ = via.ler_voos([_vra("1000", "SBGR", "SBBR", "2024-01-10 08:00:00", "2024-01-10 10:00:00")])
    indice, contagem = via.indexar([_mov("D", "SBGR", "PRABC", "1000", "2024-01-10 11:01:00", mes="2")], JAN)
    via.juntar(voos, indice)
    assert voos[0].matricula is None and contagem["fora_do_mes"] == 1


def test_formatos_de_data():
    esperado = datetime(2019, 3, 1, 8, 5)
    assert via.instante("2019-03-01 08:05:00") == via.instante("01/03/2019 08:05") == esperado
    assert via.instante("") is None and via.instante("Microsoft.SqlServer.Dts.Pipeline.BlobColumn") is None


def test_2025_bloqueado_e_arquivo_republicado_para(tmp_path):
    with pytest.raises(ValueError, match="bloqueado"):
        via.gerar([Mes(2025, 1)], tmp_path, FonteFalsa())
    anac.baixar(tmp_path, anac.VRA, JAN, FonteFalsa())
    anac.caminho_csv(tmp_path, anac.VRA, JAN).unlink()
    with pytest.raises(ErroIngestao, match="conteúdo diferente"):
        anac.baixar(tmp_path, anac.VRA, JAN, FonteFalsa(VOOS[:1]))


def test_reexecucao_nao_baixa_de_novo_e_descartar_mantem_manifesto(tmp_path):
    fonte = FonteFalsa()
    via.gerar([JAN], tmp_path, fonte, avisar=lambda _: None)
    via.gerar([JAN], tmp_path, fonte, descartar=True, avisar=lambda _: None)
    assert len(fonte.urls) == 2
    assert not anac.caminho_csv(tmp_path, anac.VRA, JAN).exists()
    assert anac.caminho_manifesto(tmp_path, anac.VRA, JAN).exists()
    assert (tmp_path / "reports/anac/viabilidade/por_mes.csv").exists()


def test_regra_de_decisao():
    def serie(reprovados):
        meses = [f"{a}-{m:02d}" for a in (2023, 2024) for m in range(1, 13)]
        return [{"mes": m, "aprovado": m not in reprovados} for m in meses]

    assert via.decidir(serie(set())) == "seguir"
    assert via.decidir(serie({"2023-01", "2023-02"})) == "seguir"  # 22/24
    assert via.decidir(serie({"2023-01", "2023-02", "2023-03"})) == "restringir"
    assert via.recorte(serie({"2023-01", "2023-02", "2023-03"})) == ("2023-04", "2024-12")
    assert via.recorte(serie({"2024-12"})) is None
    assert via.decidir(serie({"2024-05"})) == "parar"
    assert via.decidir(serie(set())[:14]) == "incompleta"


def test_download_cortado_nao_vira_arquivo(tmp_path, monkeypatch):
    class Resposta(io.BytesIO):
        headers = {"Content-Length": "100"}

    monkeypatch.setattr(bts.urllib.request, "urlopen", lambda *_, **__: Resposta(b"so o comeco"))
    with pytest.raises(ErroIngestao, match="incompleto"):
        anac.baixar(tmp_path, anac.VRA, JAN)
    assert not anac.caminho_csv(tmp_path, anac.VRA, JAN).exists()
    assert not anac.caminho_manifesto(tmp_path, anac.VRA, JAN).exists()


def test_republicacao_em_outra_ordem_e_aceita(tmp_path):
    def republicada(voos):
        def baixar(url, destino):
            FonteFalsa(voos)(url, destino)
            destino.write_bytes(destino.read_bytes().replace(b"2026-11-28", b"2026-12-30", 1))

        return baixar

    antes = anac.baixar(tmp_path, anac.VRA, JAN, FonteFalsa())
    arquivo = anac.caminho_csv(tmp_path, anac.VRA, JAN)
    original = arquivo.read_bytes()
    arquivo.unlink()
    for _ in range(2):  # a segunda vez confere o arquivo que já está no disco
        assert anac.baixar(tmp_path, anac.VRA, JAN, republicada(VOOS[::-1])) == antes
        assert arquivo.read_bytes() != original
    arquivo.unlink()
    with pytest.raises(ErroIngestao, match="conteúdo diferente"):
        anac.baixar(tmp_path, anac.VRA, JAN, republicada(VOOS[:1]))
