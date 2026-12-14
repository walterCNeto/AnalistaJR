"""Comparação pareada, mando por clube, simulação dinâmica e pontos oficiais."""

import numpy as np
import pandas as pd
import pytest

from analistajr.modelos import comparacao, oficial, poisson, simulacao


def test_bootstrap_pareado_com_diferenca_conhecida():
    sorteio = np.random.default_rng(1)
    b = sorteio.uniform(0.5, 1.5, 1000)
    a = b + 0.1 + sorteio.normal(0, 0.05, 1000)  # a erra 0,1 a mais em cada jogo

    r = comparacao.bootstrap_pareado(a, b)
    dm = comparacao.diebold_mariano(a, b)

    assert r["diferenca"] == pytest.approx(0.1, abs=0.005)
    assert 0.09 < r["ic_inferior"] < r["diferenca"] < r["ic_superior"] < 0.11
    # pareado: o intervalo é bem mais estreito que a variação entre jogos
    assert r["ic_superior"] - r["ic_inferior"] < 0.01
    assert dm["estatistica"] > 10 and dm["p_valor"] < 0.001
    assert comparacao.bootstrap_pareado(a, b) == r  # semente fixa


def test_diebold_mariano_calculado_a_mao():
    # d = 1, 2, 3: média 2, variância (n) 2/3; 2 / sqrt(2/9) * sqrt(2/3) = 3,4641
    dm = comparacao.diebold_mariano(np.array([1.0, 2.0, 3.0]), np.zeros(3))
    assert dm["estatistica"] == pytest.approx(3.4641, abs=1e-4)
    assert comparacao.diebold_mariano(np.ones(5), np.ones(5)) == {"estatistica": 0.0, "p_valor": 1.0}


def test_perdas_por_jogo():
    p = np.array([[0.5, 0.3, 0.2]])
    assert comparacao.perda_log(p, np.array([0]))[0] == pytest.approx(-np.log(0.5))
    assert comparacao.perda_rps(p, np.array([0]))[0] == pytest.approx(0.145)


def test_mando_por_clube_recupera_desvios_simulados():
    """6 times e 18.000 jogos: tolerância de 0,07 nos desvios."""
    sorteio = np.random.default_rng(4)
    ataque = np.array([0.3, 0.2, 0.0, -0.1, -0.2, -0.2])
    desvio = np.array([0.35, -0.3, 0.15, -0.15, 0.0, -0.05])
    base_, mando, n = 0.1, 0.25, 18000
    casa = sorteio.integers(0, 6, n)
    fora = (casa + sorteio.integers(1, 6, n)) % 6
    gols_casa = sorteio.poisson(np.exp(base_ + ataque[casa] + mando + desvio[casa]))
    gols_fora = sorteio.poisson(np.exp(base_ + ataque[fora]))

    v = poisson.ajustar(
        casa, fora, gols_casa, gols_fora, np.ones(n), 6, penalidade=0, penalidade_mando=1.0
    )
    estimado = v[15:]

    assert len(v) == 3 + 3 * 6
    assert v[1] == pytest.approx(mando, abs=0.05)
    assert estimado == pytest.approx(desvio - desvio.mean(), abs=0.07)
    apertado = poisson.ajustar(
        casa, fora, gols_casa, gols_fora, np.ones(n), 6, penalidade_mando=1e6
    )[15:]
    assert np.abs(apertado).max() < 0.001  # penalização enorme volta ao mando único


def test_modelo_usa_o_mando_do_clube():
    modelo = poisson.Modelo(["A", "B"], 0.0, 0.2, 0.0, np.zeros(2), np.zeros(2),
                            desvio_mando=np.array([0.3, -0.3]))
    assert modelo.gols_esperados("A", "B")[0] == pytest.approx(np.exp(0.5))
    assert modelo.gols_esperados("B", "A")[0] == pytest.approx(np.exp(-0.1))
    assert modelo.mando_de("desconhecido") == 0.2


def test_dinamica_e_mais_larga_que_a_estatica():
    """4 times iguais, 10 turnos: com o Elo se mexendo, os pontos se espalham mais."""
    partidas = [(c, f) for _ in range(10) for c in range(4) for f in range(4) if c != f]
    inicial = np.zeros((4, 5))
    matriz = poisson.matriz_de_placares(1.3, 1.3, 0.0)
    estatica = simulacao.simular(inicial, [(c, f, matriz) for c, f in partidas], n=4000)
    gols = np.full((1, len(partidas)), 1.3)

    def dinamica(inclinacao):
        return simulacao.simular_dinamico(
            inicial, partidas, gols, gols, np.zeros(1), np.full(4, 1500.0),
            k=30, mando_elo=0, inclinacao=inclinacao, n=4000,
        )

    # Sem efeito do Elo, a dinâmica é a própria estática
    assert dinamica(0.0)["pontos_desvio"].mean() == pytest.approx(
        estatica["pontos_desvio"].mean(), rel=0.03
    )
    assert dinamica(2.0)["pontos_desvio"].mean() > 1.2 * estatica["pontos_desvio"].mean()


def test_incerteza_dos_parametros_tambem_alarga():
    partidas = [(0, 1), (1, 0)] * 20
    inicial = np.zeros((2, 5))
    fortes = np.tile([2.0, 0.8], 20)  # o time 0 é melhor nesta amostra
    lam = np.vstack([fortes, fortes[::-1]])  # e o time 1 na outra
    mu = np.vstack([2.8 - fortes, 2.8 - fortes[::-1]])
    r = simulacao.simular_dinamico(
        inicial, partidas, lam, mu, np.zeros(2), np.full(2, 1500.0), 0, 0, 0.0, n=4000
    )
    certa = simulacao.simular_dinamico(
        inicial, partidas, lam.mean(axis=0, keepdims=True), mu.mean(axis=0, keepdims=True),
        np.zeros(1), np.full(2, 1500.0), 0, 0, 0.0, n=4000,
    )
    assert r["pontos_desvio"].mean() > 1.5 * certa["pontos_desvio"].mean()


def test_placares_sorteados_seguem_a_matriz():
    n = 200_000
    casa, fora = simulacao.sortear_placares(
        np.full(n, 1.4), np.full(n, 1.1), np.full(n, -0.1), np.random.default_rng(0)
    )
    matriz = poisson.matriz_de_placares(1.4, 1.1, -0.1)
    for i, j in ((0, 0), (1, 0), (0, 1), (1, 1), (2, 1)):
        assert ((casa == i) & (fora == j)).mean() == pytest.approx(matriz[i, j], abs=0.003)


def _jogos():
    linhas = [("A", "B", 1, 0), ("B", "C", 2, 2), ("C", "A", 0, 3)]
    return pd.DataFrame(
        [
            {"temporada": 2024, "casa": c, "fora": f, "gols_casa": gc, "gols_fora": gf,
             "casa_nome": f"Clube {c}", "fora_nome": f"Clube {f}"}
            for c, f, gc, gf in linhas
        ]
    )


def test_punicao_inventada_aparece_e_vira_ajuste():
    tabela = {
        "A": {"pontos": 3, "jogos": 2},  # somou 6, perdeu 3 no tribunal
        "B": {"pontos": 1, "jogos": 2},
        "C": {"pontos": 1, "jogos": 3},  # jogo a mais na oficial: registra, não ajusta
    }
    ajustes, divergencias = oficial.comparar(_jogos(), 2024, tabela)

    assert ajustes == {"A": -3}
    assert [(d["time"], d["pontos_calculados"], d["pontos_oficiais"], d["aplicada"])
            for d in divergencias] == [("Clube A", 6, 3, True), ("Clube C", 1, 1, False)]
    real = simulacao.tabela_final(_jogos(), 2024, ajustes)
    assert real.set_index("time")["pontos"].to_dict() == {"A": 3, "B": 1, "C": 1}


def test_tabela_oficial_indisponivel_fica_de_fora(criar):
    from analistajr.collectors.football_data import FootballDataCollector
    from conftest import Resposta

    linha = {"team": {"id": 1, "name": "Clube A", "shortName": "A"}, "points": 3, "playedGames": 2}
    coletor, _ = criar(
        FootballDataCollector,
        {"standings": (Resposta(403), Resposta(corpo={"standings": [{"type": "TOTAL", "table": [linha]}]}))},
        chave="teste",
    )
    tabelas = oficial.buscar([2022, 2023], coletor=coletor)
    assert list(tabelas) == [2023]
    assert tabelas[2023][0] == {"clube_id": "1", "nomes": ["Clube A", "A"], "pontos": 3, "jogos": 2}
    assert oficial.identificar(tabelas[2023][0], {"1": "A"}, {}, {"A"}) == "A"
