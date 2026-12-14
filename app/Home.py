"""Início: busca única e destaques."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st  # noqa: E402

import comum  # noqa: E402
from analistajr.consultas import buscar, consultar, legenda_coleta  # noqa: E402

comum.iniciar("AnalistaJR", "⚽")
st.write("Dados abertos de futebol para estudar jogadores, times e partidas.")

termo = st.text_input(
    "Buscar jogador, clube, seleção, técnico ou árbitro",
    placeholder="Ex.: Neymar, Flamengo, Brasil",
)
if termo.strip():
    achados = buscar(termo, tuple(comum.TIPOS), 12)
    if achados.empty:
        st.warning("Nada encontrado. Tente só uma parte do nome.")
    for linha in achados.itertuples():
        rotulo = f"{comum.TIPOS[linha.tipo][0]} · {linha.nome}"
        if linha.detalhe:
            rotulo += f" ({linha.detalhe})"
        if st.button(rotulo, key=f"ir_{linha.tipo}_{linha.id}", width="stretch"):
            comum.ir_para(linha.tipo, linha.id)

st.subheader("Times mais fortes do Brasileirão (Elo)")
modelo = consultar("SELECT conteudo FROM modelos WHERE nome = 'modelo'")
if modelo.empty:
    comum.sem_dados()
else:
    times = json.loads(modelo["conteudo"][0])["times"].values()
    for posicao, time in enumerate(sorted(times, key=lambda t: -t["elo"])[:5], start=1):
        st.markdown(f"{posicao}. **{time['nome']}** — {round(time['elo'])}")
    st.caption("Elo é uma nota de força: quem vence ganha pontos. 1500 é a nota de partida.")


def jogo(linha) -> str:
    placar = "x" if comum.vazio(linha.gols_casa) else f"{int(linha.gols_casa)} x {int(linha.gols_fora)}"
    return f"- {comum.dia(linha.data)} · **{linha.casa}** {placar} **{linha.fora}** · {linha.competicao}"


st.subheader("Próximos jogos")
proximos = consultar(
    "SELECT * FROM resultados WHERE gols_casa IS NULL AND data >= current_date ORDER BY data LIMIT 5"
)
if proximos.empty:
    st.caption("Não há jogos marcados nos dados publicados.")
else:
    st.markdown("\n".join(jogo(j) for j in proximos.itertuples()))

st.subheader("Últimos jogos")
ultimos = consultar(
    "SELECT * FROM resultados WHERE gols_casa IS NOT NULL ORDER BY data DESC, casa LIMIT 5"
)
if ultimos.empty:
    comum.sem_dados()
else:
    st.markdown("\n".join(jogo(j) for j in ultimos.itertuples()))

st.subheader("Brasileiros mais valiosos")
valiosos = consultar(
    "SELECT * FROM jogadores WHERE nacionalidade = 'Brazil' AND ativo AND valor_eur IS NOT NULL "
    "ORDER BY valor_eur DESC, nome LIMIT 5"
)
if valiosos.empty:
    comum.sem_dados()
for j in valiosos.itertuples():
    rotulo = f"{j.nome} · {comum.texto(j.clube)} · {comum.euros(j.valor_eur)}"
    if st.button(rotulo, key=f"valioso_{j.id}", width="stretch"):
        comum.ir_para("jogador", j.id)

legenda_coleta(["footballcsv", "openfootball", "football_data", "transfermarkt"])
