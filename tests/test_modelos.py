"""Elo, Dixon-Coles, simulação e métricas, com dados sintéticos e contas feitas à mão."""

import math

import numpy as np
import pandas as pd
import pytest

from analistajr.modelos import base, elo, poisson, simulacao, validacao


def jogos_de(linhas, temporada=2020):
    """linhas: (dia, casa, fora, gols_casa, gols_fora, rodada)."""
    return pd.DataFrame(
        [
            {
                "temporada": temporada, "data": pd.Timestamp(f"{temporada}-{dia}"), "rodada": rodada,
                "casa": casa, "fora": fora, "gols_casa": gc, "gols_fora": gf,
                "situacao": "encerrada", "casa_nome": casa, "fora_nome": fora,
            }
            for dia, casa, fora, gc, gf, rodada in linhas
        ]
    )


def test_elo_calculado_a_mao():
    # A x B, 3 a 0, K=20, mando=100: esperado = 1/(1+10^(-100/400)) = 0,640065
    # multiplicador de 3 gols = (11+3)/8 = 1,75; ganho = 20*1,75*(1-0,640065) = 12,5977
    motor = elo.Elo(20, 100)
    ganho = motor.atualizar("A", "B", 3, 0)
    assert ganho == pytest.approx(12.5977, abs=1e-4)
    assert motor.nota("A") == pytest.approx(1512.5977, abs=1e-4)
    assert motor.nota("B") == pytest.approx(1487.4023, abs=1e-4)


def test_elo_empate_e_promovido_herda_nota_de_quem_saiu():
    motor = elo.Elo(20, 0)
    motor.nova_temporada(2020, {"A", "B"})
    assert motor.atualizar("A", "B", 1, 1) == 0
    motor.atualizar("A", "B", 1, 0)
    motor.nova_temporada(2021, {"A", "C"})
    assert motor.nota("C") == pytest.approx(1490)


def test_elo_so_usa_o_passado():
    jogos = jogos_de([("01-01", "A", "B", 5, 0, 1), ("01-08", "A", "B", 0, 0, 2)])
    diferencas, _, _ = elo.percorrer(jogos, 20, 0)
    assert diferencas[0] == 0 and diferencas[1] > 0


def test_probabilidades_do_elo_somam_um_e_crescem_com_a_diferenca():
    p = elo.probabilidades([-1.0, 0.0, 2.0], np.array([-200.0, 200.0]))
    assert p.sum(axis=1) == pytest.approx([1, 1])
    assert p[1, 0] > p[0, 0] and (p > 0).all()


def test_dixon_coles_recupera_parametros_conhecidos():
    """8 times e 8.000 jogos: tolerância de 0,1 nas forças, 0,05 em base/mando, 0,04 em rho."""
    sorteio = np.random.default_rng(1)
    ataque = np.array([0.4, 0.3, 0.1, 0.0, 0.0, -0.1, -0.3, -0.4])
    defesa = np.array([0.2, -0.2, 0.3, 0.0, -0.1, 0.1, -0.3, 0.0])
    base_, mando, rho, n = 0.1, 0.3, -0.08, 8000
    casa = sorteio.integers(0, 8, n)
    fora = (casa + sorteio.integers(1, 8, n)) % 8
    gols = np.empty((n, 2))
    for c in range(8):
        for f in range(8):
            quais = np.flatnonzero((casa == c) & (fora == f))
            if not len(quais):
                continue
            m = poisson.matriz_de_placares(
                np.exp(base_ + ataque[c] - defesa[f] + mando), np.exp(base_ + ataque[f] - defesa[c]), rho
            )
            escolhidos = sorteio.choice(m.size, len(quais), p=m.ravel())
            gols[quais] = np.column_stack(np.divmod(escolhidos, m.shape[1]))

    v = poisson.ajustar(casa, fora, gols[:, 0], gols[:, 1], np.ones(n), 8, penalidade=0)

    assert v[0] == pytest.approx(base_, abs=0.05)
    assert v[1] == pytest.approx(mando, abs=0.05)
    assert v[2] == pytest.approx(rho, abs=0.04)
    assert v[3:11] == pytest.approx(ataque - ataque.mean(), abs=0.1)
    assert v[11:] == pytest.approx(defesa - defesa.mean(), abs=0.1)


def test_matriz_de_placares_corrige_os_placares_baixos():
    sem = poisson.matriz_de_placares(1.0, 1.0, 0.0)
    com = poisson.matriz_de_placares(1.0, 1.0, -0.1)
    assert sem.sum() == pytest.approx(1) and com.sum() == pytest.approx(1)
    assert sem[0, 0] == pytest.approx(math.exp(-2), abs=1e-6)
    assert com[0, 0] > sem[0, 0] and com[1, 0] < sem[1, 0]
    assert poisson.resultado_da_matriz(sem)[0] == pytest.approx(poisson.resultado_da_matriz(sem)[2])


def test_decaimento_temporal_da_mais_peso_ao_recente():
    antigas = [(f"01-{d:02d}", "A", "B", 3, 0, d) for d in range(1, 11)]
    novas = [(f"11-{d:02d}", "A", "B", 0, 3, d + 10) for d in range(1, 11)]
    jogos = jogos_de(antigas + novas)
    modelo = poisson.Treinador(jogos, meia_vida=30).modelo(pd.Timestamp("2020-12-01"), 2020)
    casa, fora = modelo.gols_esperados("A", "B")
    assert fora > casa


def _placar(gc, gf):
    m = np.zeros((4, 4))
    m[gc, gf] = 1
    return m


def test_simulacao_deterministica():
    # A já venceu B por 1 a 0. Faltam B 3x0 C e C 0x1 A: A 6 pts, B 3, C 0
    inicial = simulacao.campanha(jogos_de([("01-01", "A", "B", 1, 0, 1)]), ["A", "B", "C"])
    r = simulacao.simular(inicial, [(1, 2, _placar(3, 0)), (2, 0, _placar(0, 1))], n=50)
    assert r["pontos_esperados"].tolist() == [6, 3, 0]
    assert r["titulo"].tolist() == [1, 0, 0]
    assert r["posicao_media"].tolist() == [1, 2, 3]


def test_desempate_por_vitorias_antes_do_saldo():
    pontos = np.array([[3.0, 3.0]])
    posicoes = simulacao.classificar(
        pontos, np.array([[1.0, 0.0]]), np.array([[1.0, 9.0]]), np.array([[5.0, 0.0]]), np.zeros((1, 2))
    )
    assert posicoes.tolist() == [[1, 2]]


def test_simulacao_repete_com_a_mesma_semente():
    m = poisson.matriz_de_placares(1.4, 1.1, -0.05)
    inicial = np.zeros((2, 5))
    a = simulacao.simular(inicial, [(0, 1, m), (1, 0, m)], n=500)
    b = simulacao.simular(inicial, [(0, 1, m), (1, 0, m)], n=500)
    pd.testing.assert_frame_equal(a, b)


def test_metricas_calculadas_a_mao():
    p = np.array([[0.5, 0.3, 0.2], [0.2, 0.3, 0.5]])
    y = np.array([0, 1])  # mandante venceu; empate
    assert validacao.log_loss(p, y) == pytest.approx(-(math.log(0.5) + math.log(0.3)) / 2)
    # (0,25+0,09+0,04) = 0,38 e (0,04+0,49+0,25) = 0,78
    assert validacao.brier(p, y) == pytest.approx(0.58)
    # jogo 1: acumulados (-0,5; -0,2) -> 0,145; jogo 2: (0,2; -0,5) -> 0,145
    assert validacao.rps(p, y) == pytest.approx(0.145)


def test_intervalo_de_wilson_e_calibragem():
    baixo, alto = validacao.intervalo_de_wilson(5, 10)
    assert (baixo, alto) == pytest.approx((0.2366, 0.7634), abs=1e-4)
    tabela = validacao.calibragem(np.array([[0.65, 0.25, 0.10]] * 4), np.array([0, 0, 0, 1]))
    assert tabela["observado"].tolist() == [0.0, 0.25, 0.75]
    assert tabela["n"].tolist() == [4, 4, 4]


def test_base_junta_as_fontes_sem_repetir():
    linha = dict(temporada=2025, casa="A", fora="B", situacao="encerrada")
    linhas = pd.DataFrame(
        [
            dict(linha, fonte="openfootball", data="2025-03-30", rodada=1, gols_casa=2, gols_fora=1),
            dict(linha, fonte="transfermarkt", data="2025-03-29", rodada=1, gols_casa=2, gols_fora=1),
            dict(linha, fonte="football_data", data="2025-03-29", rodada=None, gols_casa=None,
                 gols_fora=None, situacao="agendada"),
        ]
    )
    jogos = base.juntar(linhas)
    assert len(jogos) == 1
    assert jogos.loc[0, ["fonte", "gols_casa", "rodada", "situacao"]].tolist() == [
        "transfermarkt", 2.0, 1, "encerrada"
    ]


def test_corte_da_rodada_e_jogo_adiado():
    jogos = jogos_de(
        [("04-04", "A", "B", 1, 0, 1), ("04-05", "C", "D", 1, 0, 1), ("06-10", "E", "F", 1, 0, 1)]
    )
    assert base.cortes(jogos).dt.strftime("%m-%d").tolist() == ["04-04", "04-04", "06-10"]
    assert base.fim_da_rodada(jogos, 2020, 1) == pd.Timestamp("2020-04-05")


def test_rodada_partida_em_dois_blocos_tem_fim():
    jogos = jogos_de([("04-01", "A", "B", 1, 0, 1), ("04-21", "C", "D", 1, 0, 1)])
    assert base.fim_da_rodada(jogos, 2020, 1) == pd.Timestamp("2020-04-01")


def test_simulacao_por_temporada_grava_e_retoma(caminhos):
    linhas = [("01-01", "A", "B", 1, 0, 1), ("01-08", "B", "A", 2, 2, 2)]
    jogos = pd.concat([jogos_de(linhas, t) for t in (2018, 2019, 2020)], ignore_index=True)
    pasta = caminhos.modelos / "parciais"
    avisos = []

    def rodar():
        previsor = validacao.Previsor(jogos, meias_vidas=(365,))
        return validacao.simulacao_da_temporada(
            previsor, 2020, {}, False, rodadas=(1,), n=100, amostras=3,
            parciais=pasta, avisar=avisos.append,
        )

    primeira, segunda = rodar(), rodar()

    assert len(list(pasta.glob("*.parquet"))) == 1
    assert "já calculada" in avisos[-1]
    pd.testing.assert_frame_equal(primeira, segunda)


def test_backtest_completo_em_liga_sintetica(caminhos):
    """4 temporadas de 6 times: confere que tudo roda e que o relatório sai."""
    sorteio = np.random.default_rng(3)
    forca = dict(zip("ABCDEF", [0.6, 0.3, 0.1, -0.1, -0.3, -0.6]))
    partes = []
    for temporada in range(2018, 2022):
        linhas, dia = [], pd.Timestamp(f"{temporada}-02-01")
        pares = [(c, f) for c in forca for f in forca if c != f]
        for n, i in enumerate(sorteio.permutation(len(pares))):
            c, f = pares[i]
            data = dia + pd.Timedelta(days=7 * (n // 3))
            linhas.append(
                (data.strftime("%m-%d"), c, f, sorteio.poisson(1.4 * math.exp(forca[c] - forca[f] / 2)),
                 sorteio.poisson(1.0 * math.exp(forca[f] - forca[c] / 2)), n // 3 + 1)
            )
        partes.append(jogos_de(linhas, temporada))
    jogos = pd.concat(partes, ignore_index=True)

    resultado = validacao.executar(
        jogos, temporadas=[2020, 2021], meias_vidas=(365,), penalidades_mando=(10.0,),
        temporadas_simulacao=[2020, 2021], n_simulacoes=200, amostras=5, avisar=lambda _: None,
    )

    assert {m["modelo"] for m in resultado["metricas"]} == set(validacao.MODELOS)
    assert all(m["log_loss"] is None for m in resultado["metricas"] if m["modelo"] == "mandante")
    assert len(resultado["comparacoes"]) == 6
    assert {r["versao"] for r in resultado["validacao_simulacao"]["resumo"]} == {"estatica", "dinamica"}
    assert resultado["simulacao"]["temporada"] == 2021
    fontes = pd.DataFrame({"jogos": [30]}, index=[2021])
    destino = validacao.salvar(resultado, fontes, caminhos)
    texto = destino.read_text(encoding="utf-8")
    assert "## Métricas" in texto and "## Simulação: estática × dinâmica" in texto
    assert (caminhos.modelos / "backtest.json").exists()
