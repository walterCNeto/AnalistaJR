"""Cria as views do DuckDB em cima dos Parquet do bronze."""

import duckdb
import pyarrow as pa

from analistajr.config import Caminhos, caminhos_padrao
from analistajr.esquemas import ESQUEMAS

# view -> (tabela bronze, colunas que identificam uma linha única)
VIEWS = {
    "dim_clube": ("clubes", "fonte, clube_id"),
    "dim_jogador": ("jogadores", "fonte, jogador_id"),
    "fato_partida": ("partidas", "fonte, partida_id"),
    "fato_evento": ("eventos", None),  # um arquivo por partida, sem repetição
    "fato_scout_cartola": ("scouts", None),  # um arquivo por rodada
    "fato_tracking_resumo": ("tracking_resumo", None),  # um arquivo por partida
    "fato_mapa_calor": ("mapa_calor", None),
}

TIPOS_SQL = {
    pa.string(): "VARCHAR",
    pa.int64(): "BIGINT",
    pa.float64(): "DOUBLE",
    pa.bool_(): "BOOLEAN",
    pa.date32(): "DATE",
}


def _literal(valor: str) -> str:
    return "'" + valor.replace("'", "''") + "'"


def _sql_view(caminhos: Caminhos, tabela: str, chave: str | None) -> str:
    colunas = ", ".join(f'"{c.name}"' for c in ESQUEMAS[tabela])
    if not any(caminhos.bronze.glob(f"*/{tabela}/*.parquet")):
        vazias = ", ".join(
            f'CAST(NULL AS {TIPOS_SQL[c.type]}) AS "{c.name}"' for c in ESQUEMAS[tabela]
        )
        return f"SELECT {vazias} WHERE false"
    padrao = _literal((caminhos.bronze.resolve() / "*" / tabela / "*.parquet").as_posix())
    consulta = f"SELECT {colunas} FROM read_parquet({padrao}, union_by_name=true, filename=true)"
    if chave:
        consulta += (
            f" QUALIFY row_number() OVER (PARTITION BY {chave} ORDER BY filename DESC) = 1"
        )
    return consulta


def construir(caminhos: Caminhos | None = None) -> dict[str, int]:
    """(Re)cria as views e devolve quantas linhas cada uma tem."""
    caminhos = caminhos or caminhos_padrao()
    caminhos.banco.parent.mkdir(parents=True, exist_ok=True)
    contagens = {}
    with duckdb.connect(str(caminhos.banco)) as conexao:
        for view, (tabela, chave) in VIEWS.items():
            conexao.execute(f"CREATE OR REPLACE VIEW {view} AS {_sql_view(caminhos, tabela, chave)}")
            contagens[view] = conexao.execute(f"SELECT count(*) FROM {view}").fetchone()[0]
    return contagens
