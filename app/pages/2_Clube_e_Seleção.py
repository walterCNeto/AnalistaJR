"""Ficha de clube ou seleção: elenco, resultados, Elo, técnico e dirigentes."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

import comum  # noqa: E402
from analistajr.consultas import NOMES_FONTES, consultar, legenda_coleta  # noqa: E402
from analistajr.graficos import formatar  # noqa: E402

comum.iniciar("Clube e Seleção", "🛡️")
tipo = st.radio(
    "Equipe", ["clube", "selecao"], horizontal=True,
    index=1 if st.session_state.get("tipo_equipe") == "selecao" else 0,
    format_func={"clube": "Clube", "selecao": "Seleção"}.get,
)
st.session_state["tipo_equipe"] = tipo
equipe_id = comum.escolher(tipo, "Clube" if tipo == "clube" else "Seleção")
if equipe_id is None:
    st.stop()
origem = "clubes" if tipo == "clube" else "selecoes"
equipe = consultar(f"SELECT * FROM {origem} WHERE id = ?", [equipe_id])
if equipe.empty:
    st.warning("Equipe não encontrada nos dados.")
    st.stop()
equipe = equipe.iloc[0]
st.header(equipe["nome"])

# ---------------------------------------------------------------- elenco
st.subheader("Elenco")
ordem = ("transfermarkt", "cartola", "football_data") if tipo == "clube" else ("football_data", "statsbomb")
elenco = consultar(
    """
    SELECT e.fonte, e.posicao, j.id, j.nome, j.valor_eur, j.data_nascimento, j.nacionalidade, j.clube
    FROM elencos e JOIN jogadores j ON j.id = e.id_jogador WHERE e.id_equipe = ?
    ORDER BY j.valor_eur DESC NULLS LAST, j.nome
    """,
    [equipe_id],
)
fonte = next((f for f in ordem if (elenco["fonte"] == f).any()), None)
if fonte is None:
    comum.sem_dados()
else:
    elenco = elenco[elenco["fonte"] == fonte]
    um, dois = st.columns(2)
    um.metric("Jogadores", len(elenco))
    total = elenco["valor_eur"].sum(min_count=1)
    dois.metric("Valor do elenco", comum.euros(total),
                help="Soma dos valores de mercado conhecidos")
    saida = pd.DataFrame({
        "Jogador": elenco["nome"],
        "Valor": elenco["valor_eur"].map(comum.euros),
        "Posição": elenco["posicao"].map(comum.texto),
        "Nascimento": elenco["data_nascimento"].map(comum.dia),
        "Clube": elenco["clube"].map(comum.texto),
    })
    comum.tabela(saida, ["Jogador", "Valor", "Posição"], "colunas_elenco")
    nomes = dict(zip(elenco["id"], elenco["nome"]))
    escolhido = st.selectbox("Ver a ficha de um jogador do elenco", list(nomes), format_func=nomes.get)
    if st.button("Abrir ficha do jogador"):
        comum.ir_para("jogador", escolhido)
    st.caption(f"Elenco segundo: {NOMES_FONTES.get(fonte, fonte)}.")

# ---------------------------------------------------------------- resultados
st.subheader("Resultados")
jogos = consultar(
    "SELECT * FROM resultados WHERE (id_casa = ? OR id_fora = ?) AND gols_casa IS NOT NULL "
    "ORDER BY data DESC",
    [equipe_id, equipe_id],
)
if jogos.empty:
    comum.sem_dados()
else:
    temporada = st.selectbox("Temporada", sorted(jogos["temporada"].unique(), reverse=True))
    jogos = jogos[jogos["temporada"] == temporada]
    em_casa = jogos["id_casa"] == equipe_id
    saldo = (jogos["gols_casa"] - jogos["gols_fora"]).where(em_casa, jogos["gols_fora"] - jogos["gols_casa"])
    um, dois, tres = st.columns(3)
    um.metric("Vitórias", int((saldo > 0).sum()))
    dois.metric("Empates", int((saldo == 0).sum()))
    tres.metric("Derrotas", int((saldo < 0).sum()))
    saida = pd.DataFrame({
        "Data": jogos["data"].map(comum.dia),
        "Jogo": [f"{j.casa} {int(j.gols_casa)} x {int(j.gols_fora)} {j.fora}" for j in jogos.itertuples()],
        "Competição": jogos["competicao"],
    })
    comum.tabela(saida, ["Data", "Jogo"], "colunas_resultados")

# ---------------------------------------------------------------- Elo
st.subheader("Força no tempo (Elo)")
elo = consultar("SELECT data, nota FROM elo WHERE id_clube = ? ORDER BY data", [equipe_id])
if elo.empty:
    comum.sem_dados()
else:
    st.metric("Elo mais recente", formatar(float(elo["nota"].iloc[-1])))
    st.line_chart(elo, x="data", y="nota", x_label="Data", y_label="Elo")
    st.caption("Só entram jogos da Série A: períodos em outras divisões aparecem como um salto.")

# ---------------------------------------------------------------- comando
st.subheader("Técnicos")
tecnicos = consultar(
    "SELECT * FROM tecnicos WHERE id_equipe = ? ORDER BY inicio DESC NULLS LAST, pessoa", [equipe_id]
)
if tecnicos.empty:
    comum.sem_dados()
else:
    saida = pd.DataFrame({
        "Técnico": tecnicos["pessoa"],
        "Início": tecnicos["inicio"].map(comum.dia),
        "Jogos": tecnicos["jogos"],
        "Fim": tecnicos["fim"].map(comum.dia),
        "Função": tecnicos["funcao"].fillna(""),
    })
    comum.tabela(saida.head(10), ["Técnico", "Início", "Jogos"], "colunas_tecnicos")
    st.caption("Fonte: Wikidata (incompleto). Até 10 mandatos mais recentes.")

st.subheader("Dirigentes")
dirigentes = consultar(
    "SELECT * FROM dirigentes WHERE id_equipe = ? ORDER BY inicio DESC NULLS LAST", [equipe_id]
)
if dirigentes.empty:
    comum.sem_dados()
else:
    for d in dirigentes.itertuples():
        st.markdown(f"- **{d.pessoa}** (desde {comum.dia(d.inicio)})")
    st.caption("Fonte: Wikidata. A cobertura de presidentes é muito baixa: pode estar desatualizado.")

legenda_coleta(["transfermarkt", "football_data", "openfootball", "wikidata"])
