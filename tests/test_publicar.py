import hashlib
import json

import duckdb
import pytest
from amostras import rotas_cartola, rotas_football_data, rotas_openfootball, rotas_statsbomb

from analistajr import entidades, publicar
from analistajr.collectors import (
    CartolaCollector,
    FootballDataCollector,
    OpenFootballCollector,
    StatsBombCollector,
)


def test_limite_por_arquivo_e_total(tmp_path):
    (tmp_path / "a.parquet").write_bytes(b"x" * 600)
    (tmp_path / "b.parquet").write_bytes(b"x" * 500)
    assert publicar.conferir_limites(tmp_path, total_maximo=2000, arquivo_maximo=1000) == 1100
    with pytest.raises(publicar.ErroPublicacao, match="a.parquet tem .*máximo por arquivo"):
        publicar.conferir_limites(tmp_path, total_maximo=2000, arquivo_maximo=550)
    with pytest.raises(publicar.ErroPublicacao, match="0.001 MB .*maiores arquivos: a.parquet"):
        publicar.conferir_limites(tmp_path, total_maximo=1000, arquivo_maximo=1000)


def test_limites_pedidos():
    assert publicar.LIMITE_TOTAL == 100_000_000
    assert publicar.LIMITE_ARQUIVO == 50_000_000


@pytest.fixture
def cruzado(criar, caminhos):
    criar(StatsBombCollector, rotas_statsbomb())[0].coletar(43, 106)
    criar(FootballDataCollector, rotas_football_data(), chave="x")[0].coletar(("BSA",))
    criar(CartolaCollector, rotas_cartola())[0].coletar()
    criar(OpenFootballCollector, rotas_openfootball())[0].coletar("br.1", "2026")
    entidades.executar(caminhos)
    return caminhos


def test_publica_gold_com_manifesto(cruzado):
    manifesto = publicar.publicar(cruzado, avisar=lambda _: None)
    gold = cruzado.gold
    nomes = {a["arquivo"] for a in manifesto["arquivos"]}
    assert nomes == {f"{t}.parquet" for t in publicar.TABELAS}
    assert json.loads((gold / "manifesto.json").read_text(encoding="utf-8"))["fontes"]["statsbomb"]
    for arquivo in manifesto["arquivos"]:
        conteudo = (gold / arquivo["arquivo"]).read_bytes()
        assert len(conteudo) == arquivo["bytes"]
        assert hashlib.sha256(conteudo).hexdigest() == arquivo["sha256"]
    with duckdb.connect() as conexao:
        def um(sql):
            return conexao.execute(sql).fetchone()

        assert um(f"SELECT count(*) FROM '{gold.as_posix()}/eventos.parquet'")[0] == 6
        # A disputa de pênaltis (período 5) não entra nas somas
        assert um(f"SELECT sum(chutes) FROM '{gold.as_posix()}/eventos_jogador.parquet'")[0] == 1
        assert um(f"SELECT sum(gols) FROM '{gold.as_posix()}/cartola.parquet'")[0] == 2


def test_acima_do_limite_mantem_o_gold_anterior(cruzado):
    publicar.publicar(cruzado, avisar=lambda _: None)
    antes = (cruzado.gold / "manifesto.json").read_bytes()
    with pytest.raises(publicar.ErroPublicacao, match="grande demais"):
        publicar.publicar(cruzado, avisar=lambda _: None, total_maximo=10)
    assert (cruzado.gold / "manifesto.json").read_bytes() == antes
    assert not cruzado.gold.with_name("gold.tmp").exists()


def test_sem_banco_explica(caminhos):
    with pytest.raises(publicar.ErroPublicacao, match="Colete os dados"):
        publicar.publicar(caminhos)
