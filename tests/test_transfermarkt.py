"""CSVs minúsculos com as mesmas colunas do transfermarkt-datasets."""

import json
from datetime import date

import duckdb
import pyarrow.parquet as pq

from analistajr import warehouse
from analistajr import mercado
from analistajr.collectors.transfermarkt import TransfermarktCollector
from analistajr.esquemas import ESQUEMAS

CSVS = {
    "players": [
        "player_id,first_name,last_name,name,last_season,current_club_id,country_of_birth,"
        "country_of_citizenship,date_of_birth,sub_position,position,foot,height_in_cm,"
        "contract_expiration_date,agent_name,current_club_domestic_competition_id,"
        "current_club_name,market_value_in_eur,highest_market_value_in_eur",
        "1,João,Silva,João Silva,2025,100,Brazil,Brazil,2000-05-01 00:00:00,Centre-Forward,"
        "Attack,right,180,2027-12-31 00:00:00,Agente Um,BRA1,Clube Um,5000000,9000000",
        "2,,Zé,Zé,2025,200,Brazil,Brazil,1999-01-01 00:00:00,,Defender,,,,,BRA1,Clube Dois,,",
    ],
    "clubs": [
        "club_id,name,domestic_competition_id,last_season,stadium_name",
        "100,Clube Um,BRA1,2025,Estádio Um",
        "200,Clube Dois,BRA1,2025,Estádio Dois",
    ],
    "competitions": [
        "competition_id,name,sub_type,type,country_name,confederation",
        "BRA1,campeonato-brasileiro-serie-a,first_tier,domestic_league,Brazil,amerika",
    ],
    "national_teams": [
        "national_team_id,name,country_name,confederation,fifa_ranking,total_market_value",
        "3439,Brazil,Brazil,CONMEBOL,6,900000000",
    ],
    "player_valuations": [
        "player_id,date,market_value_in_eur,current_club_name,current_club_id,"
        "player_club_domestic_competition_id",
        "1,2026-01-10,4000000,Clube Um,100,BRA1",
        "1,2026-06-10,5000000,Clube Um,100,BRA1",
    ],
    "transfers": [
        "player_id,transfer_date,transfer_season,from_club_id,to_club_id,from_club_name,"
        "to_club_name,transfer_fee,market_value_in_eur,player_name",
        "1,2025-01-05,24/25,200,100,Clube Dois,Clube Um,1500000.000,2000000.000,João Silva",
    ],
    "games": [
        "game_id,competition_id,season,round,date,home_club_id,away_club_id,home_club_goals,"
        "away_club_goals,stadium,attendance,referee,home_club_name,away_club_name",
        "9,BRA1,2025,Final,2026-03-01,100,200,4,3,Estádio Um,1000,Juiz Teste,Clube Um,Clube Dois",
    ],
    "game_events": [
        "game_event_id,date,game_id,minute,type,club_id,player_id,description",
        'a,2026-03-01,9,10,Goals,100,1,", Penalty"',
        'b,2026-03-01,9,-1,Shootout,100,1,", Scored"',
        'c,2026-03-01,9,-1,Shootout,100,1,", Scored"',
        'd,2026-03-01,9,-1,Shootout,200,2,", Scored"',
        'e,2026-03-01,9,-1,Shootout,200,2,", Missed"',
    ],
    "appearances": [
        "appearance_id,game_id,player_id,player_club_id,date,competition_id,yellow_cards,"
        "red_cards,goals,assists,minutes_played",
        "9_1,9,1,100,2026-03-01,BRA1,0,0,1,0,90",
    ],
    "game_lineups": [
        "game_lineups_id,date,game_id,player_id,club_id,player_name,type",
        "x,2026-03-01,9,1,100,João Silva,starting_lineup",
    ],
}


def montar_csvs(caminhos, sem=()):
    pasta = caminhos.manual / "transfermarkt"
    pasta.mkdir(parents=True)
    for nome, linhas in CSVS.items():
        if nome not in sem:
            (pasta / f"{nome}.csv").write_text("\n".join(linhas) + "\n", encoding="utf-8")


def ler(caminhos, tabela, arquivo="snapshot"):
    destino = caminhos.bronze / "transfermarkt" / tabela / f"{arquivo}.parquet"
    return pq.ParquetFile(destino).read().to_pylist()


def test_sem_pasta_avisa_e_nao_usa_rede(criar, capsys):
    coletor, sessao = criar(TransfermarktCollector, {})
    assert coletor.coletar() == {}
    assert "não existe" in capsys.readouterr().out
    assert sessao.chamadas == []


def test_converte_os_csvs(criar, caminhos, capsys):
    montar_csvs(caminhos)
    coletor, sessao = criar(TransfermarktCollector, {})
    total = coletor.coletar()
    assert total["jogadores"] == 2
    assert total["clubes"] == 3  # dois clubes e uma seleção
    assert total["game_events"] == 5
    assert total["game_lineups"] == 1
    assert sessao.chamadas == []
    assert "Brasileirão Série A (BRA1): coberto" in capsys.readouterr().out

    jogador = ler(caminhos, "jogadores_mercado")[0]
    assert jogador["empresario"] == "Agente Um"
    assert jogador["data_nascimento"] == date(2000, 5, 1)
    assert jogador["valor_mercado_eur"] == 5000000
    partida = ler(caminhos, "partidas")[0]
    # 4 x 3 com 2 x 1 nos pênaltis embutidos vira 2 x 2 (2 x 1)
    assert (partida["gols_casa"], partida["gols_fora"]) == (2, 2)
    assert (partida["penaltis_casa"], partida["penaltis_fora"]) == (2, 1)
    cobertura = json.loads((caminhos.bronze / "transfermarkt" / "cobertura.json").read_bytes())
    assert cobertura["brasileirao_coberto"] is True

    # Os Parquet têm exatamente as colunas declaradas
    for tabela in ("jogadores_mercado", "clubes_mercado", "selecoes", "competicoes",
                   "valores_mercado", "transferencias", "partidas", "aparicoes", "jogadores"):
        arquivo = caminhos.bronze / "transfermarkt" / tabela / "snapshot.parquet"
        assert pq.read_schema(arquivo).names == [
            n for n in ESQUEMAS[tabela].names if n in pq.read_schema(arquivo).names
        ], tabela

    contagens = warehouse.construir(caminhos)
    assert contagens["dim_jogador"] == 2
    assert contagens["fato_transferencia"] == 1
    assert contagens["fato_valor_mercado"] == 2
    with duckdb.connect(str(caminhos.banco), read_only=True) as conexao:
        referencia = conexao.execute(
            "SELECT max(referencia) FROM coleta WHERE fonte = 'transfermarkt'"
        ).fetchone()[0]
    assert referencia == date.today()


def test_csv_faltando_e_sem_coluna_de_empresario(criar, caminhos, capsys):
    montar_csvs(caminhos, sem=("appearances", "players"))
    pasta = caminhos.manual / "transfermarkt"
    (pasta / "players.csv").write_text(
        "\n".join(l.replace(",agent_name", ",outra").replace(",Agente Um", ",x") for l in CSVS["players"]),
        encoding="utf-8",
    )
    total = criar(TransfermarktCollector, {})[0].coletar()
    assert "aparicoes" not in total
    assert "appearances.csv" in capsys.readouterr().out
    assert ler(caminhos, "jogadores_mercado")[0]["empresario"] is None


def test_transferencia_depois_do_retrato_fica_fora_dos_totais(criar, caminhos):
    montar_csvs(caminhos)
    arquivo = caminhos.manual / "transfermarkt" / "transfers.csv"
    arquivo.write_text(
        arquivo.read_text(encoding="utf-8")
        + "1,2099-12-31,99/00,100,200,Clube Um,Clube Dois,9000000.000,2000000.000,João Silva\n",
        encoding="utf-8",
    )
    coletor, _ = criar(TransfermarktCollector, {})
    coletor.coletar()
    warehouse.construir(caminhos)
    with duckdb.connect(str(caminhos.banco), read_only=True) as conexao:
        assert conexao.execute(
            "SELECT anunciada FROM fato_transferencia ORDER BY data"
        ).fetchall() == [(False,), (True,)]
        assert conexao.execute(mercado.TOTAL_TRANSFERENCIAS_BRASILEIRAS).fetchone() == (1,)
        maiores = conexao.execute(mercado.TRANSFERENCIAS_BRASILEIRAS, [2000]).fetchall()
    assert [linha[4] for linha in maiores] == [1500000]
