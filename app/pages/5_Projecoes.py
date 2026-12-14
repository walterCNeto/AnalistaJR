"""Projeções: quem ganha, tabela do futuro, se o modelo acerta e força dos times."""

import json

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import streamlit as st

from analistajr.collectors.base import ErroColeta
from analistajr.config import caminhos_padrao
from analistajr.consultas import legenda_coleta
from analistajr.graficos import formatar, grafico_de_calibragem, matriz_de_placares
from analistajr.modelos import base, elo, poisson, simulacao, treino, validacao

st.set_page_config(page_title="AnalistaJR · Projeções", page_icon="🔮", layout="wide")


def porcento(valor: float) -> str:
    return f"{100 * valor:.1f}%".replace(".", ",")


@st.cache_data(show_spinner="Lendo os jogos...")
def carregar_jogos(versao: float) -> pd.DataFrame:
    return base.carregar()[0]


@st.cache_data(show_spinner="Simulando 10.000 campeonatos...")
def simular(versao: float, temporada: int, rodada: int, meia_vida: float) -> pd.DataFrame:
    return simulacao.simular_temporada(carregar_jogos(versao), temporada, rodada, meia_vida)


st.title("🔮 Projeções do Brasileirão")
caminhos = caminhos_padrao()
try:
    modelo = treino.carregar(caminhos)
except ErroColeta as erro:
    st.info(str(erro))
    st.code(
        "python -m analistajr coletar historico\n"
        "python -m analistajr entidades\n"
        "python -m analistajr modelo treinar\n"
        "python -m analistajr modelo backtest"
    )
    st.stop()

times = modelo["times"]
em_ordem = sorted(times, key=lambda t: times[t]["nome"])


def nome(time: str) -> str:
    return times[time]["nome"]


st.caption(
    f"Treinado com {modelo['jogos']} jogos, o último em "
    f"{pd.Timestamp(modelo['ultimo_jogo']):%d/%m/%Y}. Projeção é chance, não certeza: "
    "30% quer dizer que, em 10 jogos parecidos, isso acontece umas 3 vezes."
)
jogo, tabela, acerta, forca = st.tabs(
    ["Quem ganha?", "Tabela do futuro", "O modelo acerta?", "Força dos times"]
)

with jogo:
    coluna1, coluna2 = st.columns(2)
    casa = coluna1.selectbox("Time da casa", em_ordem, format_func=nome, index=0)
    fora = coluna2.selectbox("Time visitante", em_ordem, format_func=nome, index=1)
    if casa == fora:
        st.warning("Escolha dois times diferentes.")
    else:
        matriz = treino.modelo_de_placares(modelo).matriz(casa, fora)
        chances = poisson.resultado_da_matriz(matriz)
        rotulos = (f"{nome(casa)} vence", "Empate", f"{nome(fora)} vence")
        for coluna, rotulo, chance in zip(st.columns(3), rotulos, chances):
            coluna.metric(rotulo, porcento(chance))
        diferenca = times[casa]["elo"] + modelo["elo"]["mando"] - times[fora]["elo"]
        outro = elo.probabilidades(modelo["elo"]["logistico"], np.array([diferenca]))[0]
        st.caption(
            "Esses números são do modelo de gols (Dixon-Coles). Uma segunda opinião, do Elo: "
            + ", ".join(f"{r}: {porcento(c)}" for r, c in zip(rotulos, outro)) + "."
        )

        st.subheader("Placares mais prováveis")
        melhores = np.dstack(np.unravel_index(np.argsort(matriz, axis=None)[::-1][:5], matriz.shape))[0]
        esquerda, direita = st.columns([1, 2])
        esquerda.dataframe(
            pd.DataFrame(
                [(f"{i} x {j}", porcento(matriz[i, j])) for i, j in melhores],
                columns=["Placar", "Chance"],
            ),
            hide_index=True,
        )
        figura = matriz_de_placares(matriz, nome(casa), nome(fora))
        direita.pyplot(figura, width="content")
        plt.close(figura)

with tabela:
    if not caminhos.banco.exists():
        st.info("Sem banco de dados.")
    else:
        versao = caminhos.banco.stat().st_mtime
        temporada = modelo["temporada"]
        jogos = carregar_jogos(versao)
        ultima = int(jogos.loc[jogos["temporada"] == temporada, "rodada"].max())
        rodada = st.slider(
            f"Campeonato de {temporada}: parar o tempo depois da rodada", 0, ultima, min(19, ultima)
        )
        st.write(
            "O computador finge que só conhece os jogos até essa rodada e joga o resto do "
            "campeonato 10.000 vezes."
        )
        previsao = simular(versao, temporada, rodada, modelo["meia_vida_simulacao"])
        mostrar = pd.DataFrame(
            {
                "Time": previsao["nome"],
                "Pontos na hora": previsao["pontos"],
                "Jogos": previsao["jogos"],
                "Campeão": previsao["titulo"].map(porcento),
                "Libertadores (G4)": previsao["g4"].map(porcento),
                "Libertadores (G6)": previsao["g6"].map(porcento),
                "Sul-Americana (7º a 12º)": previsao["sul_americana"].map(porcento),
                "Rebaixado": previsao["rebaixamento"].map(porcento),
                "Pontos no fim (média)": previsao["pontos_esperados"].map(lambda v: formatar(float(v))),
            }
        )
        st.dataframe(mostrar, hide_index=True, height=740)
        st.caption(
            "As vagas reais podem mudar quando o campeão de uma copa já está no G6. "
            "A força dos times fica parada na simulação, então surpresas são mais comuns "
            "do que os números mostram."
        )

with acerta:
    arquivo = caminhos.modelos / "backtest.json"
    if not arquivo.exists():
        st.info("Ainda não há prova do modelo. Rode:")
        st.code("python -m analistajr modelo backtest")
    else:
        resultado = json.loads(arquivo.read_text(encoding="utf-8"))
        st.write(
            f"Para testar, o modelo previu os jogos de {', '.join(map(str, resultado['temporadas']))} "
            "sem espiar o futuro. Ele é comparado com dois palpiteiros simples: um que sempre dá "
            "as mesmas chances (as médias do passado) e um que sempre diz que o time da casa vence."
        )
        total = [m for m in resultado["metricas"] if m["temporada"] == "todas"]
        st.dataframe(
            pd.DataFrame(
                {
                    "Quem palpitou": [validacao.MODELOS[m["modelo"]] for m in total],
                    "Log loss": [formatar(float(m["log_loss"])) for m in total],
                    "Brier": [formatar(float(m["brier"])) for m in total],
                    "RPS": [formatar(float(m["rps"])) for m in total],
                    "Acertou o resultado": [porcento(m["acerto"]) for m in total],
                }
            ),
            hide_index=True,
        )
        st.markdown(
            "- **Log loss:** o castigo por dar pouca chance ao que aconteceu (menor é melhor).\n"
            "- **Brier:** o quanto as três chances ficaram longe do que aconteceu (menor é melhor).\n"
            "- **RPS:** como o Brier, mas errar por pouco (prever vitória e dar empate) pesa menos "
            "(menor é melhor).\n"
            "- **Acertou o resultado:** quantas vezes o resultado mais provável foi o que aconteceu."
        )
        st.subheader("Quando ele diz 60%, acontece 60%?")
        figura = grafico_de_calibragem(
            {validacao.MODELOS[m]: pd.DataFrame(l) for m, l in resultado["calibragem"].items()}
        )
        st.pyplot(figura)
        plt.close(figura)
        st.caption(
            "Bolinha em cima da linha tracejada = o modelo disse a verdade. O risco vertical "
            "mostra a dúvida: quanto menos jogos, maior ele é."
        )

with forca:
    st.write(
        "O Elo é uma nota: quem vence ganha pontos, quem perde entrega pontos. Ganhar de um "
        "time forte ou por muitos gols vale mais. 1500 é a nota de partida."
    )
    ranking = sorted(times.values(), key=lambda t: t["elo"], reverse=True)
    st.dataframe(
        pd.DataFrame(
            {
                "Posição": range(1, len(ranking) + 1),
                "Time": [t["nome"] for t in ranking],
                "Elo": [round(t["elo"]) for t in ranking],
            }
        ),
        hide_index=True,
    )
    historico = pd.read_parquet(caminhos.modelos / "elo_historico.parquet")
    escolhido = st.selectbox("Ver a história de um time", em_ordem, format_func=nome)
    do_time = historico[historico["time"] == escolhido]
    st.line_chart(do_time, x="data", y="nota", x_label="Data", y_label="Elo")
    st.caption("Só entram jogos da Série A: períodos em outras divisões aparecem como um salto.")

legenda_coleta(["footballcsv", "openfootball", "football_data", "transfermarkt"])
