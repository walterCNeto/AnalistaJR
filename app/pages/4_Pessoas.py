"""Pessoas: técnicos, árbitros e dirigentes (Wikidata), com números das partidas."""

import duckdb
import pandas as pd
import streamlit as st

from analistajr import pessoas
from analistajr.consultas import consultar, legenda_coleta
from analistajr.graficos import formatar

st.set_page_config(page_title="AnalistaJR · Pessoas", page_icon="🧑‍💼", layout="wide")

FONTES_DE_JOGOS = list(pessoas.PRIORIDADE)


def parar_sem_dados():
    st.info("Ainda não há dados de pessoas. Rode no terminal:")
    st.code("python -m analistajr coletar wikidata\npython -m analistajr entidades")
    st.stop()


def dia(valor) -> str:
    return "—" if pd.isna(valor) else f"{valor:%d/%m/%Y}"


st.title("🧑‍💼 Pessoas")

try:
    if consultar("SELECT 1 FROM fato_tecnico LIMIT 1").empty:
        parar_sem_dados()
except duckdb.Error:
    parar_sem_dados()

aba_tecnicos, aba_arbitros, aba_dirigentes = st.tabs(["Técnicos", "Árbitros", "Dirigentes"])

with aba_tecnicos:
    tipo = st.radio("Equipes", ["clube", "selecao"], horizontal=True,
                    format_func={"clube": "Clubes", "selecao": "Seleções"}.get)
    equipes = consultar(
        "SELECT DISTINCT equipe_id, equipe FROM fato_tecnico WHERE tipo_equipe = ? ORDER BY equipe",
        [tipo],
    )
    nomes = dict(zip(equipes["equipe_id"], equipes["equipe"]))
    equipe_id = st.selectbox("Equipe", list(nomes), format_func=nomes.get)
    mandatos = consultar(
        "SELECT * FROM fato_tecnico WHERE equipe_id = ? ORDER BY inicio DESC NULLS LAST, pessoa",
        [equipe_id],
    )
    canonico = mandatos["id_analistajr_equipe"].iloc[0]
    partidas = consultar(
        """
        SELECT fonte, data, id_analistajr_casa, id_analistajr_fora, gols_casa, gols_fora
        FROM fato_partida
        WHERE id_analistajr_casa = ? OR id_analistajr_fora = ?
        """,
        [canonico, canonico],
    )
    if pd.isna(canonico):
        st.warning("Sem cruzamento desta equipe com as partidas. Rode `python -m analistajr entidades`.")
    jogos = pessoas.partidas_unicas(partidas)
    tabela = pessoas.aproveitamento(mandatos, jogos)
    st.dataframe(
        pd.DataFrame(
            {
                "Técnico": tabela["pessoa"],
                "Função": tabela["funcao"].fillna(""),
                "Início": tabela["inicio"].map(dia),
                "Fim": [
                    dia(f) if informado else "não informado"
                    for f, informado in zip(tabela["fim"], tabela["fim_informado"])
                ],
                "Jogos": tabela["jogos"],
                "V": tabela["vitorias"],
                "E": tabela["empates"],
                "D": tabela["derrotas"],
                "Aproveitamento (%)": tabela["aproveitamento"].map(
                    lambda v: "—" if pd.isna(v) else formatar(float(v))
                ),
            }
        ),
        hide_index=True,
        width="stretch",
    )
    periodo = (
        "sem partidas cruzadas"
        if jogos.empty
        else f"{len(jogos)} jogos entre {dia(jogos['data'].min())} e {dia(jogos['data'].max())}"
    )
    st.caption(
        f"Aproveitamento = pontos ganhos / pontos disputados, só com os jogos que temos ({periodo}). "
        "Sem data de fim, o mandato vai até o início do próximo técnico. O Wikidata é incompleto, "
        "pode misturar auxiliares e usar 1º de janeiro quando só se sabe o ano."
    )

with aba_arbitros:
    arbitros = consultar("SELECT * FROM dim_arbitro")
    partidas = consultar(
        """
        SELECT fonte, data, id_analistajr_casa, id_analistajr_fora, arbitro
        FROM fato_partida WHERE arbitro IS NOT NULL
        """
    )
    jogos = pessoas.partidas_unicas(partidas)
    um, dois = st.columns(2)
    so_brasil = um.checkbox("Só brasileiros", value=True)
    so_com_jogos = dois.checkbox("Só com jogos apitados", value=False)
    contados = pessoas.jogos_apitados(arbitros, jogos)
    if so_brasil:
        contados = contados[contados["brasileiro"] == True]  # noqa: E712
    if so_com_jogos:
        contados = contados[contados["jogos"] > 0]
    st.dataframe(
        pd.DataFrame(
            {
                "Árbitro": contados["nome"],
                "Nacionalidade": contados["nacionalidade"],
                "Nascimento": contados["data_nascimento"].map(dia),
                "FIFA": contados["fifa"].map({True: "sim", False: ""}),
                "Jogos apitados": contados["jogos"],
            }
        ),
        hide_index=True,
        width="stretch",
    )
    st.caption(
        "Jogos contados pelo nome do árbitro nas partidas do football-data.org, StatsBomb e "
        "transfermarkt-datasets. Zero pode significar apenas que o nome é escrito de outro jeito."
    )

with aba_dirigentes:
    dirigentes = consultar("SELECT * FROM fato_dirigente ORDER BY equipe, inicio DESC NULLS LAST")
    total_clubes = consultar(
        "SELECT count(*) AS n FROM dim_clube_wikidata WHERE tipo = 'clube'"
    )["n"][0]
    st.error(
        f"**Cobertura muito baixa: esta lista não é confiável como cadastro.** Só "
        f"{dirigentes['equipe_id'].nunique()} de {total_clubes} clubes têm algum presidente no "
        "Wikidata, quase sempre sem datas. Um clube não aparecer (ou um nome antigo aparecer) "
        "não quer dizer nada sobre quem preside hoje."
    )
    st.dataframe(
        pd.DataFrame(
            {
                "Clube": dirigentes["equipe"],
                "Presidente": dirigentes["pessoa"],
                "Início": dirigentes["inicio"].map(dia),
                "Fim": dirigentes["fim"].map(dia),
            }
        ),
        hide_index=True,
        width="stretch",
    )

legenda_coleta(["wikidata", *FONTES_DE_JOGOS])
