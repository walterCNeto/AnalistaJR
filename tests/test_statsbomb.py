import pyarrow.parquet as pq
import pytest
from amostras import rotas_statsbomb
from conftest import Resposta

from analistajr.collectors import ErroColeta, StatsBombCollector


def test_coleta_salva_bruto_e_bronze(criar, caminhos):
    coletor, _ = criar(StatsBombCollector, rotas_statsbomb())
    assert coletor.coletar(43, 106) == {"partidas": 1, "clubes": 2, "jogadores": 2, "eventos": 6, "escalacoes": 2}
    assert (caminhos.raw / "statsbomb" / "eventos_7.json").exists()

    base = caminhos.bronze / "statsbomb"
    partida = pq.read_table(base / "partidas" / "43_106.parquet").to_pylist()[0]
    assert (partida["gols_casa"], partida["gols_fora"]) == (1, 1)
    assert (partida["penaltis_casa"], partida["penaltis_fora"]) == (0, 1)

    eventos = pq.read_table(base / "eventos" / "7.parquet").to_pylist()
    assert [e["tipo"] for e in eventos[:4]] == ["Passe", "Passe", "Passe", "Chute"]
    assert [e["passe_certo"] for e in eventos[:3]] == [True, False, None]
    assert eventos[3]["resultado"] == "Gol"
    assert eventos[3]["xg"] == 0.25


def test_competicao_inexistente(criar):
    coletor, _ = criar(StatsBombCollector, {"matches/1/2.json": Resposta(404)})
    with pytest.raises(ErroColeta, match="não tem a competição"):
        coletor.coletar(1, 2)
