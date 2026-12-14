"""Pessoas: técnicos, árbitros e dirigentes (Wikidata), com números das partidas."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

import comum  # noqa: E402
from analistajr.consultas import consultar, legenda_coleta, manifesto  # noqa: E402
from analistajr.graficos import formatar  # noqa: E402
from analistajr.pessoas import PRIORIDADE  # noqa: E402


def aproveitamento(valor) -> str:
    return "—" if comum.vazio(valor) else formatar(float(valor))


def mandatos_em_tabela(linhas: pd.DataFrame, primeira: str, coluna: str, chave: str) -> None:
    comum.tabela(
        pd.DataFrame({
            primeira: linhas[coluna],
            "Jogos": linhas["jogos"],
            "Aproveitamento (%)": linhas["aproveitamento"].map(aproveitamento),
            "Início": linhas["inicio"].map(comum.dia),
            "Fim": [comum.dia(f) if informado else "não informado"
                    for f, informado in zip(linhas["fim"], linhas["fim_informado"])],
            "V": linhas["vitorias"], "E": linhas["empates"], "D": linhas["derrotas"],
            "Função": linhas["funcao"].fillna(""),
        }),
        [primeira, "Jogos", "Aproveitamento (%)"], chave,
    )


comum.iniciar("Pessoas", "🧑‍💼")

# Ficha de quem veio da busca da tela inicial
if "escolhida_pessoa" in st.session_state:
    tipo_pessoa, pessoa_id = st.session_state["escolhida_pessoa"]
    if tipo_pessoa == "tecnico":
        linhas = consultar(
            "SELECT * FROM tecnicos WHERE pessoa_id = ? ORDER BY inicio DESC NULLS LAST", [pessoa_id]
        )
        if len(linhas):
            st.header(linhas["pessoa"].iloc[0])
            mandatos_em_tabela(linhas, "Equipe", "equipe", "colunas_ficha_tecnico")
    elif tipo_pessoa == "arbitro":
        linhas = consultar("SELECT * FROM arbitros WHERE pessoa_id = ?", [pessoa_id])
        if len(linhas):
            a = linhas.iloc[0]
            st.header(a["nome"])
            st.markdown(
                f"- **Nacionalidade:** {comum.texto(a['nacionalidade'])}\n"
                f"- **Nascimento:** {comum.dia(a['data_nascimento'])}\n"
                f"- **Quadro FIFA:** {'sim' if a['fifa'] == True else 'não informado'}\n"
                f"- **Jogos apitados nos dados:** {int(a['jogos'])}"
            )
    else:
        linhas = consultar("SELECT * FROM dirigentes WHERE pessoa_id = ?", [pessoa_id])
        if len(linhas):
            st.header(linhas["pessoa"].iloc[0])
            for d in linhas.itertuples():
                st.markdown(f"- {d.equipe} (desde {comum.dia(d.inicio)})")
    st.divider()

aba_tecnicos, aba_arbitros, aba_dirigentes = st.tabs(["Técnicos", "Árbitros", "Dirigentes"])

with aba_tecnicos:
    tipo = st.radio("Equipes", ["clube", "selecao"], horizontal=True,
                    format_func={"clube": "Clubes", "selecao": "Seleções"}.get)
    equipes = consultar(
        "SELECT DISTINCT equipe, coalesce(id_equipe, equipe) AS chave FROM tecnicos "
        "WHERE tipo_equipe = ? ORDER BY equipe",
        [tipo],
    )
    if equipes.empty:
        comum.sem_dados()
    else:
        nomes = dict(zip(equipes["chave"], equipes["equipe"]))
        equipe_id = st.selectbox("Equipe", list(nomes), format_func=nomes.get)
        mandatos = consultar(
            "SELECT * FROM tecnicos WHERE coalesce(id_equipe, equipe) = ? "
            "ORDER BY inicio DESC NULLS LAST, pessoa",
            [equipe_id],
        )
        mandatos_em_tabela(mandatos, "Técnico", "pessoa", "colunas_equipe")
        st.caption(
            "Aproveitamento = pontos ganhos / pontos disputados, só com os jogos que temos. Sem "
            "data de fim, o mandato vai até o início do próximo técnico. O Wikidata é incompleto, "
            "pode misturar auxiliares e usar 1º de janeiro quando só se sabe o ano."
        )

with aba_arbitros:
    um, dois = st.columns(2)
    so_brasil = um.checkbox("Só brasileiros", value=True)
    so_com_jogos = dois.checkbox("Só com jogos apitados", value=False)
    arbitros = consultar("SELECT * FROM arbitros ORDER BY jogos DESC, nome")
    if so_brasil:
        arbitros = arbitros[arbitros["brasileiro"] == True]  # noqa: E712
    if so_com_jogos:
        arbitros = arbitros[arbitros["jogos"] > 0]
    comum.tabela(
        pd.DataFrame({
            "Árbitro": arbitros["nome"],
            "Jogos apitados": arbitros["jogos"],
            "Nacionalidade": arbitros["nacionalidade"],
            "Nascimento": arbitros["data_nascimento"].map(comum.dia),
            "FIFA": arbitros["fifa"].map(lambda f: "sim" if f == True else ""),  # noqa: E712
        }),
        ["Árbitro", "Jogos apitados"], "colunas_arbitros",
    )
    st.caption(
        "Jogos contados pelo nome do árbitro nas partidas do football-data.org, StatsBomb e "
        "transfermarkt-datasets. Zero pode significar apenas que o nome é escrito de outro jeito."
    )

with aba_dirigentes:
    dirigentes = consultar("SELECT * FROM dirigentes ORDER BY equipe, inicio DESC NULLS LAST")
    total_clubes = manifesto().get("numeros", {}).get("clubes_wikidata", 0)
    st.error(
        f"**Cobertura muito baixa: esta lista não é confiável como cadastro.** Só "
        f"{dirigentes['equipe'].nunique()} de {total_clubes} clubes têm algum presidente no "
        "Wikidata, quase sempre sem datas. Um clube não aparecer (ou um nome antigo aparecer) "
        "não quer dizer nada sobre quem preside hoje."
    )
    comum.tabela(
        pd.DataFrame({
            "Clube": dirigentes["equipe"],
            "Presidente": dirigentes["pessoa"],
            "Início": dirigentes["inicio"].map(comum.dia),
            "Fim": dirigentes["fim"].map(comum.dia),
        }),
        ["Clube", "Presidente"], "colunas_dirigentes",
    )

legenda_coleta(["wikidata", *PRIORIDADE])
