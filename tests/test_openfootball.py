import pyarrow.parquet as pq
import pytest
from amostras import rotas_openfootball

from analistajr.collectors import ErroColeta, OpenFootballCollector


def test_coleta(criar, caminhos):
    coletor, _ = criar(OpenFootballCollector, rotas_openfootball())
    assert coletor.coletar("br.1", "2026") == {"partidas": 3, "clubes": 3}

    arquivo = caminhos.bronze / "openfootball" / "partidas" / "br.1_2026.parquet"
    zero_a_zero, final, futura = pq.read_table(arquivo).to_pylist()
    assert (zero_a_zero["gols_casa"], zero_a_zero["gols_fora"]) == (0, 0)
    assert (final["gols_casa"], final["penaltis_casa"]) == (3, 4)
    assert futura["gols_casa"] is None
    assert futura["situacao"] == "sem placar"


@pytest.mark.parametrize("competicao, temporada", [("../x", "2026"), ("br.1", "../..")])
def test_recusa_nomes_estranhos(criar, competicao, temporada):
    coletor, sessao = criar(OpenFootballCollector, {})
    with pytest.raises(ErroColeta):
        coletor.coletar(competicao, temporada)
    assert sessao.chamadas == []
