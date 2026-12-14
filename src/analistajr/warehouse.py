"""Cria as views do DuckDB em cima dos Parquet do bronze."""

import json
from datetime import date, datetime

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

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
    "fato_escalacao": ("escalacoes", None),
    # Fase 3: mercado (transfermarkt-datasets)
    "dim_jogador_mercado": ("jogadores_mercado", None),
    "dim_clube_mercado": ("clubes_mercado", None),
    "dim_selecao": ("selecoes", None),
    "dim_competicao": ("competicoes", None),
    "fato_valor_mercado": ("valores_mercado", None),
    "fato_transferencia": ("transferencias", None),
    "fato_aparicao": ("aparicoes", None),
    # Fase 3: pessoas (Wikidata)
    "dim_clube_wikidata": ("clubes_wikidata", None),
    "dim_clube_brasil": ("clubes_brasil_tm", None),
    "dim_arbitro": ("arbitros", None),
    "fato_tecnico": ("tecnicos", None),
    "fato_dirigente": ("dirigentes", None),
}

# view -> colunas acrescentadas pelo cruzamento: (nova coluna, entidade, coluna do ID)
IDS = {
    "dim_clube": [("id_analistajr", "clube", "clube_id")],
    "dim_jogador": [("id_analistajr", "jogador", "jogador_id")],
    "fato_partida": [
        ("id_analistajr_casa", "clube", "clube_casa_id"),
        ("id_analistajr_fora", "clube", "clube_fora_id"),
    ],
    "fato_evento": [
        ("id_analistajr", "jogador", "jogador_id"),
        ("id_analistajr_clube", "clube", "clube_id"),
    ],
    "fato_scout_cartola": [
        ("id_analistajr", "jogador", "jogador_id"),
        ("id_analistajr_clube", "clube", "clube_id"),
    ],
    "fato_tracking_resumo": [
        ("id_analistajr", "jogador", "jogador_id"),
        ("id_analistajr_clube", "clube", "clube_id"),
    ],
    "fato_mapa_calor": [("id_analistajr", "jogador", "jogador_id")],
    "dim_jogador_mercado": [
        ("id_analistajr", "jogador", "jogador_id"),
        ("id_analistajr_clube", "clube", "clube_id"),
    ],
    "dim_clube_mercado": [("id_analistajr", "clube", "clube_id")],
    "dim_selecao": [("id_analistajr", "clube", "clube_id")],
    "fato_valor_mercado": [("id_analistajr", "jogador", "jogador_id")],
    "fato_transferencia": [
        ("id_analistajr", "jogador", "jogador_id"),
        ("id_analistajr_origem", "clube", "clube_origem_id"),
        ("id_analistajr_destino", "clube", "clube_destino_id"),
    ],
    "fato_aparicao": [
        ("id_analistajr", "jogador", "jogador_id"),
        ("id_analistajr_clube", "clube", "clube_id"),
    ],
    "dim_clube_wikidata": [("id_analistajr", "clube", "clube_id")],
    "fato_tecnico": [("id_analistajr_equipe", "clube", "equipe_id")],
    "fato_dirigente": [("id_analistajr_equipe", "clube", "equipe_id")],
}

# Tabelas criadas pelo comando `entidades`
ENTIDADES = {
    "dim_clube_canonico": pa.schema(
        [
            ("id_analistajr", pa.string()),
            ("tipo", pa.string()),
            ("nome", pa.string()),
            ("pais", pa.string()),
            ("fontes", pa.string()),
            ("n_fontes", pa.int64()),
        ]
    ),
    "mapa_clube": pa.schema(
        [
            ("fonte", pa.string()),
            ("clube_id", pa.string()),
            ("nome", pa.string()),
            ("id_analistajr", pa.string()),
            ("metodo", pa.string()),
            ("score", pa.float64()),
        ]
    ),
    "dim_jogador_canonico": pa.schema(
        [
            ("id_analistajr", pa.string()),
            ("nome", pa.string()),
            ("data_nascimento", pa.string()),
            ("nacionalidade", pa.string()),
            ("fontes", pa.string()),
            ("n_fontes", pa.int64()),
        ]
    ),
    "mapa_jogador": pa.schema(
        [
            ("fonte", pa.string()),
            ("jogador_id", pa.string()),
            ("nome", pa.string()),
            ("id_analistajr", pa.string()),
            ("metodo", pa.string()),
            ("score", pa.float64()),
        ]
    ),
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


def _vazia(esquema: pa.Schema) -> str:
    vazias = ", ".join(f'CAST(NULL AS {TIPOS_SQL[c.type]}) AS "{c.name}"' for c in esquema)
    return f"SELECT {vazias} WHERE false"


def _sql_view(caminhos: Caminhos, tabela: str, chave: str | None) -> str:
    arquivos = list(caminhos.bronze.glob(f"*/{tabela}/*.parquet"))
    if not arquivos:
        return _vazia(ESQUEMAS[tabela])
    # Colunas criadas depois de um Parquet ter sido gravado saem vazias
    existentes = {nome for a in arquivos for nome in pq.read_schema(a).names}
    colunas = ", ".join(
        f'"{c.name}"' if c.name in existentes else f'CAST(NULL AS {TIPOS_SQL[c.type]}) AS "{c.name}"'
        for c in ESQUEMAS[tabela]
    )
    padrao = _literal((caminhos.bronze.resolve() / "*" / tabela / "*.parquet").as_posix())
    consulta = f"SELECT {colunas} FROM read_parquet({padrao}, union_by_name=true, filename=true)"
    if chave:
        consulta += (
            f" QUALIFY row_number() OVER (PARTITION BY {chave} ORDER BY filename DESC) = 1"
        )
    return consulta


def _criar_entidades(conexao, caminhos: Caminhos) -> None:
    for nome, esquema in ENTIDADES.items():
        arquivo = caminhos.entidades / f"{nome}.parquet"
        sql = (
            f"SELECT * FROM read_parquet({_literal(arquivo.resolve().as_posix())})"
            if arquivo.exists()
            else _vazia(esquema)
        )
        conexao.execute(f"CREATE OR REPLACE VIEW {nome} AS {sql}")


def _com_ids(view: str, base: str) -> str:
    """Mantém as colunas originais e acrescenta os id_analistajr."""
    ids = IDS.get(view)
    if not ids:
        return base
    colunas, juncoes = ["v.*"], []
    for numero, (nova, entidade, coluna) in enumerate(ids):
        apelido = f"m{numero}"
        colunas.append(f"{apelido}.id_analistajr AS {nova}")
        juncoes.append(
            f"LEFT JOIN mapa_{entidade} {apelido} "
            f"ON {apelido}.fonte = v.fonte AND {apelido}.{entidade}_id = v.{coluna}"
        )
    return f"SELECT {', '.join(colunas)} FROM ({base}) v {' '.join(juncoes)}"


def _criar_coleta(conexao, caminhos: Caminhos) -> None:
    """Tabela com a data de coleta de cada dado, mostrada no app."""
    linhas = []
    for pasta in sorted(p for p in caminhos.bronze.glob("*") if p.is_dir()):
        registro = pasta / "coleta.json"
        referencia = None
        if registro.exists():
            referencia = date.fromisoformat(json.loads(registro.read_bytes())["referencia"])
        for tabela in sorted(t for t in pasta.glob("*") if t.is_dir()):
            horarios = [a.stat().st_mtime for a in tabela.glob("**/*.parquet")]
            if horarios:
                quando = datetime.fromtimestamp(max(horarios))
                linhas.append((pasta.name, tabela.name, quando, referencia))
    conexao.execute(
        "CREATE OR REPLACE TABLE coleta "
        "(fonte VARCHAR, tabela VARCHAR, coletado_em TIMESTAMP, referencia DATE)"
    )
    if linhas:
        conexao.executemany("INSERT INTO coleta VALUES (?, ?, ?, ?)", linhas)


def construir(caminhos: Caminhos | None = None) -> dict[str, int]:
    """(Re)cria as views e devolve quantas linhas cada uma tem."""
    caminhos = caminhos or caminhos_padrao()
    caminhos.banco.parent.mkdir(parents=True, exist_ok=True)
    contagens = {}
    with duckdb.connect(str(caminhos.banco)) as conexao:
        _criar_entidades(conexao, caminhos)
        for view, (tabela, chave) in VIEWS.items():
            sql = _com_ids(view, _sql_view(caminhos, tabela, chave))
            conexao.execute(f"CREATE OR REPLACE VIEW {view} AS {sql}")
            contagens[view] = conexao.execute(f"SELECT count(*) FROM {view}").fetchone()[0]
        _criar_coleta(conexao, caminhos)
    return contagens
