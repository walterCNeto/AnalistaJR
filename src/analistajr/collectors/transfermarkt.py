"""transfermarkt-datasets (dcaribou, CC0): CSVs colocados em data/manual/transfermarkt/.

Não baixa nada e nunca acessa o site do Transfermarkt. O DuckDB lê cada CSV e
grava direto em Parquet, sem carregar os arquivos grandes na memória.
"""

import json
from datetime import date
from pathlib import Path

import duckdb

from analistajr.collectors.base import Collector

BRASILEIRAO = "BRA1"

# Tudo é lido como texto e convertido aqui, para o tipo não depender da amostra
_LER = "read_csv_auto({arquivo}, header=true, all_varchar=true)"


def _id(coluna: str) -> str:
    return f"nullif({coluna}, '')"


def _inteiro(coluna: str) -> str:
    return f"CAST(TRY_CAST({coluna} AS DOUBLE) AS BIGINT)"


def _data(coluna: str) -> str:
    return f"TRY_CAST(substr({coluna}, 1, 10) AS DATE)"


# destino (tabela bronze, arquivo) -> (CSV de origem, consulta)
def _consultas(ler) -> dict:
    """`ler(nome)` devolve a expressão SQL que lê o CSV."""
    consultas = {
        ("jogadores_mercado", "snapshot"): (
            "players",
            f"""SELECT 'transfermarkt' AS fonte, player_id AS jogador_id, name AS nome,
                nullif(trim(concat_ws(' ', first_name, last_name)), '') AS nome_completo,
                {_data('date_of_birth')} AS data_nascimento,
                nullif(country_of_citizenship, '') AS nacionalidade,
                nullif(country_of_birth, '') AS pais_nascimento,
                position AS posicao, sub_position AS posicao_detalhada, foot AS pe,
                {_inteiro('height_in_cm')} AS altura_cm,
                {_id('current_club_id')} AS clube_id, current_club_name AS clube,
                current_club_domestic_competition_id AS competicao_clube_id,
                {_inteiro('last_season')} AS ultima_temporada,
                {_data('contract_expiration_date')} AS contrato_ate,
                {{empresario}} AS empresario,
                {_inteiro('market_value_in_eur')} AS valor_mercado_eur,
                {_inteiro('highest_market_value_in_eur')} AS maior_valor_eur
                FROM {ler('players')}""",
        ),
        ("jogadores", "snapshot"): (
            "players",
            f"""SELECT 'transfermarkt' AS fonte, player_id AS jogador_id, name AS nome,
                nullif(trim(concat_ws(' ', first_name, last_name)), '') AS apelido,
                position AS posicao, {_id('current_club_id')} AS clube_id,
                nullif(country_of_citizenship, '') AS nacionalidade,
                nullif(substr(date_of_birth, 1, 10), '') AS data_nascimento,
                CAST(NULL AS DOUBLE) AS preco_cartoletas, CAST(NULL AS DOUBLE) AS media_cartola
                FROM {ler('players')}""",
        ),
        ("clubes_mercado", "snapshot"): (
            "clubs",
            f"""SELECT 'transfermarkt' AS fonte, club_id AS clube_id, name AS nome,
                domestic_competition_id AS competicao_id,
                {_inteiro('last_season')} AS ultima_temporada, stadium_name AS estadio
                FROM {ler('clubs')}""",
        ),
        ("clubes", "clubes"): (
            "clubs",
            f"""SELECT 'transfermarkt' AS fonte, c.club_id AS clube_id, c.name AS nome,
                CAST(NULL AS VARCHAR) AS sigla, k.country_name AS pais, 'clube' AS tipo
                FROM {ler('clubs')} c
                LEFT JOIN {ler('competitions')} k
                  ON k.competition_id = c.domestic_competition_id""",
        ),
        ("clubes", "selecoes"): (
            "national_teams",
            f"""SELECT 'transfermarkt' AS fonte, national_team_id AS clube_id, name AS nome,
                CAST(NULL AS VARCHAR) AS sigla, country_name AS pais, 'selecao' AS tipo
                FROM {ler('national_teams')}""",
        ),
        ("selecoes", "snapshot"): (
            "national_teams",
            f"""SELECT 'transfermarkt' AS fonte, national_team_id AS clube_id, name AS nome,
                country_name AS pais, confederation AS confederacao,
                {_inteiro('fifa_ranking')} AS ranking_fifa,
                {_inteiro('total_market_value')} AS valor_mercado_eur
                FROM {ler('national_teams')}""",
        ),
        ("competicoes", "snapshot"): (
            "competitions",
            f"""SELECT 'transfermarkt' AS fonte, competition_id AS competicao_id, name AS nome,
                type AS tipo, sub_type AS subtipo, nullif(country_name, '') AS pais,
                confederation AS confederacao
                FROM {ler('competitions')}""",
        ),
        ("valores_mercado", "snapshot"): (
            "player_valuations",
            f"""SELECT 'transfermarkt' AS fonte, player_id AS jogador_id, {_data('date')} AS data,
                {_inteiro('market_value_in_eur')} AS valor_eur,
                {_id('current_club_id')} AS clube_id, current_club_name AS clube,
                player_club_domestic_competition_id AS competicao_clube_id
                FROM {ler('player_valuations')}""",
        ),
        ("transferencias", "snapshot"): (
            "transfers",
            f"""SELECT 'transfermarkt' AS fonte, player_id AS jogador_id, player_name AS jogador,
                {_data('transfer_date')} AS data, transfer_season AS temporada,
                {_id('from_club_id')} AS clube_origem_id, from_club_name AS clube_origem,
                {_id('to_club_id')} AS clube_destino_id, to_club_name AS clube_destino,
                TRY_CAST(transfer_fee AS DOUBLE) AS valor_transferencia_eur,
                TRY_CAST(market_value_in_eur AS DOUBLE) AS valor_mercado_eur,
                coalesce({_data('transfer_date')} > DATE '{{retrato}}', false) AS anunciada
                FROM {ler('transfers')}""",
        ),
        ("aparicoes", "snapshot"): (
            "appearances",
            f"""SELECT 'transfermarkt' AS fonte, game_id AS partida_id, player_id AS jogador_id,
                {_id('player_club_id')} AS clube_id, {_data('date')} AS data,
                competition_id AS competicao_id, {_inteiro('goals')} AS gols,
                {_inteiro('assists')} AS assistencias,
                {_inteiro('yellow_cards')} AS cartoes_amarelos,
                {_inteiro('red_cards')} AS cartoes_vermelhos,
                {_inteiro('minutes_played')} AS minutos
                FROM {ler('appearances')}""",
        ),
        ("game_events", "snapshot"): ("game_events", f"SELECT * FROM {ler('game_events')}"),
        ("game_lineups", "snapshot"): ("game_lineups", f"SELECT * FROM {ler('game_lineups')}"),
    }
    return consultas


# O placar do transfermarkt soma as cobranças da disputa de pênaltis: elas são
# descontadas usando os eventos "Shootout"
_PARTIDAS = """
WITH penaltis AS (
    SELECT game_id, club_id, count(*) FILTER (WHERE description LIKE '%Scored%') AS convertidos
    FROM {eventos} WHERE type = 'Shootout' GROUP BY game_id, club_id
),
disputas AS (SELECT DISTINCT game_id FROM penaltis)
SELECT 'transfermarkt' AS fonte, g.game_id AS partida_id, g.competition_id AS competicao_id,
    coalesce(k.name, g.competition_id) AS competicao, g.season AS temporada,
    TRY_CAST(substr(g.date, 1, 10) AS DATE) AS data, g.round AS rodada,
    CAST(NULL AS VARCHAR) AS fase,
    nullif(g.home_club_id, '') AS clube_casa_id, nullif(g.home_club_name, '') AS clube_casa,
    nullif(g.away_club_id, '') AS clube_fora_id, nullif(g.away_club_name, '') AS clube_fora,
    CAST(TRY_CAST(g.home_club_goals AS BIGINT) - coalesce(pc.convertidos, 0) AS BIGINT) AS gols_casa,
    CAST(TRY_CAST(g.away_club_goals AS BIGINT) - coalesce(pf.convertidos, 0) AS BIGINT) AS gols_fora,
    CASE WHEN d.game_id IS NOT NULL THEN coalesce(pc.convertidos, 0) END AS penaltis_casa,
    CASE WHEN d.game_id IS NOT NULL THEN coalesce(pf.convertidos, 0) END AS penaltis_fora,
    nullif(g.stadium, '') AS estadio, nullif(g.referee, '') AS arbitro,
    CASE WHEN TRY_CAST(g.home_club_goals AS BIGINT) IS NULL THEN 'sem placar'
         ELSE 'encerrada' END AS situacao
FROM {jogos} g
LEFT JOIN {competicoes} k ON k.competition_id = g.competition_id
LEFT JOIN disputas d ON d.game_id = g.game_id
LEFT JOIN penaltis pc ON pc.game_id = g.game_id AND pc.club_id = g.home_club_id
LEFT JOIN penaltis pf ON pf.game_id = g.game_id AND pf.club_id = g.away_club_id
"""


def _literal(caminho: Path) -> str:
    return "'" + caminho.resolve().as_posix().replace("'", "''") + "'"


class TransfermarktCollector(Collector):
    fonte = "transfermarkt"

    @property
    def pasta(self) -> Path:
        return self.caminhos.manual / "transfermarkt"

    def coletar(self) -> dict[str, int]:
        if not self.pasta.is_dir():
            print(f"Aviso: a pasta {self.pasta} não existe; nada a fazer. Veja docs/FONTES.md.")
            return {}
        arquivos = {a.stem: a for a in sorted(self.pasta.glob("*.csv"))}

        def ler(nome: str) -> str:
            return _LER.format(arquivo=_literal(arquivos[nome]))

        with duckdb.connect() as conexao:
            colunas = set()
            if "players" in arquivos:
                colunas = {
                    c[0] for c in conexao.execute(f"SELECT * FROM {ler('players')} LIMIT 0").description
                }
            empresario = (
                "nullif(agent_name, '')" if "agent_name" in colunas else "CAST(NULL AS VARCHAR)"
            )
            retrato = self._retrato(arquivos).isoformat()
            # Só monta a consulta dos CSVs que existem
            consultas = _consultas(lambda nome: ler(nome) if nome in arquivos else f"<{nome}>")
            planos = []
            for destino, (origem, sql) in consultas.items():
                necessarios = {origem} | ({"competitions"} if destino == ("clubes", "clubes") else set())
                sql = sql.replace("{empresario}", empresario).replace("{retrato}", retrato)
                planos.append((destino, necessarios, sql))
            planos.append(
                (
                    ("partidas", "snapshot"),
                    {"games", "game_events", "competitions"},
                    _PARTIDAS.format(
                        eventos=ler("game_events") if "game_events" in arquivos else "",
                        jogos=ler("games") if "games" in arquivos else "",
                        competicoes=ler("competitions") if "competitions" in arquivos else "",
                    ),
                )
            )

            total: dict[str, int] = {}
            for (tabela, nome), necessarios, sql in planos:
                faltam = sorted(necessarios - set(arquivos))
                if faltam:
                    print(f"Aviso: sem {', '.join(f + '.csv' for f in faltam)}; {tabela} ficou de fora.")
                    continue
                print(f"  {tabela}...", flush=True)
                total[tabela] = total.get(tabela, 0) + self._copiar(conexao, sql, tabela, nome)
            cobertura = self._cobertura(conexao, ler) if "competitions" in arquivos else None

        self._registrar(arquivos, cobertura)
        return total

    def _retrato(self, arquivos: dict[str, Path]) -> date:
        """Data dos CSVs: o que vem depois dela ainda não tinha acontecido."""
        if not arquivos:
            return date.today()
        return date.fromtimestamp(max(a.stat().st_mtime for a in arquivos.values()))

    def _copiar(self, conexao, sql: str, tabela: str, nome: str) -> int:
        pasta = self.caminhos.bronze / self.fonte / tabela
        pasta.mkdir(parents=True, exist_ok=True)
        destino = pasta / f"{nome}.parquet"
        temporario = pasta / f"{nome}.parquet.tmp"
        linhas = conexao.execute(
            f"COPY ({sql}) TO {_literal(temporario)} (FORMAT parquet, COMPRESSION zstd)"
        ).fetchone()[0]
        temporario.replace(destino)
        return linhas

    def _cobertura(self, conexao, ler) -> dict:
        linhas = conexao.execute(
            f"SELECT competition_id, name, type, country_name FROM {ler('competitions')} ORDER BY 1"
        ).fetchall()
        competicoes = [dict(zip(("id", "nome", "tipo", "pais"), linha)) for linha in linhas]
        tem_brasileirao = any(c["id"] == BRASILEIRAO for c in competicoes)
        print(
            f"  {len(competicoes)} competições em competitions.csv; Brasileirão Série A "
            f"({BRASILEIRAO}): {'coberto' if tem_brasileirao else 'NÃO coberto'}."
        )
        return {"brasileirao_coberto": tem_brasileirao, "competicoes": competicoes}

    def _registrar(self, arquivos: dict[str, Path], cobertura: dict | None) -> None:
        """Data do retrato (a dos CSVs) e cobertura, para o app e para a documentação."""
        if not arquivos:
            return
        pasta = self.caminhos.bronze / self.fonte
        pasta.mkdir(parents=True, exist_ok=True)
        retrato = self._retrato(arquivos)
        (pasta / "coleta.json").write_text(
            json.dumps({"referencia": retrato.isoformat()}), encoding="utf-8"
        )
        if cobertura:
            (pasta / "cobertura.json").write_text(
                json.dumps(cobertura, ensure_ascii=False, indent=2), encoding="utf-8"
            )
