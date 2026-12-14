import duckdb
from amostras import rotas_cartola, rotas_football_data, rotas_openfootball, rotas_statsbomb

from analistajr import warehouse
from analistajr.collectors import (
    CartolaCollector,
    FootballDataCollector,
    OpenFootballCollector,
    StatsBombCollector,
)


def test_sem_dados_cria_views_vazias(caminhos):
    assert warehouse.construir(caminhos) == dict.fromkeys(warehouse.VIEWS, 0)


def test_junta_as_quatro_fontes(criar, caminhos):
    criar(StatsBombCollector, rotas_statsbomb())[0].coletar(43, 106)
    criar(FootballDataCollector, rotas_football_data(), chave="x")[0].coletar(("BSA",))
    criar(CartolaCollector, rotas_cartola())[0].coletar()
    criar(OpenFootballCollector, rotas_openfootball())[0].coletar("br.1", "2026")

    contagens = warehouse.construir(caminhos)
    assert contagens == {
        "dim_clube": 7,
        "dim_jogador": 4,
        "fato_partida": 5,
        "fato_evento": 6,
        "fato_scout_cartola": 2,
        "fato_tracking_resumo": 0,
        "fato_mapa_calor": 0,
    }
    # Rodar de novo não duplica nada
    criar(StatsBombCollector, rotas_statsbomb())[0].coletar(43, 106)
    assert warehouse.construir(caminhos) == contagens

    with duckdb.connect(str(caminhos.banco), read_only=True) as conexao:
        gols = conexao.execute("SELECT sum(gols) FROM fato_scout_cartola").fetchone()[0]
    assert gols == 2
