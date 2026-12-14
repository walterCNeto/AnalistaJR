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
from analistajr.modelos import base, escolhas, oficial, treino, validacao

st.set_page_config(page_title="AnalistaJR · Projeções", page_icon="🔮", layout="wide")


NOMES_DOS_MODELOS = {"elo": "Elo", "dixon_coles": "modelo de gols (Dixon-Coles)",
                     "ensemble": "média de Elo e Dixon-Coles"}


def frase_da_diferenca(c: dict) -> str:
    """O intervalo de confiança da diferença entre dois modelos, em uma frase."""
    a, b = validacao.MODELOS[c["a"]], validacao.MODELOS[c["b"]]
    faixa = " e ".join(f"{v:+.4f}".replace(".", ",") for v in (c["ic_inferior"], c["ic_superior"]))
    if c["ic_inferior"] <= 0 <= c["ic_superior"]:
        conclusao = "empate técnico: não dá para dizer qual é melhor"
    else:
        conclusao = f"{a if c['diferenca'] < 0 else b} errou menos, e não parece ser só sorte"
    return (
        f"**{a}** contra **{b}**: {conclusao} (a diferença de log loss fica entre {faixa}, "
        "com 95% de confiança)."
    )


def porcento(valor: float) -> str:
    return f"{100 * valor:.1f}%".replace(".", ",")


@st.cache_data(show_spinner="Lendo os jogos...")
def carregar_jogos(versao: float) -> pd.DataFrame:
    return base.carregar()[0]


@st.cache_data(show_spinner="Simulando 10.000 campeonatos...")
def simular(versao: float, temporada: int, rodada: int, resumo: dict) -> pd.DataFrame:
    return treino.simular_tabela(
        carregar_jogos(versao), resumo, temporada, rodada, oficial.ajustes_salvos(temporada)
    )


st.title("🔮 Projeções do Brasileirão")
caminhos = caminhos_padrao()
try:
    modelo = treino.carregar(caminhos)
    if "elo_simulacao" not in modelo:
        raise ErroColeta("O modelo foi treinado por uma versão antiga. Treine de novo.")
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
        opinioes = treino.probabilidades_padrao(modelo, casa, fora)
        chances = opinioes["padrao"]
        rotulos = (f"{nome(casa)} vence", "Empate", f"{nome(fora)} vence")
        for coluna, rotulo, chance in zip(st.columns(3), rotulos, chances):
            coluna.metric(rotulo, porcento(chance))
        outras = [
            f"{NOMES_DOS_MODELOS[m]}: " + " / ".join(porcento(c) for c in opinioes[m])
            for m in NOMES_DOS_MODELOS
            if m != escolhas.MODELO_PADRAO
        ]
        st.caption(
            f"Números de cima: {NOMES_DOS_MODELOS[escolhas.MODELO_PADRAO]}, o que errou menos no "
            f"teste. Outras opiniões (casa / empate / visitante) — {'; '.join(outras)}. "
            "Os placares abaixo vêm do modelo de gols."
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
        previsao = simular(versao, temporada, rodada, modelo)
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
            + (
                "Em cada campeonato sorteado, quem ganha vai ficando mais forte e o computador "
                "também admite que pode ter medido mal os times."
                if escolhas.SIMULACAO_PADRAO == "dinamica"
                else "A força dos times fica parada na simulação, então surpresas são mais "
                "comuns do que os números mostram."
            )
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
                    "Log loss": [
                        "—" if m["log_loss"] is None else formatar(float(m["log_loss"]))
                        for m in total
                    ],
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
        st.caption("Quem sempre diz “a casa vence” não tem log loss: seria um castigo infinito.")
        comparacoes = [c for c in resultado.get("comparacoes", []) if c["metrica"] == "log_loss"]
        if comparacoes:
            st.subheader("A diferença entre eles é de verdade?")
            for c in comparacoes[:2]:
                st.markdown("- " + frase_da_diferenca(c))
        st.subheader("Quando ele diz 60%, acontece 60%?")
        figura = grafico_de_calibragem(
            {
                validacao.MODELOS[m]: pd.DataFrame(l)
                for m, l in resultado["calibragem"].items()
                if m != ("dixon_coles" if escolhas.MANDO_POR_CLUBE else "dixon_coles_clube")
            }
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
