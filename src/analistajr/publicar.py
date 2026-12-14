"""Camada gold: só o que o app consome, em Parquet pequeno, pronto para o git.

`publicar()` lê o warehouse e os modelos já treinados, grava data/gold/ e um
manifesto.json. O app não lê mais nada além dessa pasta.
"""

import hashlib
import json
import shutil
from datetime import date, datetime
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from analistajr import mercado, pessoas, warehouse
from analistajr.collectors.base import ErroColeta
from analistajr.config import Caminhos, caminhos_padrao
from analistajr.consultas import normalizar
from analistajr.modelos import base, oficial, treino

MB = 1_000_000
LIMITE_TOTAL = 100 * MB
LIMITE_ARQUIVO = 50 * MB
# Os termos da PFF não permitem redistribuir os dados
FONTES_NAO_PUBLICAVEIS = ("pff",)
# Brasileiro fora dos outros recortes entra se jogou nas últimas temporadas do retrato
TEMPORADAS_ATIVAS = 3
# Copas de 2022 e 2026 em cada fonte: (fonte, competicao_id, temporadas)
COPAS = (
    ("football_data", "WC", ("2026",)),
    ("openfootball", "copa", ("2022", "2026")),
    ("statsbomb", "43", ("2022",)),
    ("transfermarkt", "FIWC", ("2021", "2025")),
)
SELECOES_EM_PORTUGUES = {
    "Algeria": "Argélia", "Argentina": "Argentina", "Australia": "Austrália", "Austria": "Áustria",
    "Belgium": "Bélgica", "Bosnia and Herzegovina": "Bósnia e Herzegovina",
    "Bosnia-Herzegovina": "Bósnia e Herzegovina", "Brazil": "Brasil", "Cameroon": "Camarões",
    "Canada": "Canadá", "Cape Verde": "Cabo Verde", "Cape Verde Islands": "Cabo Verde",
    "Colombia": "Colômbia", "Congo DR": "RD Congo", "DR Congo": "RD Congo", "Costa Rica": "Costa Rica",
    "Croatia": "Croácia", "Curaçao": "Curaçao", "Czechia": "Tchéquia", "Czech Republic": "Tchéquia",
    "Denmark": "Dinamarca", "Ecuador": "Equador", "Egypt": "Egito", "England": "Inglaterra",
    "France": "França", "Germany": "Alemanha", "Ghana": "Gana", "Haiti": "Haiti", "Iran": "Irã",
    "Iraq": "Iraque", "Ivory Coast": "Costa do Marfim", "Japan": "Japão", "Jordan": "Jordânia",
    "Mexico": "México", "Morocco": "Marrocos", "Netherlands": "Holanda",
    "New Zealand": "Nova Zelândia", "Norway": "Noruega", "Panama": "Panamá",
    "Paraguay": "Paraguai", "Poland": "Polônia", "Portugal": "Portugal", "Qatar": "Catar",
    "Saudi Arabia": "Arábia Saudita", "Scotland": "Escócia", "Senegal": "Senegal",
    "Serbia": "Sérvia", "South Africa": "África do Sul", "South Korea": "Coreia do Sul",
    "Spain": "Espanha", "Sweden": "Suécia", "Switzerland": "Suíça", "Tunisia": "Tunísia",
    "Turkey": "Turquia", "Türkiye": "Turquia", "United States": "Estados Unidos",
    "Korea Republic": "Coreia do Sul", "Bosnia-H.": "Bósnia e Herzegovina",
    "USA": "Estados Unidos", "Uruguay": "Uruguai", "Uzbekistan": "Uzbequistão", "Wales": "País de Gales",
}

T, I, D, L, DT = pa.string(), pa.int64(), pa.float64(), pa.bool_(), pa.date32()


def _esquema(**colunas) -> pa.Schema:
    return pa.schema(list(colunas.items()))


_PESSOA_EQUIPE = dict(
    pessoa_id=T, pessoa=T, equipe=T, id_equipe=T, tipo_equipe=T, funcao=T, inicio=DT, fim=DT
)

# tabela gold -> (esquema, fontes de onde ela vem)
TABELAS = {
    "clubes": (_esquema(id=T, nome=T, pais=T, serie_a=L),
               ("transfermarkt", "football_data", "cartola", "openfootball", "footballcsv", "wikidata")),
    "selecoes": (_esquema(id=T, nome=T, nome_original=T, confederacao=T, ranking_fifa=I,
                          valor_eur=I), ("football_data", "transfermarkt", "statsbomb", "openfootball")),
    "jogadores": (
        _esquema(id=T, nome=T, nome_completo=T, data_nascimento=DT, nacionalidade=T, posicao=T,
                 pe=T, altura_cm=I, clube=T, id_clube=T, serie_a=L, ativo=L, valor_eur=I,
                 maior_valor_eur=I, contrato_ate=DT, empresario=T, fontes=T),
        ("transfermarkt", "football_data", "statsbomb", "cartola", "skillcorner"),
    ),
    "elencos": (_esquema(id_equipe=T, id_jogador=T, fonte=T, posicao=T),
                ("transfermarkt", "football_data", "statsbomb", "cartola")),
    "tecnicos": (
        _esquema(**_PESSOA_EQUIPE, fim_informado=L, jogos=I, vitorias=I, empates=I, derrotas=I,
                 aproveitamento=D),
        ("wikidata", *pessoas.PRIORIDADE),
    ),
    "arbitros": (
        _esquema(pessoa_id=T, nome=T, nacionalidade=T, data_nascimento=DT, fifa=L, brasileiro=L,
                 jogos=I),
        ("wikidata", *pessoas.PRIORIDADE),
    ),
    "dirigentes": (_esquema(**_PESSOA_EQUIPE), ("wikidata",)),
    "busca": (_esquema(tipo=T, id=T, nome=T, detalhe=T, chave=T, peso=D),
              ("transfermarkt", "football_data", "cartola", "statsbomb", "wikidata")),
    "resultados": (
        _esquema(data=DT, competicao=T, temporada=I, rodada=I, id_casa=T, id_fora=T, casa=T,
                 fora=T, gols_casa=I, gols_fora=I),
        ("football_data", "transfermarkt", "openfootball", "footballcsv", "statsbomb"),
    ),
    "partidas": (
        _esquema(fonte=T, partida_id=T, competicao=T, temporada=T, data=DT, fase=T, casa=T,
                 fora=T, gols_casa=I, gols_fora=I, penaltis_casa=I, penaltis_fora=I, estadio=T,
                 arbitro=T),
        ("statsbomb", "skillcorner", "metrica"),
    ),
    "eventos": (
        _esquema(partida_id=T, indice=I, periodo=I, minuto=I, segundo=I, tipo=T, clube=T,
                 id_jogador=T, jogador=T, x=D, y=D, x_fim=D, y_fim=D, id_destinatario=T,
                 resultado=T, passe_certo=L, xg=D),
        ("statsbomb",),
    ),
    "eventos_jogador": (
        _esquema(partida_id=T, id_jogador=T, jogador=T, clube=T, passes_certos=I,
                 passes_errados=I, chutes=I, gols=I, xg=D, conducoes=I, dribles=I,
                 recuperacoes=I),
        ("statsbomb",),
    ),
    "escalacoes": (
        _esquema(partida_id=T, clube=T, id_jogador=T, jogador=T, camisa=I, titular=L, posicao=T),
        ("statsbomb",),
    ),
    "cartola": (
        _esquema(id_jogador=T, apelido=T, temporada=I, rodada=I, clube=T, posicao=T, pontos=D,
                 entrou_em_campo=L, gols=I, assistencias=I, desarmes=I, defesas=I,
                 finalizacoes=I, faltas_cometidas=I, cartoes_amarelos=I, cartoes_vermelhos=I),
        ("cartola",),
    ),
    "fisico": (
        _esquema(fonte=T, partida_id=T, jogador_id=T, id_jogador=T, jogador=T, clube=T, camisa=I,
                 posicao=T, titular=L, minutos=D, distancia_km=D, distancia_alta_km=D,
                 distancia_sprint_km=D, sprints=I, vel_max_kmh=D, vel_p99_kmh=D, vel_suspeita=L,
                 x_medio=D, y_medio=D, pct_estimado=D),
        ("skillcorner", "metrica"),
    ),
    "mapa_calor": (
        _esquema(fonte=T, partida_id=T, jogador_id=T, coluna=I, linha=I, proporcao=D),
        ("skillcorner", "metrica"),
    ),
    "valores": (_esquema(id_jogador=T, data=DT, valor_eur=I, clube=T), ("transfermarkt",)),
    "transferencias": (
        _esquema(id_jogador=T, jogador=T, data=DT, temporada=T, clube_origem=T, clube_destino=T,
                 valor_transferencia_eur=D, valor_mercado_eur=D, anunciada=L, brasileira=L),
        ("transfermarkt", "wikidata"),
    ),
    "elo": (_esquema(data=DT, temporada=I, id_clube=T, nome=T, nota=D),
            ("footballcsv", "openfootball", "football_data", "transfermarkt")),
    "simulacoes": (
        _esquema(rodada=I, time=T, nome=T, pontos=I, jogos=I, titulo=D, g4=D, g6=D,
                 sul_americana=D, rebaixamento=D, pontos_esperados=D),
        ("footballcsv", "openfootball", "football_data", "transfermarkt"),
    ),
    "modelos": (_esquema(nome=T, conteudo=T),
                ("footballcsv", "openfootball", "football_data", "transfermarkt")),
    "cobertura": (_esquema(fonte=T, dado=T, quantidade=I, de=DT, ate=DT), ()),
}


class ErroPublicacao(ErroColeta):
    pass


# ---------------------------------------------------------------- gravação e limites


def gravar(pasta: Path, nome: str, dados: pd.DataFrame | None = None) -> int:
    """Grava uma tabela gold com o esquema declarado (colunas ausentes saem vazias)."""
    esquema = TABELAS[nome][0]
    dados = pd.DataFrame() if dados is None else dados
    colunas = {}
    for campo in esquema:
        valores = dados[campo.name] if campo.name in dados else pd.Series([None] * len(dados))
        lista = [None if pd.isna(v) else v for v in valores]
        if pa.types.is_date(campo.type):
            lista = [None if v is None else pd.Timestamp(v).date() for v in lista]
        elif pa.types.is_integer(campo.type):
            lista = [None if v is None else int(v) for v in lista]
        colunas[campo.name] = pa.array(lista, type=campo.type)
    pasta.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.table(colunas, schema=esquema), pasta / f"{nome}.parquet", compression="zstd"
    )
    return len(dados)


def conferir_limites(pasta: Path, total_maximo: int = LIMITE_TOTAL,
                     arquivo_maximo: int = LIMITE_ARQUIVO) -> int:
    """Bytes da pasta; erro com mensagem clara se passar de algum limite."""
    tamanhos = {a.name: a.stat().st_size for a in sorted(pasta.glob("*")) if a.is_file()}
    problemas = [
        f"{nome} tem {tamanho / MB:.3f} MB (máximo por arquivo: {arquivo_maximo / MB:.3f} MB)"
        for nome, tamanho in tamanhos.items()
        if tamanho > arquivo_maximo
    ]
    total = sum(tamanhos.values())
    if total > total_maximo:
        maiores = sorted(tamanhos, key=tamanhos.get, reverse=True)[:3]
        problemas.append(
            f"a camada gold tem {total / MB:.3f} MB (máximo: {total_maximo / MB:.3f} MB); "
            "maiores arquivos: " + ", ".join(f"{n} ({tamanhos[n] / MB:.3f} MB)" for n in maiores)
        )
    if problemas:
        raise ErroPublicacao("Camada gold grande demais: " + "; ".join(problemas) + ".")
    return total


def _manifesto(pasta: Path, linhas: dict[str, int], coleta: dict, numeros: dict) -> dict:
    arquivos = []
    for nome, (_, fontes) in TABELAS.items():
        arquivo = pasta / f"{nome}.parquet"
        arquivos.append(
            {
                "arquivo": arquivo.name,
                "fontes": {f: coleta[f] for f in fontes if f in coleta},
                "linhas": linhas[nome],
                "bytes": arquivo.stat().st_size,
                "sha256": hashlib.sha256(arquivo.read_bytes()).hexdigest(),
            }
        )
    return {
        "gerado_em": datetime.now().isoformat(timespec="seconds"),
        "fontes": coleta,
        "numeros": numeros,
        "arquivos": arquivos,
    }


# ---------------------------------------------------------------- recortes


def _universo(conexao) -> None:
    """Tabelas temporárias: clubes brasileiros no mercado e jogadores que entram no gold."""
    conexao.execute(
        f"CREATE TEMP TABLE clubes_br AS SELECT * FROM ({mercado.CLUBES_BRASILEIROS}) AS c(clube_id) "
        "WHERE clube_id IS NOT NULL"
    )
    copas = " OR ".join(
        f"(p.fonte = '{f}' AND p.competicao_id = '{c}' AND p.temporada IN "
        f"({', '.join(repr(t) for t in ts)}))"
        for f, c, ts in COPAS
    )
    conexao.execute(f"CREATE TEMP TABLE copas AS SELECT * FROM fato_partida p WHERE {copas}")
    conexao.execute(
        f"""
        CREATE TEMP TABLE universo AS
        WITH ativo AS (SELECT max(ultima_temporada) - {TEMPORADAS_ATIVAS - 1} AS desde
                       FROM dim_jogador_mercado)
        SELECT id_analistajr AS id FROM dim_jogador_mercado, ativo
          WHERE (nacionalidade = '{mercado.NACIONALIDADE}' AND ultima_temporada >= desde)
             OR (competicao_clube_id = '{mercado.BRASILEIRAO}' AND ultima_temporada >= desde)
        UNION SELECT id_analistajr FROM fato_valor_mercado
          WHERE competicao_clube_id = '{mercado.BRASILEIRAO}'
        UNION SELECT id_analistajr FROM fato_transferencia
          WHERE clube_origem_id IN (FROM clubes_br) OR clube_destino_id IN (FROM clubes_br)
        UNION SELECT id_analistajr FROM dim_jogador
          WHERE fonte IN ('statsbomb', 'cartola', 'football_data', 'skillcorner')
            AND posicao IS DISTINCT FROM 'Técnico'
        UNION SELECT a.id_analistajr FROM fato_aparicao a
          JOIN copas c ON c.fonte = a.fonte AND c.partida_id = a.partida_id
        """
    )
    conexao.execute("DELETE FROM universo WHERE id IS NULL")


def _jogadores(conexao) -> pd.DataFrame:
    return conexao.execute(
        f"""
        WITH tm AS (
            SELECT * FROM dim_jogador_mercado
            QUALIFY row_number() OVER (PARTITION BY id_analistajr ORDER BY ultima_temporada DESC) = 1
        ),
        outras AS (
            SELECT id_analistajr AS id, max(apelido) FILTER (WHERE fonte = 'cartola') AS apelido,
                   arg_min(posicao, CASE fonte WHEN 'cartola' THEN 1 WHEN 'football_data' THEN 2
                                              ELSE 3 END) AS posicao,
                   arg_min(clube_id, fonte) FILTER (WHERE fonte = 'cartola') AS clube_cartola
            FROM dim_jogador WHERE fonte <> 'transfermarkt' GROUP BY 1
        ),
        cartola_clube AS (SELECT clube_id, id_analistajr, nome FROM dim_clube WHERE fonte = 'cartola')
        SELECT u.id, coalesce(o.apelido, c.nome) AS nome,
               coalesce(tm.nome_completo, c.nome) AS nome_completo,
               coalesce(tm.data_nascimento, TRY_CAST(left(c.data_nascimento, 10) AS DATE))
                   AS data_nascimento,
               coalesce(tm.nacionalidade, c.nacionalidade) AS nacionalidade,
               coalesce(tm.posicao_detalhada, tm.posicao, o.posicao) AS posicao,
               tm.pe, tm.altura_cm,
               coalesce(dc.nome, cc.nome, tm.clube) AS clube,
               coalesce(tm.id_analistajr_clube, cc.id_analistajr) AS id_clube,
               coalesce(tm.competicao_clube_id = '{mercado.BRASILEIRAO}', false) AS serie_a,
               coalesce(tm.ultima_temporada =
                        (SELECT max(ultima_temporada) FROM dim_jogador_mercado), false) AS ativo,
               tm.valor_mercado_eur AS valor_eur, tm.maior_valor_eur, tm.contrato_ate,
               tm.empresario, c.fontes
        FROM universo u
        JOIN dim_jogador_canonico c ON c.id_analistajr = u.id
        LEFT JOIN tm ON tm.id_analistajr = u.id
        LEFT JOIN outras o ON o.id = u.id
        LEFT JOIN cartola_clube cc ON cc.clube_id = o.clube_cartola
        LEFT JOIN dim_clube_canonico dc ON dc.id_analistajr = tm.id_analistajr_clube
        ORDER BY u.id
        """
    ).df()


def _elencos(conexao) -> pd.DataFrame:
    return conexao.execute(
        """
        SELECT DISTINCT e.id_equipe, e.id_jogador, e.fonte, e.posicao FROM (
            SELECT id_analistajr_clube AS id_equipe, id_analistajr AS id_jogador,
                   'transfermarkt' AS fonte, coalesce(posicao_detalhada, posicao) AS posicao
            FROM dim_jogador_mercado
            WHERE ultima_temporada = (SELECT max(ultima_temporada) FROM dim_jogador_mercado)
            UNION ALL
            SELECT m.id_analistajr, j.id_analistajr, j.fonte, j.posicao
            FROM dim_jogador j JOIN mapa_clube m ON m.fonte = j.fonte AND m.clube_id = j.clube_id
            WHERE j.fonte IN ('football_data', 'cartola', 'statsbomb')
              AND j.posicao IS DISTINCT FROM 'Técnico'
        ) e
        WHERE e.id_equipe IS NOT NULL AND e.id_jogador IN (SELECT id FROM universo)
        QUALIFY row_number() OVER (PARTITION BY e.id_equipe, e.id_jogador, e.fonte
                                   ORDER BY e.posicao) = 1
        ORDER BY ALL
        """
    ).df()


def _resultados(conexao, caminhos: Caminhos) -> pd.DataFrame:
    """Brasileirão (a mesma base dos modelos) e Copas de 2022/2026, um jogo por linha."""
    partes = []
    try:
        jogos = base.carregar(caminhos)[0]
    except ErroColeta:
        jogos = None
    if jogos is not None:
        partes.append(
            jogos.assign(competicao="Brasileirão Série A").rename(
                columns={"casa": "id_casa", "fora": "id_fora", "casa_nome": "casa",
                         "fora_nome": "fora"}
            )
        )
    copas = conexao.execute(
        """
        SELECT fonte, data, id_analistajr_casa, id_analistajr_fora, gols_casa, gols_fora,
               clube_casa, clube_fora
        FROM copas
        """
    ).df()
    unicas = pessoas.partidas_unicas(copas) if len(copas) else copas
    if len(unicas):
        unicas = unicas.rename(
            columns={"id_analistajr_casa": "id_casa", "id_analistajr_fora": "id_fora",
                     "clube_casa": "casa", "clube_fora": "fora"}
        )
        ano = pd.to_datetime(unicas["data"]).dt.year
        partes.append(unicas.assign(competicao="Copa do Mundo " + ano.astype(str), temporada=ano))
    if not partes:
        return pd.DataFrame()
    colunas = TABELAS["resultados"][0].names
    saida = pd.concat([p.reindex(columns=colunas) for p in partes], ignore_index=True)
    return saida.sort_values(["data", "competicao", "casa"]).reset_index(drop=True)


def _equipes(conexao, resultados: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Clubes da Série A (e brasileiros com técnico ou dirigente) e seleções das Copas."""
    canonicos = conexao.execute(
        "SELECT id_analistajr AS id, tipo, nome, pais FROM dim_clube_canonico"
    ).df()
    nos_jogos = set() if resultados.empty else set(resultados["id_casa"]) | set(resultados["id_fora"])
    serie_a = {
        linha[0]
        for linha in conexao.execute(
            "SELECT DISTINCT id_analistajr FROM dim_clube_mercado WHERE competicao_id = ? "
            "AND ultima_temporada = (SELECT max(ultima_temporada) FROM dim_clube_mercado)",
            [mercado.BRASILEIRAO],
        ).fetchall()
    }
    if not resultados.empty:
        liga = resultados[resultados["competicao"] == "Brasileirão Série A"]
        if len(liga):
            atual = liga[liga["temporada"] == liga["temporada"].max()]
            serie_a = set(atual["id_casa"]) | set(atual["id_fora"])
    com_pessoas = {
        linha[0]
        for linha in conexao.execute(
            "SELECT id_analistajr_equipe FROM fato_tecnico UNION "
            "SELECT id_analistajr_equipe FROM fato_dirigente"
        ).fetchall()
    }
    brasileiros = set(canonicos.loc[canonicos["pais"].isin(["Brazil", "Brasil", "brazil"]), "id"])
    escopo = nos_jogos | serie_a | (com_pessoas & brasileiros)
    clubes = canonicos[(canonicos["tipo"] == "clube") & canonicos["id"].isin(escopo)].copy()
    clubes["serie_a"] = clubes["id"].isin(serie_a)

    selecoes = canonicos[(canonicos["tipo"] == "selecao") & canonicos["id"].isin(nos_jogos)].copy()
    extras = conexao.execute(
        "SELECT id_analistajr AS id, confederacao, ranking_fifa, valor_mercado_eur AS valor_eur "
        "FROM dim_selecao WHERE id_analistajr IS NOT NULL"
    ).df().drop_duplicates("id")
    selecoes = selecoes.merge(extras, on="id", how="left")
    selecoes["nome_original"] = selecoes["nome"]
    selecoes["nome"] = selecoes["nome"].map(lambda n: SELECOES_EM_PORTUGUES.get(n, n))
    return clubes.sort_values("id"), selecoes.sort_values("id")


def _pessoas(conexao, nomes: dict) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    mandatos = conexao.execute(
        "SELECT *, id_analistajr_equipe AS id_equipe FROM fato_tecnico ORDER BY equipe_id, inicio"
    ).df()
    partidas = conexao.execute(
        "SELECT fonte, data, id_analistajr_casa, id_analistajr_fora, gols_casa, gols_fora, arbitro "
        "FROM fato_partida"
    ).df()
    jogos = pessoas.partidas_unicas(partidas)
    if len(mandatos):
        tecnicos = pd.concat(
            [pessoas.aproveitamento(grupo, jogos) for _, grupo in mandatos.groupby("equipe_id")]
        )
    else:
        tecnicos = mandatos
    arbitros = conexao.execute("SELECT * FROM dim_arbitro ORDER BY pessoa_id").df()
    if len(arbitros):
        arbitros = pessoas.jogos_apitados(arbitros, jogos)
    dirigentes = conexao.execute(
        "SELECT *, id_analistajr_equipe AS id_equipe FROM fato_dirigente ORDER BY equipe, inicio"
    ).df()
    for tabela in (tecnicos, dirigentes):
        if len(tabela):
            tabela["equipe"] = tabela["id_equipe"].map(nomes).fillna(tabela["equipe"])
    return tecnicos, arbitros, dirigentes


def _titulares(caminhos: Caminhos, partida_id: str) -> dict:
    """{jogador_id: (titular, posição)} a partir da súmula original da StatsBomb."""
    arquivo = caminhos.raw / "statsbomb" / f"escalacoes_{partida_id}.json"
    if not arquivo.exists():
        return {}
    saida = {}
    for equipe in json.loads(arquivo.read_bytes()):
        for j in equipe["lineup"]:
            posicoes = j.get("positions") or []
            titular = any(p.get("start_reason") == "Starting XI" for p in posicoes)
            saida[str(j["player_id"])] = (titular, posicoes[0]["position"] if posicoes else None)
    return saida


def _statsbomb(conexao, caminhos: Caminhos) -> dict[str, pd.DataFrame]:
    nome_do_jogador = "coalesce(d.apelido, e.jogador)"
    eventos = conexao.execute(
        f"""
        SELECT e.partida_id, e.indice, e.periodo, e.minuto, e.segundo, e.tipo, e.clube,
               e.id_analistajr AS id_jogador, {nome_do_jogador} AS jogador, e.x, e.y,
               e.x_fim, e.y_fim, m.id_analistajr AS id_destinatario, e.resultado,
               e.passe_certo, e.xg
        FROM fato_evento e
        LEFT JOIN dim_jogador d ON d.fonte = e.fonte AND d.jogador_id = e.jogador_id
        LEFT JOIN mapa_jogador m ON m.fonte = e.fonte AND m.jogador_id = e.destinatario_id
        -- substituições não têm posição, mas marcam até quando vale a rede de passes
        WHERE e.fonte = 'statsbomb' AND (e.x IS NOT NULL OR e.tipo = 'Substituição')
        ORDER BY e.partida_id, e.indice
        """
    ).df()
    # Período 5 é a disputa de pênaltis: fica fora das somas
    agregados = conexao.execute(
        f"""
        SELECT e.partida_id, e.id_analistajr AS id_jogador, any_value({nome_do_jogador}) AS jogador,
               any_value(e.clube) AS clube,
               count(*) FILTER (WHERE e.tipo = 'Passe' AND e.passe_certo) AS passes_certos,
               count(*) FILTER (WHERE e.tipo = 'Passe' AND NOT e.passe_certo) AS passes_errados,
               count(*) FILTER (WHERE e.tipo = 'Chute') AS chutes,
               count(*) FILTER (WHERE e.tipo = 'Chute' AND e.resultado = 'Gol') AS gols,
               coalesce(sum(e.xg), 0) AS xg,
               count(*) FILTER (WHERE e.tipo = 'Condução') AS conducoes,
               count(*) FILTER (WHERE e.tipo = 'Drible') AS dribles,
               count(*) FILTER (WHERE e.tipo = 'Recuperação') AS recuperacoes
        FROM fato_evento e
        LEFT JOIN dim_jogador d ON d.fonte = e.fonte AND d.jogador_id = e.jogador_id
        WHERE e.fonte = 'statsbomb' AND e.id_analistajr IS NOT NULL AND e.periodo < 5
        GROUP BY e.partida_id, e.id_analistajr ORDER BY ALL
        """
    ).df()
    escalacoes = conexao.execute(
        """
        SELECT s.partida_id, c.nome AS clube, m.id_analistajr AS id_jogador, s.jogador_id,
               coalesce(s.apelido, s.jogador) AS jogador, s.camisa
        FROM fato_escalacao s
        LEFT JOIN mapa_jogador m ON m.fonte = s.fonte AND m.jogador_id = s.jogador_id
        LEFT JOIN dim_clube c ON c.fonte = s.fonte AND c.clube_id = s.clube_id
        WHERE s.fonte = 'statsbomb' ORDER BY s.partida_id, clube, s.camisa
        """
    ).df()
    titulares = {p: _titulares(caminhos, p) for p in escalacoes["partida_id"].unique()}
    achados = [titulares[p].get(j, (None, None))
               for p, j in zip(escalacoes["partida_id"], escalacoes["jogador_id"])]
    escalacoes["titular"] = [a[0] for a in achados]
    escalacoes["posicao"] = [a[1] for a in achados]
    return {"eventos": eventos, "eventos_jogador": agregados, "escalacoes": escalacoes}


def _mercado(conexao) -> dict[str, pd.DataFrame]:
    valores = conexao.execute(
        """
        SELECT v.id_analistajr AS id_jogador, v.data, v.valor_eur, v.clube
        FROM fato_valor_mercado v WHERE v.id_analistajr IN (SELECT id FROM universo)
        ORDER BY 1, 2
        """
    ).df()
    transferencias = conexao.execute(
        """
        SELECT id_analistajr AS id_jogador, jogador, data, temporada, clube_origem, clube_destino,
               valor_transferencia_eur, valor_mercado_eur, coalesce(anunciada, false) AS anunciada,
               coalesce(clube_origem_id IN (FROM clubes_br)
                        OR clube_destino_id IN (FROM clubes_br), false) AS brasileira
        FROM fato_transferencia WHERE id_analistajr IN (SELECT id FROM universo)
        ORDER BY 1, 3, 5, 6
        """
    ).df()
    return {"valores": valores, "transferencias": transferencias}


def _fisico(conexao) -> dict[str, pd.DataFrame]:
    fora = ", ".join(repr(f) for f in FONTES_NAO_PUBLICAVEIS)
    partidas = conexao.execute(
        f"""
        SELECT fonte, partida_id, competicao, temporada, data, fase, clube_casa AS casa,
               clube_fora AS fora, gols_casa, gols_fora, penaltis_casa, penaltis_fora,
               estadio, arbitro
        FROM fato_partida
        WHERE (fonte = 'statsbomb' OR (fonte, partida_id) IN
               (SELECT (fonte, partida_id) FROM fato_tracking_resumo))
          AND fonte NOT IN ({fora})
        ORDER BY data, fonte, partida_id
        """
    ).df()
    resumo = conexao.execute(
        f"""
        SELECT *, id_analistajr AS id_jogador FROM fato_tracking_resumo
        WHERE fonte NOT IN ({fora}) ORDER BY fonte, partida_id, jogador_id
        """
    ).df()
    calor = conexao.execute(
        f"""
        SELECT fonte, partida_id, jogador_id, coluna, linha, proporcao FROM fato_mapa_calor
        WHERE fonte NOT IN ({fora}) ORDER BY ALL
        """
    ).df()
    return {"partidas": partidas, "fisico": resumo, "mapa_calor": calor}


def _cartola(conexao) -> pd.DataFrame:
    return conexao.execute(
        """
        SELECT s.id_analistajr AS id_jogador, s.apelido, s.temporada, s.rodada, c.nome AS clube,
               s.posicao, s.pontos, s.entrou_em_campo, s.gols, s.assistencias, s.desarmes,
               s.defesas,
               coalesce(s.gols, 0) + coalesce(s.finalizacoes_na_trave, 0)
                   + coalesce(s.finalizacoes_defendidas, 0)
                   + coalesce(s.finalizacoes_para_fora, 0) AS finalizacoes,
               s.faltas_cometidas, s.cartoes_amarelos, s.cartoes_vermelhos
        FROM fato_scout_cartola s
        LEFT JOIN dim_clube c ON c.fonte = s.fonte AND c.clube_id = s.clube_id
        WHERE s.posicao IS DISTINCT FROM 'Técnico' AND s.id_analistajr IS NOT NULL
        ORDER BY 1, 3, 4
        """
    ).df()


# ---------------------------------------------------------------- modelos


def _simulacoes(jogos: pd.DataFrame, modelo: dict, caminhos: Caminhos, avisar) -> pd.DataFrame:
    """A tabela simulada a partir de cada rodada, para o app só mostrar.

    Leva alguns minutos; o resultado fica em data/modelos/ e é reaproveitado
    enquanto os jogos, o modelo e os ajustes oficiais não mudarem.
    """
    temporada = modelo["temporada"]
    ajustes = oficial.ajustes_salvos(temporada, caminhos)
    do_modelo = {k: modelo.get(k) for k in
                 ("temporada", "meia_vida_simulacao", "penalidade_mando_simulacao", "elo_simulacao")}
    chave = hashlib.sha256(
        (jogos.to_csv(index=False) + json.dumps([do_modelo, ajustes], sort_keys=True)).encode()
    ).hexdigest()
    cache = caminhos.modelos / f"simulacoes_{chave[:16]}.parquet"
    if cache.exists():
        return pd.read_parquet(cache)
    ultima = int(jogos.loc[jogos["temporada"] == temporada, "rodada"].max())
    partes = []
    for rodada in range(ultima + 1):
        avisar(f"  simulando a partir da rodada {rodada}/{ultima}...")
        previsao = treino.simular_tabela(jogos, modelo, temporada, rodada, ajustes)
        partes.append(previsao.assign(rodada=rodada))
    saida = pd.concat(partes, ignore_index=True)
    cache.parent.mkdir(parents=True, exist_ok=True)
    saida.to_parquet(cache, index=False)
    return saida


def _modelos(conexao, caminhos: Caminhos, avisar) -> dict[str, pd.DataFrame]:
    try:
        modelo = treino.carregar(caminhos)
    except ErroColeta:
        avisar("Aviso: modelo não treinado; a página Projeções ficará vazia.")
        return {}
    conteudos = [{"nome": "modelo", "conteudo": json.dumps(modelo, ensure_ascii=False)}]
    backtest = caminhos.modelos / "backtest.json"
    if backtest.exists():
        dados = json.loads(backtest.read_text(encoding="utf-8"))
        usados = ("temporadas", "metricas", "calibragem", "comparacoes")
        conteudos.append(
            {"nome": "backtest",
             "conteudo": json.dumps({k: dados[k] for k in usados if k in dados}, ensure_ascii=False)}
        )
    else:
        avisar("Aviso: sem backtest; rode `modelo backtest` para mostrar a prova do modelo.")
    historico = pd.read_parquet(caminhos.modelos / "elo_historico.parquet").rename(
        columns={"time": "id_clube"}
    )
    jogos = base.carregar(caminhos)[0]
    return {
        "modelos": pd.DataFrame(conteudos),
        "elo": historico,
        "simulacoes": _simulacoes(jogos, modelo, caminhos, avisar),
    }


# ---------------------------------------------------------------- busca e cobertura


def _busca(t: dict[str, pd.DataFrame]) -> pd.DataFrame:
    linhas = []

    def incluir(tipo, identificador, nome, detalhe, extras="", peso=0.0):
        if isinstance(nome, str) and nome:
            chave = normalizar(f"{nome} {extras}")
            linhas.append({"tipo": tipo, "id": identificador, "nome": nome, "detalhe": detalhe,
                           "chave": chave, "peso": float(peso)})

    def texto(valor) -> str:
        return valor if isinstance(valor, str) else ""

    for j in t["jogadores"].to_dict("records"):
        valor = 0.0 if pd.isna(j["valor_eur"]) else float(j["valor_eur"])
        peso = valor + (1e9 if bool(j["ativo"]) else 0.0)
        incluir("jogador", j["id"], j["nome"], texto(j["clube"]) or texto(j["nacionalidade"]),
                texto(j["nome_completo"]), peso)
    for c in t["clubes"].to_dict("records"):
        incluir("clube", c["id"], c["nome"], "Série A" if c["serie_a"] else "", "", 2e9 * c["serie_a"])
    for s in t["selecoes"].to_dict("records"):
        incluir("selecao", s["id"], s["nome"], "seleção", s["nome_original"], 3e9)
    for tipo, tabela in (("tecnico", t["tecnicos"]), ("dirigente", t["dirigentes"])):
        if len(tabela):
            ordenada = tabela.sort_values("inicio", na_position="first")
            for m in ordenada.drop_duplicates("pessoa_id", keep="last").to_dict("records"):
                incluir(tipo, m["pessoa_id"], m["pessoa"], texto(m["equipe"]))
    for a in t["arbitros"].to_dict("records"):
        incluir("arbitro", a["pessoa_id"], a["nome"], texto(a["nacionalidade"]), "", a["jogos"])
    return pd.DataFrame(linhas, columns=TABELAS["busca"][0].names)


def _cobertura(conexao, t: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """O que há de cada fonte no app (quantidade e período)."""
    linhas = conexao.execute(
        """
        SELECT fonte, 'jogos' AS dado, count(*) AS quantidade, min(data) AS de, max(data) AS ate
        FROM fato_partida GROUP BY fonte
        UNION ALL SELECT fonte, 'jogadores', count(*), NULL, NULL FROM dim_jogador GROUP BY fonte
        ORDER BY 1, 2
        """
    ).df()
    extras = []
    for nome, fonte, rotulo, coluna in (
        ("eventos", "statsbomb", "lances", None),
        ("cartola", "cartola", "atletas por rodada", None),
        ("valores", "transfermarkt", "valores de mercado", "data"),
        ("transferencias", "transfermarkt", "transferências", "data"),
        ("tecnicos", "wikidata", "mandatos de técnicos", "inicio"),
        ("arbitros", "wikidata", "árbitros", None),
        ("dirigentes", "wikidata", "dirigentes", None),
    ):
        tabela = t[nome]
        datas = tabela[coluna].dropna() if coluna and len(tabela) else []
        extras.append({"fonte": fonte, "dado": rotulo, "quantidade": len(tabela),
                       "de": min(datas) if len(datas) else None,
                       "ate": max(datas) if len(datas) else None})
    return pd.concat([linhas, pd.DataFrame(extras)], ignore_index=True)


def _coleta(conexao) -> dict:
    saida = {}
    for fonte, quando, referencia in conexao.execute(
        "SELECT fonte, max(coletado_em), max(referencia) FROM coleta GROUP BY fonte ORDER BY fonte"
    ).fetchall():
        if fonte in FONTES_NAO_PUBLICAVEIS:
            continue
        saida[fonte] = {"coletado_em": quando.date().isoformat()}
        if isinstance(referencia, date):
            saida[fonte]["referencia"] = referencia.isoformat()
    return saida


# ---------------------------------------------------------------- publicação


def publicar(caminhos: Caminhos | None = None, avisar=print, total_maximo: int = LIMITE_TOTAL,
             arquivo_maximo: int = LIMITE_ARQUIVO) -> dict:
    """Gera data/gold/ e devolve o manifesto. Se passar do limite, o gold atual é mantido."""
    caminhos = caminhos or caminhos_padrao()
    if not caminhos.banco.exists():
        raise ErroPublicacao("Não há banco de dados. Colete os dados antes (veja o README).")
    warehouse.construir(caminhos)
    with duckdb.connect(str(caminhos.banco), read_only=True) as conexao:
        if not conexao.execute("SELECT count(*) FROM dim_jogador_canonico").fetchone()[0]:
            raise ErroPublicacao("Falta cruzar as fontes. Rode: python -m analistajr entidades")
        avisar("Montando as tabelas...")
        _universo(conexao)
        t = {"jogadores": _jogadores(conexao), "elencos": _elencos(conexao),
             "cartola": _cartola(conexao)}
        t["resultados"] = _resultados(conexao, caminhos)
        t["clubes"], t["selecoes"] = _equipes(conexao, t["resultados"])
        nomes = dict(zip(t["clubes"]["id"], t["clubes"]["nome"]))
        nomes |= dict(zip(t["selecoes"]["id"], t["selecoes"]["nome"]))
        for coluna in ("casa", "fora"):
            if len(t["resultados"]):
                t["resultados"][coluna] = (
                    t["resultados"][f"id_{coluna}"].map(nomes).fillna(t["resultados"][coluna])
                )
        t["tecnicos"], t["arbitros"], t["dirigentes"] = _pessoas(conexao, nomes)
        t |= _statsbomb(conexao, caminhos) | _mercado(conexao) | _fisico(conexao)
        t |= _modelos(conexao, caminhos, avisar)
        t["busca"] = _busca(t)
        t["cobertura"] = _cobertura(conexao, t)
        coleta = _coleta(conexao)
        numeros = {
            "clubes_wikidata": conexao.execute(
                "SELECT count(*) FROM dim_clube_wikidata WHERE tipo = 'clube'"
            ).fetchone()[0]
        }

    destino = caminhos.gold
    temporaria = destino.with_name(destino.name + ".tmp")
    shutil.rmtree(temporaria, ignore_errors=True)
    try:
        linhas = {nome: gravar(temporaria, nome, t.get(nome)) for nome in TABELAS}
        manifesto = _manifesto(temporaria, linhas, coleta, numeros)
        (temporaria / "manifesto.json").write_text(
            json.dumps(manifesto, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        manifesto["total_bytes"] = conferir_limites(temporaria, total_maximo, arquivo_maximo)
        shutil.rmtree(destino, ignore_errors=True)
        temporaria.replace(destino)
    finally:
        shutil.rmtree(temporaria, ignore_errors=True)
    return manifesto
