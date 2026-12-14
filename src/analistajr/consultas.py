"""Leitura da camada gold para o app: DuckDB em memória sobre os Parquet."""

import json
import os
import re
import unicodedata
from datetime import date
from pathlib import Path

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


def normalizar(texto: str | None) -> str:
    """Minúsculas, sem acentos nem pontuação (para a busca)."""
    decomposto = unicodedata.normalize("NFKD", (texto or "").lower())
    sem_acentos = "".join(c for c in decomposto if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", sem_acentos).split())


def pasta_gold() -> Path:
    """data/gold do repositório (os testes apontam para outra com ANALISTAJR_GOLD)."""
    return Path(os.getenv("ANALISTAJR_GOLD") or caminhos_padrao().gold)


def manifesto() -> dict:
    arquivo = pasta_gold() / "manifesto.json"
    if not arquivo.exists():
        return {}
    return json.loads(arquivo.read_text(encoding="utf-8"))


@st.cache_resource(show_spinner=False)
def _conexao(pasta: str, versao: str) -> duckdb.DuckDBPyConnection:
    conexao = duckdb.connect()
    for arquivo in sorted(Path(pasta).glob("*.parquet")):
        caminho = arquivo.resolve().as_posix().replace("'", "''")
        conexao.execute(
            f"CREATE VIEW {arquivo.stem} AS SELECT * FROM read_parquet('{caminho}')"
        )
    return conexao


@st.cache_data(show_spinner=False, max_entries=500)
def _consultar(pasta: str, versao: str, sql: str, parametros: tuple) -> pd.DataFrame:
    # cursor() permite consultas ao mesmo tempo de várias pessoas usando o app
    return _conexao(pasta, versao).cursor().execute(sql, list(parametros)).df()


def consultar(sql: str, parametros: list | None = None) -> pd.DataFrame:
    return _consultar(
        str(pasta_gold()), manifesto().get("gerado_em", ""), sql, tuple(parametros or ())
    )


def buscar(termo: str, tipos: tuple[str, ...], limite: int = 30) -> pd.DataFrame:
    """Entidades cujo nome contém todas as palavras digitadas."""
    palavras = normalizar(termo).split()
    if not palavras:
        return consultar("SELECT * FROM busca WHERE false")
    filtros = " AND ".join("contains(chave, ?)" for _ in palavras)
    marcas = ", ".join("?" for _ in tipos)
    return consultar(
        f"SELECT * FROM busca WHERE tipo IN ({marcas}) AND {filtros} "
        f"ORDER BY peso DESC, nome, id LIMIT {int(limite)}",
        [*tipos, *palavras],
    )


def _data(texto: str) -> str:
    return f"{date.fromisoformat(texto):%d/%m/%Y}"


def textos_de_coleta(fontes: list[str]) -> list[str]:
    """Uma frase por fonte com a data em que os dados foram coletados."""
    datas = manifesto().get("fontes", {})
    textos = []
    for fonte in fontes:
        if fonte not in datas:
            continue
        texto = f"{NOMES_FONTES.get(fonte, fonte)}: coletado em {_data(datas[fonte]['coletado_em'])}"
        if "referencia" in datas[fonte]:
            texto += f" (retrato de {_data(datas[fonte]['referencia'])})"
        textos.append(texto)
    return textos


def legenda_coleta(fontes: list[str]) -> None:
    textos = textos_de_coleta(fontes)
    if textos:
        st.caption("Fonte e data: " + " · ".join(textos) + ".")
