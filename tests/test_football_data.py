from datetime import date

import pyarrow.parquet as pq
import pytest
from amostras import rotas_football_data

from analistajr.collectors import ErroColeta, FootballDataCollector
from analistajr.collectors import football_data


def test_coleta(criar, caminhos):
    coletor, sessao = criar(FootballDataCollector, rotas_football_data(), chave="chave-de-teste")
    assert coletor.coletar(("BSA",), 2026) == {"partidas": 1, "clubes": 1, "jogadores": 1}
    assert sessao.chamadas[0]["headers"] == {"X-Auth-Token": "chave-de-teste"}
    assert sessao.chamadas[0]["params"] == {"season": 2026}

    arquivo = caminhos.bronze / "football_data" / "partidas" / "BSA_2026.parquet"
    partida = pq.read_table(arquivo).to_pylist()[0]
    assert partida["data"] == date(2026, 5, 9)  # 00h30 UTC ainda é dia 9 no Brasil
    assert partida["situacao"] == "encerrada"
    assert (partida["gols_casa"], partida["gols_fora"]) == (2, 1)


def test_penaltis_nao_entram_no_placar():
    score = {
        "duration": "PENALTY_SHOOTOUT",
        "fullTime": {"home": 7, "away": 5},
        "penalties": {"home": 4, "away": 2},
    }
    assert football_data.placar(score) == (3, 3, 4, 2)


def test_sem_chave_explica_o_que_fazer(criar, monkeypatch):
    monkeypatch.setattr(football_data, "chave_football_data", lambda: None)
    coletor, sessao = criar(FootballDataCollector, {})
    with pytest.raises(ErroColeta, match="FOOTBALL_DATA_KEY"):
        coletor.coletar()
    assert sessao.chamadas == []
