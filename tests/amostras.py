"""Respostas pequenas no mesmo formato das fontes de verdade."""


def _evento(numero, tipo, time_id, periodo=1, **extra):
    return {
        "id": f"ev{numero}",
        "index": numero,
        "period": periodo,
        "minute": 1,
        "second": numero,
        "type": {"id": 0, "name": tipo},
        "team": {"id": time_id, "name": "Brasil" if time_id == 1 else "França"},
        "player": {"id": 10 * time_id, "name": f"Jogador {time_id}"},
        "location": [60.0, 40.0],
        **extra,
    }


def rotas_statsbomb():
    partida = {
        "match_id": 7,
        "match_date": "2022-12-18",
        "competition": {"competition_id": 43, "competition_name": "FIFA World Cup"},
        "season": {"season_id": 106, "season_name": "2022"},
        "home_team": {"home_team_id": 1, "home_team_name": "Brasil", "country": {"name": "Brazil"}},
        "away_team": {"away_team_id": 2, "away_team_name": "França", "country": {"name": "France"}},
        "home_score": 1,
        "away_score": 1,
        "competition_stage": {"name": "Final"},
        "referee": {"name": "Juiz Teste"},
    }
    passe = {"end_location": [70.0, 30.0]}
    eventos = [
        _evento(1, "Pass", 1, **{"pass": passe}),
        _evento(2, "Pass", 1, **{"pass": {**passe, "outcome": {"name": "Incomplete"}}}),
        _evento(3, "Pass", 2, **{"pass": {**passe, "outcome": {"name": "Unknown"}}}),
        _evento(4, "Shot", 1, shot={"statsbomb_xg": 0.25, "outcome": {"name": "Goal"}}),
        _evento(5, "Shot", 2, periodo=5, shot={"outcome": {"name": "Goal"}}),
        _evento(6, "Shot", 1, periodo=5, shot={"outcome": {"name": "Saved"}}),
    ]
    escalacoes = [
        {
            "team_id": time_id,
            "lineup": [
                {
                    "player_id": 10 * time_id,
                    "player_name": f"Jogador Nome Completo {time_id}",
                    "player_nickname": f"Jogador {time_id}",
                    "country": {"name": "Brazil"},
                    "positions": [{"position": "Center Forward"}],
                }
            ],
        }
        for time_id in (1, 2)
    ]
    return {
        "matches/43/106.json": [partida],
        "events/7.json": eventos,
        "lineups/7.json": escalacoes,
    }


def rotas_football_data():
    jogo = {
        "id": 100,
        "utcDate": "2026-05-10T00:30:00Z",
        "status": "FINISHED",
        "matchday": 3,
        "stage": "REGULAR_SEASON",
        "group": None,
        "season": {"startDate": "2026-01-28"},
        "homeTeam": {"id": 1, "name": "Flamengo"},
        "awayTeam": {"id": 2, "name": "Palmeiras"},
        "score": {"duration": "REGULAR", "fullTime": {"home": 2, "away": 1}},
        "referees": [{"name": "Juiz Teste"}],
    }
    time_ = {
        "id": 1,
        "name": "CR Flamengo",
        "shortName": "Flamengo",
        "tla": "FLA",
        "area": {"name": "Brazil"},
        "squad": [{"id": 9, "name": "Atacante", "position": "Offence"}],
    }
    return {
        "BSA/matches": {"competition": {"name": "Campeonato Brasileiro Série A"}, "matches": [jogo]},
        "BSA/teams": {"teams": [time_]},
    }


def rotas_cartola(status_mercado=1, rodada_atual=3):
    clube = {"abreviacao": "FLA", "slug": "flamengo", "nome_fantasia": "FLA"}
    posicoes = {"5": {"id": 5, "nome": "Atacante"}}

    def rodada(numero):
        return {
            "rodada": numero,
            "clubes": {"262": {**clube, "nome_fantasia": "Flamengo"}},
            "atletas": {
                "11": {
                    "apelido": "Artilheiro",
                    "clube_id": 262,
                    "posicao_id": 5,
                    "pontuacao": 8.5,
                    "entrou_em_campo": True,
                    "scout": {"G": 1, "FS": 2},
                }
            },
        }

    return {
        "mercado/status": {
            "temporada": 2026,
            "rodada_atual": rodada_atual,
            "status_mercado": status_mercado,
            "game_over": False,
        },
        "atletas/mercado": {
            "clubes": {"262": clube},
            "posicoes": posicoes,
            "atletas": [
                {
                    "atleta_id": 11,
                    "nome": "Fulano Artilheiro",
                    "apelido": "Artilheiro",
                    "clube_id": 262,
                    "posicao_id": 5,
                    "preco_num": 12.5,
                    "media_num": 6.1,
                }
            ],
        },
        "pontuados/1": rodada(1),
        "pontuados/2": rodada(2),
        "pontuados/3": rodada(3),
    }


def rotas_openfootball():
    jogos = [
        {"round": "Matchday 1", "date": "2026-03-01", "team1": "A", "team2": "B", "score": [0, 0]},
        {
            "round": "Final",
            "date": "2026-03-08",
            "team1": "B",
            "team2": "C",
            "score": {"ft": [2, 2], "et": [3, 3], "p": [4, 2]},
        },
        {"round": "Matchday 2", "date": "2026-03-15", "team1": "C", "team2": "A"},
    ]
    return {"2026/br.1.json": {"name": "Brasileirão 2026", "matches": jogos}}
