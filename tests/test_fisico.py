"""Métricas físicas conferidas com contas feitas à mão (10 quadros por segundo)."""

import numpy as np
import pandas as pd
import pytest

from analistajr import fisico


def montar(xs, ys=None, tempos=None, detectado=None, jogador="a"):
    n = len(xs)
    tempos = np.arange(n) / 10 if tempos is None else np.asarray(tempos, float)
    return pd.DataFrame(
        {
            "frame": np.arange(n),
            "periodo": 1,
            "tempo_s": tempos,
            "jogador_id": jogador,
            "x": np.asarray(xs, float),
            "y": np.full(n, 10.0) if ys is None else np.asarray(ys, float),
            "detectado": [None] * n if detectado is None else detectado,
        }
    )


def elenco(*jogadores):
    return pd.DataFrame(
        [
            {
                "fonte": "teste",
                "partida_id": "1",
                "jogador_id": j,
                "jogador": j.upper(),
                "clube_id": "c",
                "clube": "Clube",
                "lado": "casa",
                "camisa": 10,
                "posicao": None,
                "titular": True,
            }
            for j in jogadores
        ]
    )


def medir(quadros):
    resumo, mapa = fisico.calcular(quadros, elenco(*quadros["jogador_id"].unique()))
    return resumo[0], mapa


def corrida(velocidade, intervalos, parado=30):
    """Parado, corre em linha reta por `intervalos` décimos de segundo, para."""
    passos = [0.0] * parado + [velocidade / 10] * intervalos + [0.0] * parado
    return 10 + np.concatenate(([0.0], np.cumsum(passos)))


def test_velocidade_constante():
    # 5 m/s durante 10 s = 50 m a 18 km/h
    linha, _ = medir(montar(10 + 0.5 * np.arange(101)))
    assert linha["distancia_km"] == pytest.approx(0.050)
    assert linha["vel_max_kmh"] == pytest.approx(18.0)
    assert linha["minutos"] == pytest.approx(10 / 60)
    assert (linha["sprints"], linha["distancia_alta_km"]) == (0, 0)


def test_sprint_e_alta_intensidade():
    # 3 s a 7,5 m/s (27 km/h). A média de 7 amostras deixa 24 intervalos a 7,5 m/s
    # (acima de 25,2) e um de cada lado a 6/7 de 7,5 m/s (acima de 19,8, abaixo de 25,2)
    linha, _ = medir(montar(corrida(7.5, 30)))
    assert linha["distancia_km"] == pytest.approx(0.0225)
    assert linha["sprints"] == 1
    assert linha["distancia_sprint_km"] == pytest.approx(24 * 0.75 / 1000)
    assert linha["distancia_alta_km"] == pytest.approx((24 + 2 * 6 / 7) * 0.75 / 1000)
    assert linha["vel_max_kmh"] == pytest.approx(27.0)


def test_pico_curto_nao_e_sprint():
    # 1,2 s de corrida: só 0,6 s acima de 25,2 km/h, menos que 1 s
    linha, _ = medir(montar(corrida(7.5, 12)))
    assert linha["sprints"] == 0
    assert linha["distancia_sprint_km"] == pytest.approx(6 * 0.75 / 1000)


def test_salto_impossivel_e_descartado():
    linha, _ = medir(montar([10.0] * 20 + [30.0] * 20))  # 20 m em 0,1 s
    assert linha["distancia_km"] == pytest.approx(0)
    assert linha["vel_max_kmh"] == pytest.approx(0)


def test_buraco_curto_soma_distancia_mas_nao_sprint():
    # Some por 6 s e reaparece 48 m adiante (8 m/s): conta só na distância total
    # (parado antes e depois para a média móvel não encostar nas pontas)
    xs = [10.0] * 11 + [58.0] * 11
    tempos = np.concatenate((np.arange(11) / 10, 7 + np.arange(11) / 10))
    linha, _ = medir(montar(xs, tempos=tempos))
    assert linha["distancia_km"] == pytest.approx(0.048)
    assert (linha["sprints"], linha["distancia_sprint_km"], linha["vel_max_kmh"]) == (0, 0, 0)


def test_saida_longa_nao_conta():
    linha, _ = medir(montar([10.0, 10.0, 90.0, 90.0], tempos=[0, 0.1, 300.0, 300.1]))
    assert linha["distancia_km"] == 0
    assert linha["minutos"] == pytest.approx(0.2 / 60)


def test_velocidade_maxima_ignora_posicao_estimada():
    linha, _ = medir(montar(corrida(7.5, 30), detectado=[False] * 91))
    assert linha["vel_max_kmh"] == 0
    assert linha["sprints"] == 1  # as outras métricas continuam contando
    assert linha["pct_estimado"] == pytest.approx(100)


def test_mapa_de_calor():
    # Células de 5 m x 4,857 m: três amostras na primeira, uma na última
    grade = fisico.grade_de_calor([2, 2, 2, 103], [2, 2, 2, 66])
    assert grade.shape == (14, 21)
    assert grade[0, 0] == 0.75
    assert grade[13, 20] == 0.25
    assert grade.sum() == 1


def test_mapa_e_posicao_media():
    linha, mapa = medir(montar([2, 3], ys=[2, 4]))
    assert (linha["x_medio"], linha["y_medio"]) == (2.5, 3.0)
    assert [(c["coluna"], c["linha"], c["proporcao"]) for c in mapa] == [(0, 0, 1.0)]


def test_times_atacam_da_esquerda_para_a_direita():
    # O goleiro (mais longe do meio) está à direita: o time é girado 180 graus
    quadros = pd.concat(
        [montar([100, 100], ys=[30, 30], jogador="gol"), montar([60, 60], jogador="meia")]
    )
    giro = fisico.orientar(quadros, elenco("gol", "meia")).groupby("jogador_id")[["x", "y"]].mean()
    assert giro.loc["gol"].tolist() == [5, 38]
    assert giro.loc["meia"].tolist() == [45, 58]
