"""Os três coletores, com arquivos minúsculos gerados aqui e lidos pelo kloppy.

Em todos, o jogador de teste está a 10,5 m da linha de fundo esquerda e a 54,4 m
da lateral de baixo (20% da largura a partir de cima).
"""

import json

import pyarrow.parquet as pq
import pytest
from conftest import Resposta

from analistajr import fisico, warehouse
from analistajr.collectors.metrica import MetricaCollector
from analistajr.collectors.pff import PFFCollector
from analistajr.collectors.skillcorner import SkillCornerCollector


def bruta(texto: str) -> Resposta:
    resposta = Resposta()
    resposta.content = texto.encode()
    return resposta


def primeiro_quadro(caminhos, fonte, partida, jogador_id):
    arquivo = fisico.arquivo_quadros(caminhos, fonte, partida)
    linhas = pq.ParquetFile(arquivo).read().to_pylist()
    return next(l for l in linhas if l["jogador_id"] == jogador_id)


def conferir_posicao(linha):
    assert linha["x"] == pytest.approx(10.5)
    assert linha["y"] == pytest.approx(54.4)


def rotas_skillcorner():
    jogadores = [
        {
            "id": numero,
            "team_id": time,
            "trackable_object": numero + 100,
            "number": numero,
            "first_name": "Nome",
            "last_name": str(numero),
            "short_name": f"N. {numero}",
            "start_time": "00:00:00",
            "player_role": {"id": 0},
        }
        for numero, time in ((1, 10), (2, 20))
    ]
    partida = {
        "id": 99,
        "home_team": {"id": 10, "name": "Casa"},
        "away_team": {"id": 20, "name": "Fora"},
        "home_team_score": 2,
        "away_team_score": 1,
        "date_time": "2025-01-31T09:00:00Z",
        "players": jogadores,
        "referees": [],
        "ball": {"trackable_object": 55},
        # Campo de 104 m: a conversão tem de levar para 105
        "pitch_length": 104,
        "pitch_width": 68,
    }
    quadros = [
        {
            "frame": i,
            "timestamp": f"00:00:0{i / 10:.2f}",
            "period": 1,
            "ball_data": {"x": 0, "y": 0, "z": 0},
            "possession": {"group": None},
            "player_data": [
                {"x": -41.6, "y": 20.4, "player_id": 1, "is_detected": True},
                {"x": 41.6, "y": -20.4, "player_id": 2, "is_detected": False},
            ],
        }
        for i in range(5)
    ]
    return {
        "matches.json": [{"id": 99}],
        "99_match.json": partida,
        "99_tracking_extrapolated.jsonl": bruta("\n".join(map(json.dumps, quadros))),
        "99_dynamic_events.csv": bruta("event_id,event_type\n1,passing\n"),
    }


def test_skillcorner(criar, caminhos):
    coletor, sessao = criar(SkillCornerCollector, rotas_skillcorner())
    assert coletor.coletar() == {"partidas": 1, "jogadores": 2, "posições (jogador x instante)": 10}
    conferir_posicao(primeiro_quadro(caminhos, "skillcorner", "99", "1"))
    assert primeiro_quadro(caminhos, "skillcorner", "99", "2")["detectado"] is False
    lfs = [c["url"] for c in sessao.chamadas if c["url"].endswith(".jsonl")]
    assert lfs[0].startswith("https://media.githubusercontent.com/")

    contagens = warehouse.construir(caminhos)
    assert contagens["fato_tracking_resumo"] == 2
    assert contagens["fato_mapa_calor"] == 2
    assert contagens["fato_partida"] == 1
    # Segunda coleta usa o cache
    coletor.coletar()
    assert len(sessao.chamadas) == 4


def csv_metrica(time, camisa, x, y):
    linhas = [f",,,{time},,,", f",,,{camisa},,,", "Period,Frame,Time [s],Player,,Ball,"]
    linhas += [f"1,{i},{i / 25},{x},{y},0.5,0.5" for i in range(1, 11)]
    return bruta("\n".join(linhas) + "\n")


def test_metrica_csv(criar, caminhos):
    rotas = {
        "Sample_Game_1_RawTrackingData_Home_Team.csv": csv_metrica("Home", 11, 0.1, 0.2),
        "Sample_Game_1_RawTrackingData_Away_Team.csv": csv_metrica("Away", 25, 0.9, 0.8),
    }
    coletor, _ = criar(MetricaCollector, rotas)
    # 10 quadros a 25 por segundo, pela metade = 5 por jogador
    assert coletor.coletar("jogo1")["posições (jogador x instante)"] == 10
    conferir_posicao(primeiro_quadro(caminhos, "metrica", "jogo1", "jogo1_home_11"))


def test_pff_sem_pasta_avisa_e_segue(criar, capsys):
    coletor, sessao = criar(PFFCollector, {})
    assert coletor.coletar() == {}
    assert "não existe" in capsys.readouterr().out
    assert sessao.chamadas == []


def montar_pacote_pff(pasta):
    meta = [
        {
            "id": "500",
            "date": "2022-12-18T15:00:00",
            "fps": 29.97,
            "week": 7,
            "homeTeam": {"id": "1", "name": "Casa"},
            "awayTeam": {"id": "2", "name": "Fora"},
            "stadium": {"name": "Estádio", "pitches": [{"length": 105, "width": 68}]},
        }
    ]
    elenco = [
        {
            "team": {"id": time},
            "player": {"id": jogador, "nickname": f"Jogador {jogador}"},
            "shirtNumber": "9",
            "positionGroupType": "GK",
        }
        for time, jogador in (("1", "71"), ("2", "72"))
    ]
    quadros = [
        {
            "frameNum": i,
            "period": 1,
            "periodElapsedTime": i / 29.97,
            "ballsSmoothed": None,
            "game_event": None,
            "homePlayersSmoothed": [{"jerseyNum": "9", "x": -42.0, "y": 20.4}],
            "awayPlayersSmoothed": [{"jerseyNum": "9", "x": 42.0, "y": -20.4}],
            "homePlayers": [{"jerseyNum": "9", "visibility": "VISIBLE"}],
            "awayPlayers": [{"jerseyNum": "9", "visibility": "ESTIMATED"}],
        }
        for i in range(9)
    ]
    for nome, conteudo in (
        ("Metadata/500.json", json.dumps(meta)),
        ("Rosters/500.json", json.dumps(elenco)),
        ("Tracking Data/500.jsonl", "\n".join(map(json.dumps, quadros))),
    ):
        arquivo = pasta / nome
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(conteudo, encoding="utf-8")


def test_pff(criar, caminhos):
    montar_pacote_pff(caminhos.manual / "pff")
    coletor, sessao = criar(PFFCollector, {})
    # 9 quadros, um a cada três = 3 por jogador
    assert coletor.coletar() == {"partidas": 1, "jogadores": 2, "posições (jogador x instante)": 6}
    conferir_posicao(primeiro_quadro(caminhos, "pff", "500", "71"))
    assert primeiro_quadro(caminhos, "pff", "500", "72")["detectado"] is False
    assert sessao.chamadas == []
    assert coletor.coletar() == {}  # já convertido
