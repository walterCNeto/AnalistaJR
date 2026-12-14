import pyarrow.parquet as pq
import pytest
from amostras import rotas_cartola
from conftest import Resposta

from analistajr.collectors import CartolaCollector, ErroColeta


def test_coleta_rodadas_encerradas(criar, caminhos):
    coletor, sessao = criar(CartolaCollector, rotas_cartola(rodada_atual=3))
    assert coletor.coletar() == {"clubes": 1, "jogadores": 1, "scouts": 2}
    assert not any(c["url"].endswith("pontuados/3") for c in sessao.chamadas)

    base = caminhos.bronze / "cartola"
    scout = pq.read_table(base / "scouts" / "2026_01.parquet").to_pylist()[0]
    assert (scout["gols"], scout["faltas_sofridas"], scout["assistencias"]) == (1, 2, 0)
    assert scout["posicao"] == "Atacante"
    assert pq.read_table(base / "clubes" / "2026.parquet").to_pylist()[0]["nome"] == "Flamengo"
    jogador = pq.read_table(base / "jogadores" / "2026.parquet").to_pylist()[0]
    assert jogador["preco_cartoletas"] == 12.5


def test_rodada_em_andamento_nao_vira_cache_definitivo(criar, caminhos):
    coletor, _ = criar(CartolaCollector, rotas_cartola(status_mercado=2, rodada_atual=3))
    coletor.coletar(rodada=3)
    assert (caminhos.raw / "cartola" / "pontuados_2026_03_parcial.json").exists()
    assert not (caminhos.raw / "cartola" / "pontuados_2026_03.json").exists()


def test_rodada_sem_pontuacao_204(criar):
    rotas = rotas_cartola(rodada_atual=3)
    rotas["pontuados/2"] = Resposta(204)
    coletor, _ = criar(CartolaCollector, rotas)
    assert coletor.coletar()["scouts"] == 1


def test_temporada_antiga_nao_existe(criar):
    coletor, _ = criar(CartolaCollector, rotas_cartola())
    with pytest.raises(ErroColeta, match="temporada atual"):
        coletor.coletar(temporada=2019)
