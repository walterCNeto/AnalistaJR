"""Consultas e legendas usadas pelas páginas do app."""

import duckdb
import pandas as pd
import streamlit as st

from analistajr.config import caminhos_padrao

NOMES_FONTES = {
    "statsbomb": "StatsBomb Open Data",
    "football_data": "football-data.org",
    "cartola": "Cartola FC",
    "openfootball": "openfootball",
    "footballcsv": "footballcsv (CC0)",
    "skillcorner": "SkillCorner Open Data",
    "metrica": "Metrica Sports",
    "pff": "PFF FC",
    "transfermarkt": "transfermarkt-datasets (dcaribou, CC0)",
    "wikidata": "Wikidata (CC0)",
}


def consultar(sql: str, parametros: list | None = None) -> pd.DataFrame:
    # Abre e fecha a cada consulta para não travar o banco durante uma coleta
    with duckdb.connect(str(caminhos_padrao().banco), read_only=True) as conexao:
        return conexao.execute(sql, parametros or []).df()


def textos_de_coleta(fontes: list[str]) -> list[str]:
    """Uma frase por fonte com a data em que os dados foram coletados."""
    try:
        datas = consultar(
            "SELECT fonte, max(coletado_em) AS coletado, max(referencia) AS referencia "
            "FROM coleta GROUP BY fonte"
        )
    except duckdb.Error:  # banco criado antes da fase 3
        return []
    textos = []
    for linha in datas[datas["fonte"].isin(fontes)].itertuples():
        texto = f"{NOMES_FONTES.get(linha.fonte, linha.fonte)}: coletado em {linha.coletado:%d/%m/%Y}"
        if not pd.isna(linha.referencia):
            texto += f" (retrato de {linha.referencia:%d/%m/%Y})"
        textos.append(texto)
    return textos


def legenda_coleta(fontes: list[str]) -> None:
    textos = textos_de_coleta(fontes)
    if textos:
        st.caption("Fonte e data: " + " · ".join(textos) + ".")
    else:
        st.caption("Data de coleta indisponível: rode `python -m analistajr warehouse`.")
