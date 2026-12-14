"""Uma partida da StatsBomb: placar, escalações, passes, chutes e xG."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

import comum  # noqa: E402
from analistajr.consultas import consultar, legenda_coleta  # noqa: E402
from analistajr.graficos import (  # noqa: E402
    formatar,
    linha_do_tempo_xg,
    mapa_de_chutes,
    mapa_de_passes,
    rede_de_passes,
)

comum.iniciar("Jogo", "🏟️")
partidas = consultar(
    "SELECT * FROM partidas WHERE fonte = 'statsbomb' ORDER BY data DESC, partida_id"
)
if partidas.empty:
    comum.sem_dados()
    st.stop()
por_id = partidas.set_index("partida_id")


def nome_do_jogo(i: str) -> str:
    p = por_id.loc[i]
    return f"{comum.dia(p['data'])} · {p['casa']} {int(p['gols_casa'])} x {int(p['gols_fora'])} {p['fora']}"


partida_id = st.selectbox("Partida", list(por_id.index), format_func=nome_do_jogo)
partida = por_id.loc[partida_id]
times = [partida["casa"], partida["fora"]]

st.header(f"{times[0]} {int(partida['gols_casa'])} x {int(partida['gols_fora'])} {times[1]}")
if not comum.vazio(partida["penaltis_casa"]):
    st.subheader(f"Pênaltis: {int(partida['penaltis_casa'])} x {int(partida['penaltis_fora'])}")
st.caption(
    f"{partida['competicao']} {partida['temporada']} · {comum.texto(partida['fase'])} · "
    f"{comum.dia(partida['data'])} · Estádio: {comum.texto(partida['estadio'])} · "
    f"Árbitro: {comum.texto(partida['arbitro'])}"
)

eventos = consultar(
    "SELECT * FROM eventos WHERE partida_id = ? AND periodo < 5 ORDER BY indice", [partida_id]
)
chutes = eventos[eventos["tipo"] == "Chute"]

st.subheader("Gols esperados (xG) ao longo do jogo")
um, dois = st.columns(2)
for coluna, time in zip((um, dois), times):
    coluna.metric(f"xG {time}", formatar(float(chutes.loc[chutes["clube"] == time, "xg"].sum())))
comum.mostrar(linha_do_tempo_xg(chutes, times))
st.caption(
    "xG é a chance de cada chute virar gol. A linha sobe a cada chute; a bolinha marca um gol "
    "de chute (gol contra não aparece)."
)

st.subheader("Escalações")
escalacoes = consultar("SELECT * FROM escalacoes WHERE partida_id = ?", [partida_id])
for aba, time in zip(st.tabs(times), times):
    with aba:
        do_time = escalacoes[escalacoes["clube"] == time].sort_values(
            ["titular", "camisa"], ascending=[False, True]
        )
        if do_time.empty:
            comum.sem_dados()
            continue
        saida = pd.DataFrame({
            "Nº": do_time["camisa"],
            "Jogador": do_time["jogador"],
            "Começou?": do_time["titular"].map(lambda t: "titular" if t == True else "banco"),  # noqa: E712
            "Posição": do_time["posicao"].map(comum.texto),
        })
        comum.tabela(saida, ["Nº", "Jogador", "Começou?"], f"colunas_escalacao_{time}")

st.subheader("Passes e chutes")
time = st.radio("Time", times, horizontal=True)
do_time = eventos[eventos["clube"] == time]
passes = do_time[(do_time["tipo"] == "Passe") & do_time["passe_certo"].notna()]
mapa, rede, finalizacoes = st.tabs(["Mapa de passes", "Rede de passes", "Chutes"])
with mapa:
    jogadores = ["Time todo", *sorted(passes["jogador"].dropna().unique())]
    jogador = st.selectbox("Jogador", jogadores)
    escolhidos = passes if jogador == "Time todo" else passes[passes["jogador"] == jogador]
    certos = int(escolhidos["passe_certo"].sum())
    um, dois, tres = st.columns(3)
    um.metric("Passes certos", certos)
    dois.metric("Passes errados", len(escolhidos) - certos)
    tres.metric("Acerto (%)", formatar(100 * certos / len(escolhidos)) if len(escolhidos) else "—")
    comum.mostrar(mapa_de_passes(escolhidos))
    st.caption("Azul: certo. Laranja: errado. O time ataca de baixo para cima.")
with rede:
    # Só até a primeira substituição, quando os mesmos jogadores estavam em campo
    troca = do_time.loc[do_time["tipo"] == "Substituição", "indice"].min()
    antes = passes if pd.isna(troca) else passes[passes["indice"] < troca]
    comum.mostrar(rede_de_passes(antes[antes["passe_certo"] == True]))  # noqa: E712
    st.caption(
        "Cada bolinha é a posição média de quem passou (maior = mais passes); linha mais grossa = "
        "dupla que mais trocou passes (3 ou mais). Vale até a primeira substituição do time, que "
        "ataca da esquerda para a direita."
    )
with finalizacoes:
    do_chute = chutes[chutes["clube"] == time]
    if do_chute.empty:
        st.caption("Nenhum chute.")
    else:
        comum.mostrar(mapa_de_chutes(do_chute))
        st.caption("Bolinha maior = chance melhor de gol (xG). Estrela = gol.")

comum.credito_statsbomb()
legenda_coleta(["statsbomb"])
