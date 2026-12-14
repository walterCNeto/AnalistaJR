"""Mercado: jogador, brasileiros e elencos mais valiosos (transfermarkt-datasets)."""

from datetime import date

import duckdb
import pandas as pd
import streamlit as st

from analistajr import mercado
from analistajr.consultas import consultar, legenda_coleta

st.set_page_config(page_title="AnalistaJR · Mercado", page_icon="💶", layout="wide")


def parar_sem_dados():
    st.info("Ainda não há dados de mercado. Coloque os CSV em data/manual/transfermarkt/ e rode:")
    st.code("python -m analistajr coletar transfermarkt\npython -m analistajr entidades")
    st.stop()


def euros(valor) -> str:
    if pd.isna(valor):
        return "—"
    if valor >= 1_000_000:
        return f"€ {valor / 1_000_000:.3f} mi".replace(".", ",")
    return f"€ {valor:,.0f}".replace(",", ".")


def dia(valor) -> str:
    return "—" if pd.isna(valor) else f"{valor:%d/%m/%Y}"


def texto(valor) -> str:
    return "—" if pd.isna(valor) or valor == "" else str(valor)


def mostrar_tabela(dados: pd.DataFrame):
    saida = dados.copy()
    for coluna in saida.columns:
        if coluna.endswith("_eur"):
            saida[coluna] = saida[coluna].map(euros)
        elif coluna.startswith("data"):
            saida[coluna] = saida[coluna].map(dia)
    nomes = {
        "data": "Data",
        "temporada": "Temporada",
        "jogador": "Jogador",
        "nome": "Jogador",
        "clube": "Clube",
        "posicao": "Posição",
        "data_nascimento": "Nascimento",
        "clube_origem": "De",
        "clube_destino": "Para",
        "valor_transferencia_eur": "Valor pago",
        "valor_mercado_eur": "Valor de mercado",
        "valor_eur": "Valor do elenco",
        "jogadores": "Jogadores",
        "situacao": "Situação",
        "com_valor": "Com valor informado",
    }
    st.dataframe(saida.rename(columns=nomes), hide_index=True, width="stretch")


st.title("💶 Mercado")

try:
    if consultar("SELECT 1 FROM dim_jogador_mercado LIMIT 1").empty:
        parar_sem_dados()
except duckdb.Error:
    parar_sem_dados()

aba_jogador, aba_brasil, aba_elencos = st.tabs(["Jogador", "Brasileiros", "Elencos mais valiosos"])

with aba_jogador:
    termo = st.text_input("Buscar jogador", placeholder="Nome ou parte do nome")
    achados = consultar(mercado.BUSCA, [termo.strip()]) if len(termo.strip()) >= 2 else None
    if achados is None:
        st.caption("Digite pelo menos 2 letras.")
    elif achados.empty:
        st.warning("Nenhum jogador com esse nome.")
    else:
        por_id = achados.set_index("jogador_id")
        jogador_id = st.selectbox(
            "Jogador",
            list(por_id.index),
            format_func=lambda i: (
                f"{por_id.at[i, 'nome']} · {texto(por_id.at[i, 'clube'])} · "
                f"nasc. {dia(por_id.at[i, 'data_nascimento'])}"
            ),
        )
        ficha = por_id.loc[jogador_id]
        if ficha["nacionalidade"] == mercado.NACIONALIDADE:
            st.success("Jogador brasileiro")
        ultima = consultar("SELECT max(ultima_temporada) AS t FROM dim_jogador_mercado")["t"][0]
        ativo = ficha["ultima_temporada"] == ultima
        um, dois, tres = st.columns(3)
        um.metric("Clube atual" if ativo else "Último clube registrado", texto(ficha["clube"]))
        dois.metric("Valor de mercado", euros(ficha["valor_mercado_eur"]))
        tres.metric("Empresário", texto(ficha["empresario"]))
        st.caption(
            f"Nacionalidade: {texto(ficha['nacionalidade'])} · Posição: "
            f"{texto(ficha['posicao_detalhada'])} · Maior valor: {euros(ficha['maior_valor_eur'])} · "
            f"Contrato até: {dia(ficha['contrato_ate'])}"
        )

        valores = consultar(
            "SELECT data, valor_eur FROM fato_valor_mercado WHERE jogador_id = ? ORDER BY data",
            [jogador_id],
        )
        st.subheader("Valor de mercado no tempo")
        if valores.empty:
            st.write("Sem histórico de valores.")
        else:
            valores["Milhões de euros"] = valores["valor_eur"] / 1_000_000
            st.line_chart(valores, x="data", y="Milhões de euros", x_label="Data")

        st.subheader("Transferências")
        transferencias = consultar(mercado.TRANSFERENCIAS_DO_JOGADOR, [jogador_id])
        if transferencias.empty:
            st.write("Sem transferências registradas.")
        else:
            mostrar_tabela(transferencias)
            st.caption(
                "“Anunciada” = data posterior ao retrato dos dados (ex.: fim de empréstimo). "
                "Essas não entram em totais nem rankings."
            )

with aba_brasil:
    total = consultar(
        "SELECT count(*) AS n FROM dim_jogador_mercado WHERE nacionalidade = ?",
        [mercado.NACIONALIDADE],
    )["n"][0]
    transferidos = consultar(mercado.TOTAL_TRANSFERENCIAS_BRASILEIRAS)["total"][0]
    um, dois = st.columns(2)
    um.metric("Jogadores brasileiros no conjunto", f"{total:,}".replace(",", "."))
    dois.metric("Transferências com clube brasileiro", f"{transferidos:,}".replace(",", "."))

    st.subheader("Brasileiros mais valiosos em atividade")
    mostrar_tabela(consultar(mercado.VALIOSOS_BRASILEIROS))

    st.subheader("Maiores transferências de ou para clube brasileiro")
    desde = st.slider("A partir de", 2000, date.today().year, date.today().year - 2)
    mostrar_tabela(consultar(mercado.TRANSFERENCIAS_BRASILEIRAS, [desde]))
    st.caption(
        "Clube brasileiro = clubes da Série A no conjunto e os que o Wikidata liga a um ID do "
        "Transfermarkt. Equipes de base e clubes sem esse ID podem ficar de fora."
    )

with aba_elencos:
    coberto = not consultar(
        "SELECT 1 FROM dim_competicao WHERE competicao_id = ?", [mercado.BRASILEIRAO]
    ).empty
    if coberto:
        st.subheader("Brasileirão Série A")
    else:
        st.warning("O Brasileirão **não** está no conjunto: ranking das ligas cobertas.")
    try:
        mostrar_tabela(consultar(mercado.elencos_mais_valiosos(mercado.BRASILEIRAO if coberto else None)))
    except duckdb.Error:
        parar_sem_dados()
    st.caption(
        "Soma do valor de mercado dos jogadores cujo clube atual é o indicado e que aparecem na "
        "temporada mais recente. Quem não tem valor informado não entra na soma."
    )

legenda_coleta(["transfermarkt", "wikidata"])
