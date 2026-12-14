"""Cruzamento entre fontes, só com dados inventados."""

import csv

import duckdb
import pytest

from analistajr import entidades
from analistajr.collectors.base import salvar_parquet


def clube(fonte, id_, nome, pais="Brazil", tipo="clube", tm_id=None):
    return {"fonte": fonte, "id": id_, "nome": nome, "pais": pais, "tipo": tipo, "tm_id": tm_id}


def grupo_de(grupos, fonte, id_):
    return next(g for g in grupos if g.membros.get(fonte, {}).get("id") == id_)


@pytest.mark.parametrize(
    "nome",
    ["Atlético-MG", "Atlético Mineiro", "Clube Atlético Mineiro", "CA Mineiro", "Atletico Mineiro SAF"],
)
def test_grafias_do_atletico_mineiro(nome):
    assert entidades.normalizar_clube(nome) == "atletico mineiro"


def test_acentos_e_sufixos():
    assert entidades.normalizar_clube("São Paulo FC") == entidades.normalizar_clube("Sao Paulo")
    assert entidades.normalizar_clube("EC Vitória") == "vitoria"
    assert entidades.normalizar_clube("Athlético-PR") == entidades.normalizar_clube("CA Paranaense")
    assert entidades.normalizar_clube("Atlético-MG") != entidades.normalizar_clube("Atlético-GO")
    assert entidades.normalizar_clube("Red Bull Bragantino") == "bragantino"


def test_cruza_o_atletico_entre_quatro_fontes():
    grupos = entidades.cruzar_clubes(
        [
            clube("transfermarkt", "330", "Clube Atlético Mineiro"),
            clube("cartola", "282", "Atlético-MG", "Brasil"),
            clube("football_data", "1766", "CA Mineiro"),
            clube("openfootball", "CA Mineiro", "CA Mineiro", None),
            clube("transfermarkt", "679", "Clube Atlético Paranaense"),
            clube("cartola", "293", "Athlético-PR", "Brasil"),
        ]
    )
    assert len(grupos) == 2
    assert len(grupo_de(grupos, "cartola", "282").membros) == 4


def test_homonimos_de_paises_diferentes_e_selecoes():
    grupos = entidades.cruzar_clubes(
        [
            clube("transfermarkt", "1", "Barcelona", "Spain"),
            clube("cartola", "2", "Barcelona", "Ecuador"),
            clube("transfermarkt", "3", "Niger", "Niger", "selecao"),
            clube("statsbomb", "4", "Nigeria", "Nigeria", "selecao"),
            clube("statsbomb", "5", "Barcelona", "Spain", "selecao"),
        ]
    )
    assert len(grupos) == 5


def test_id_do_transfermarkt_vence_o_nome():
    grupos = entidades.cruzar_clubes(
        [
            clube("transfermarkt", "537", "S. A. F. Botafogo"),
            clube("wikidata", "Q80958", "Botafogo de Futebol e Regatas", tm_id="537"),
            clube("wikidata", "Q2332493", "Botafogo Futebol Clube", tm_id="9030"),
            clube("football_data", "1770", "Botafogo FR"),
        ]
    )
    assert len(grupos) == 2
    assert set(grupo_de(grupos, "football_data", "1770").membros) == {
        "transfermarkt",
        "wikidata",
        "football_data",
    }


def test_arquivo_manual_fecha_o_que_falta(caminhos):
    registros = [
        clube("transfermarkt", "978", "Club de Regatas Vasco da Gama"),
        clube("cartola", "267", "Vasco"),
    ]
    assert len(entidades.cruzar_clubes([dict(r) for r in registros])) == 2
    caminhos.mapeamentos.mkdir(parents=True)
    with (caminhos.mapeamentos / "clubes_manual.csv").open("w", encoding="utf-8", newline="") as f:
        escritor = csv.writer(f)
        escritor.writerow(["fonte", "clube_id", "nome", "nome_canonico"])
        escritor.writerow(["transfermarkt", "978", "", "Vasco"])
        escritor.writerow(["cartola", "", "Vasco", "Vasco"])
    grupos = entidades.cruzar_clubes(registros, entidades.ler_manual(caminhos))
    assert len(grupos) == 1
    assert grupos[0].membros["cartola"]["metodo"] == "manual"


def jogador(fonte, id_, nome, nascimento=None, nacionalidade="Brazil", clubes=(), apelido=None):
    return {
        "fonte": fonte,
        "id": id_,
        "nomes": [nome, apelido],
        "nascimento": nascimento,
        "nacionalidade": nacionalidade,
        "clubes": set(clubes),
    }


def test_homonimos_com_nascimentos_diferentes_nao_se_juntam():
    ano = [("c1", 2026)]
    grupos = entidades.cruzar_jogadores(
        [
            jogador("transfermarkt", "1", "João Silva", "2000-01-01", clubes=ano),
            jogador("transfermarkt", "2", "João Silva", "1995-06-30", clubes=ano),
            jogador("football_data", "10", "Joao Silva", "1995-06-30", clubes=ano),
            jogador("football_data", "11", "João Silva", "2003-03-03", clubes=ano),
        ]
    )
    assert grupo_de(grupos, "football_data", "10").membros["transfermarkt"]["id"] == "2"
    assert set(grupo_de(grupos, "football_data", "11").membros) == {"football_data"}
    assert len(grupos) == 3


def test_sem_nascimento_exige_mesmo_clube_e_ano():
    grupos = entidades.cruzar_jogadores(
        [
            jogador("transfermarkt", "1", "Yuri Alberto", "2001-03-18", clubes=[("cor", 2026)]),
            jogador("cartola", "20", "Yuri Alberto Monteiro da Silva", clubes=[("cor", 2026)]),
            jogador("statsbomb", "30", "Yuri Alberto", clubes=[("cor", 2022)]),
            jogador("skillcorner", "40", "Yuri Alberto", clubes=[("fla", 2026)]),
        ]
    )
    assert set(grupo_de(grupos, "cartola", "20").membros) == {"transfermarkt", "cartola"}
    assert set(grupo_de(grupos, "statsbomb", "30").membros) == {"statsbomb"}
    assert set(grupo_de(grupos, "skillcorner", "40").membros) == {"skillcorner"}


def test_primeiro_nome_sozinho_e_empate_nao_cruzam():
    ano = [("c1", 2026)]
    grupos = entidades.cruzar_jogadores(
        [
            jogador("transfermarkt", "1", "Gabriel Menino", "2000-01-01", clubes=ano),
            jogador("transfermarkt", "2", "Pedro", "1997-06-20", clubes=ano),
            jogador("transfermarkt", "3", "Pedro", "2004-01-01", clubes=ano),
            jogador("cartola", "20", "Gabriel", clubes=ano),
            jogador("cartola", "21", "Pedro", clubes=ano),
        ]
    )
    assert set(grupo_de(grupos, "cartola", "20").membros) == {"cartola"}
    assert set(grupo_de(grupos, "cartola", "21").membros) == {"cartola"}


def test_executar_grava_mapas_e_expoe_id_nas_views(caminhos):
    for fonte, id_, nome in (
        ("football_data", "1766", "CA Mineiro"),
        ("cartola", "282", "Atlético-MG"),
    ):
        salvar_parquet(
            caminhos, fonte, "clubes", [{"fonte": fonte, "clube_id": id_, "nome": nome}], "2026"
        )
    salvar_parquet(
        caminhos,
        "football_data",
        "jogadores",
        [{"fonte": "football_data", "jogador_id": "9", "nome": "Hulk",
          "data_nascimento": "1986-07-25", "clube_id": "1766"}],
        "BSA_2026",
    )
    salvar_parquet(
        caminhos,
        "cartola",
        "jogadores",
        [{"fonte": "cartola", "jogador_id": "5", "nome": "Givanildo Vieira de Sousa",
          "apelido": "Hulk", "clube_id": "282"}],
        "2026",
    )
    relatorio = entidades.executar(caminhos)
    assert relatorio["clubes"][0]["taxa"] == 1.0
    assert relatorio["jogadores"][0]["taxa"] == 1.0
    with duckdb.connect(str(caminhos.banco), read_only=True) as conexao:
        clubes = conexao.execute("SELECT DISTINCT id_analistajr, count(*) FROM dim_clube GROUP BY 1").fetchall()
        jogadores = conexao.execute("SELECT DISTINCT id_analistajr FROM dim_jogador").fetchall()
        originais = conexao.execute("SELECT clube_id FROM dim_clube ORDER BY 1").fetchall()
    assert [n for _, n in clubes] == [2]
    assert len(jogadores) == 1
    assert originais == [("1766",), ("282",)]
    assert (caminhos.mapeamentos / "pendentes_clubes.csv").exists()
