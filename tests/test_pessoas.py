"""Aproveitamento de técnicos e jogos de árbitros, com contas feitas à mão."""

from datetime import date

import pandas as pd
import pytest

from analistajr import pessoas


def partida(fonte, dia, casa, fora, gols_casa, gols_fora, arbitro=None):
    return {
        "fonte": fonte,
        "data": date.fromisoformat(dia),
        "id_analistajr_casa": casa,
        "id_analistajr_fora": fora,
        "gols_casa": gols_casa,
        "gols_fora": gols_fora,
        "arbitro": arbitro,
    }


PARTIDAS = pd.DataFrame(
    [
        partida("football_data", "2026-03-01", "a", "b", 2, 0),
        # o mesmo jogo em outra fonte, um dia depois por causa do fuso
        partida("transfermarkt", "2026-03-02", "a", "b", 2, 0, "Raphael Claus"),
        partida("football_data", "2026-04-01", "b", "a", 1, 1),
        partida("football_data", "2026-05-01", "a", "b", 0, 3),
        partida("cartola", "2026-05-01", None, "b", 0, 0),
    ]
)


def mandato(pessoa, inicio=None, fim=None, funcao=None):
    return {
        "equipe_id": "Q1",
        "id_analistajr_equipe": "a",
        "pessoa": pessoa,
        "funcao": funcao,
        "inicio": inicio and date.fromisoformat(inicio),
        "fim": fim and date.fromisoformat(fim),
    }


def test_partidas_repetidas_viram_uma():
    jogos = pessoas.partidas_unicas(PARTIDAS)
    assert len(jogos) == 3
    # o árbitro vem da fonte que o informa
    assert jogos["arbitro"].dropna().tolist() == ["Raphael Claus"]


def test_aproveitamento_e_fim_presumido():
    mandatos = pd.DataFrame(
        [
            mandato("Novo", "2026-04-15"),
            mandato("Antigo", "2026-01-01"),  # sem fim: vai até a véspera do Novo
            mandato("Auxiliar", "2026-04-20", funcao="assistant coach"),
            mandato("Muito antigo", "2012-01-01", fim=None),
            mandato("Sem datas"),
        ]
    )
    saida = pessoas.aproveitamento(
        mandatos, pessoas.partidas_unicas(PARTIDAS), hoje=date(2026, 12, 13)
    ).set_index("pessoa")
    antigo = saida.loc["Antigo"]
    assert (antigo["jogos"], antigo["vitorias"], antigo["empates"], antigo["derrotas"]) == (2, 1, 1, 0)
    assert antigo["aproveitamento"] == pytest.approx(100 * 4 / 6)
    assert saida.loc["Novo", "jogos"] == 1
    assert saida.loc["Novo", "aproveitamento"] == 0
    assert saida.loc["Auxiliar", "jogos"] == 0
    assert saida.loc["Sem datas", "jogos"] == 0
    # termina antes do próximo (2026), então não soma nada de 2026
    assert saida.loc["Muito antigo", "jogos"] == 0


def test_jogos_apitados_pelo_nome():
    arbitros = pd.DataFrame({"nome": ["Ráphael Claus", "Outra Pessoa"]})
    saida = pessoas.jogos_apitados(arbitros, pessoas.partidas_unicas(PARTIDAS))
    assert saida["jogos"].tolist() == [1, 0]
