"""Tela inicial: escolha uma partida e veja o mapa de passes."""

import duckdb
import matplotlib.pyplot as plt
import streamlit as st

from analistajr.config import caminhos_padrao
from analistajr.consultas import legenda_coleta
from analistajr.graficos import formatar, mapa_de_passes

st.set_page_config(page_title="AnalistaJR", page_icon="⚽", layout="centered")


def consultar(sql: str, parametros: list | None = None):
    # Abre e fecha a cada consulta para não travar o banco durante uma coleta
    with duckdb.connect(str(caminhos_padrao().banco), read_only=True) as conexao:
        return conexao.execute(sql, parametros or []).df()


def parar_sem_dados():
    st.info("Ainda não há partidas. Rode no terminal:")
    st.code("python -m analistajr coletar statsbomb --competicao 43 --temporada 106")
    st.stop()


st.title("⚽ AnalistaJR")
st.subheader("Mapa de passes")

if not caminhos_padrao().banco.exists():
    parar_sem_dados()

partidas = consultar(
    """
    SELECT * FROM fato_partida
    WHERE fonte = 'statsbomb'
    ORDER BY competicao, temporada, data, partida_id
    """
)
if partidas.empty:
    parar_sem_dados()

nomes = {
    p.partida_id: (
        f"{p.data:%d/%m/%Y} · {p.clube_casa} {int(p.gols_casa)} x "
        f"{int(p.gols_fora)} {p.clube_fora} ({p.competicao} {p.temporada})"
    )
    for p in partidas.itertuples()
}
partida_id = st.selectbox("Partida", list(nomes), format_func=nomes.get)
partida = partidas[partidas["partida_id"] == partida_id].iloc[0]
time_escolhido = st.radio(
    "Time", [partida["clube_casa"], partida["clube_fora"]], horizontal=True
)

# Período 5 é a disputa de pênaltis; passe_certo vazio = resultado desconhecido
passes = consultar(
    """
    SELECT e.x, e.y, e.x_fim, e.y_fim, e.passe_certo,
           coalesce(j.apelido, e.jogador) AS jogador
    FROM fato_evento e
    LEFT JOIN dim_jogador j ON j.fonte = e.fonte AND j.jogador_id = e.jogador_id
    WHERE e.fonte = 'statsbomb' AND e.partida_id = ? AND e.clube = ?
      AND e.tipo = 'Passe' AND e.passe_certo IS NOT NULL AND e.periodo < 5
    """,
    [partida_id, time_escolhido],
)

jogadores = ["Time todo"] + sorted(passes["jogador"].dropna().unique())
jogador = st.selectbox("Jogador", jogadores)
if jogador != "Time todo":
    passes = passes[passes["jogador"] == jogador]

total = len(passes)
certos = int(passes["passe_certo"].sum())
coluna1, coluna2 = st.columns(2)
coluna1.metric("Passes certos", certos)
coluna2.metric("Passes errados", total - certos)
st.metric("Acerto (%)", formatar(100 * certos / total) if total else "sem passes")

figura = mapa_de_passes(passes)
st.pyplot(figura)
plt.close(figura)

st.caption(
    "O time escolhido ataca de baixo para cima. "
    "Fonte dos dados: **StatsBomb** (StatsBomb Open Data)."
)
legenda_coleta(["statsbomb"])
