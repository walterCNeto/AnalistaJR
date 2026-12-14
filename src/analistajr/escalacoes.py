"""Casa jogadores dentro da mesma súmula, quando a fonte não informa nascimento.

As partidas da StatsBomb e da SkillCorner são achadas no transfermarkt pela data
(±1 dia) e pelos dois times canônicos. Dentro de cada jogo e time, os poucos
candidatos permitem casar por nome e, quando há, número da camisa.

Onde o transfermarkt não tem escalação (Copa 2022), a súmula é montada com quem
aparece nos eventos do jogo (gols, cartões, substituições).
"""

from collections import Counter, defaultdict

from rapidfuzz import fuzz

from analistajr.config import Caminhos

FONTES_COM_SUMULA = ("statsbomb", "skillcorner")
LIMIAR_NOME = 88
LIMIAR_NOME_COM_CAMISA = 60
BONUS_CAMISA = 20


def _abreviado(a: str, b: str) -> bool:
    """"c elliott" casa com "callum elliot...": inicial e sobrenome."""
    pa, pb = a.split(), b.split()
    return len(pa) > 1 and len(pa[0]) == 1 and len(pb) > 1 and pb[0].startswith(pa[0]) and pa[1:] == pb[-len(pa) + 1 :]


def nota_do_nome(a: list[str], b: list[str]) -> float:
    """Variantes já normalizadas. Um nome de uma palavra só não basta se for apenas contido."""
    melhor = 0.0
    for x in a:
        for y in b:
            if x == y:
                return 100.0
            if _abreviado(x, y) or _abreviado(y, x):
                nota = 95.0
            else:
                nota = fuzz.token_sort_ratio(x, y)
                curto, longo = sorted((set(x.split()), set(y.split())), key=len)
                if curto <= longo:
                    nota = max(nota, 92.0 if len(curto) >= 2 else 88.0)
            melhor = max(melhor, nota)
    return melhor


def casar_sumula(origem: list[dict], destino: list[dict]) -> dict[str, str]:
    """Cada item tem id, nomes (normalizados) e camisa. Devolve {id de origem: id de destino}.

    Um casamento só vale se for o melhor, sem empate, para os dois lados.
    """
    notas = []
    for a in origem:
        for b in destino:
            nome = nota_do_nome(a["nomes"], b["nomes"])
            mesma_camisa = a.get("camisa") is not None and a.get("camisa") == b.get("camisa")
            if nome >= (LIMIAR_NOME_COM_CAMISA if mesma_camisa else LIMIAR_NOME):
                notas.append((nome + BONUS_CAMISA * mesma_camisa, a["id"], b["id"]))
    pares: dict[str, str] = {}
    usados: set[str] = set()
    for nota, origem_id, destino_id in sorted(notas, reverse=True):
        if origem_id in pares or destino_id in usados:
            continue
        empates = [
            n for n in notas
            if n[0] == nota and (n[1] == origem_id) != (n[2] == destino_id)
            and n[1] not in pares and n[2] not in usados
        ]
        if not empates:
            pares[origem_id] = destino_id
            usados.add(destino_id)
    return pares


def _jogos_em_comum(conexao) -> list[tuple]:
    """(fonte, partida_id, clube_id na fonte, game_id e club_id do transfermarkt)."""
    return conexao.execute(
        f"""
        WITH lados AS (
            SELECT fonte, partida_id, data, clube_casa_id AS clube_id, id_analistajr_casa AS time,
                   id_analistajr_fora AS rival
            FROM fato_partida
            UNION ALL
            SELECT fonte, partida_id, data, clube_fora_id, id_analistajr_fora, id_analistajr_casa
            FROM fato_partida
        )
        SELECT s.fonte, s.partida_id, s.clube_id, t.partida_id, t.clube_id
        FROM lados s JOIN lados t
          ON t.fonte = 'transfermarkt' AND t.time = s.time AND t.rival = s.rival
         AND abs(date_diff('day', s.data, t.data)) <= 1
        WHERE s.fonte IN {FONTES_COM_SUMULA}
        """
    ).fetchall()


def _sumulas_transfermarkt(conexao, caminhos: Caminhos, jogos: set[str]) -> dict:
    """{(game_id, club_id): {player_id: {nomes, camisa}}}."""
    sumulas: dict = defaultdict(dict)
    pasta = caminhos.bronze / "transfermarkt"
    conexao_ids = ",".join(f"'{j}'" for j in sorted(jogos))
    partes = []
    if any((pasta / "game_lineups").glob("*.parquet")):
        partes.append(
            f"""SELECT game_id, club_id, player_id, player_name, TRY_CAST(number AS BIGINT) AS camisa
                FROM read_parquet('{(pasta / "game_lineups").resolve().as_posix()}/*.parquet')"""
        )
    if any((pasta / "game_events").glob("*.parquet")):
        eventos = f"read_parquet('{(pasta / 'game_events').resolve().as_posix()}/*.parquet')"
        for coluna in ("player_id", "player_in_id", "player_assist_id"):
            partes.append(
                f"""SELECT game_id, club_id, {coluna} AS player_id, NULL AS player_name,
                           NULL AS camisa FROM {eventos}"""
            )
    partes.append(
        "SELECT partida_id, clube_id, jogador_id, NULL, NULL FROM fato_aparicao"
    )
    linhas = conexao.execute(
        f"""
        WITH presentes AS (
            SELECT game_id, club_id, player_id, max(player_name) AS nome, max(camisa) AS camisa
            FROM ({' UNION ALL '.join(partes)})
            WHERE game_id IN ({conexao_ids}) AND nullif(player_id, '') IS NOT NULL
            GROUP BY game_id, club_id, player_id
        )
        SELECT p.game_id, p.club_id, p.player_id, p.nome, j.nome, j.nome_completo, p.camisa
        FROM presentes p LEFT JOIN dim_jogador_mercado j ON j.jogador_id = p.player_id
        """
    ).fetchall()
    for jogo, clube, jogador, *nomes, camisa in linhas:
        sumulas[(jogo, clube)][jogador] = {"nomes": nomes, "camisa": camisa}
    return sumulas


def ligacoes(conexao, caminhos: Caminhos, normalizar) -> dict[tuple, str]:
    """{(fonte, jogador_id): player_id do transfermarkt}, pelo voto de todos os jogos."""
    pares = _jogos_em_comum(conexao)
    if not pares:
        return {}
    destino = _sumulas_transfermarkt(conexao, caminhos, {p[3] for p in pares})

    origem: dict = defaultdict(list)
    for fonte, partida, clube, jogador, nome, apelido, camisa in conexao.execute(
        f"""
        SELECT fonte, partida_id, clube_id, jogador_id, jogador, apelido, camisa
        FROM fato_escalacao WHERE fonte IN {FONTES_COM_SUMULA}
        UNION ALL
        SELECT fonte, partida_id, clube_id, jogador_id, jogador, NULL, camisa
        FROM fato_tracking_resumo WHERE fonte IN {FONTES_COM_SUMULA}
        """
    ).fetchall():
        origem[(fonte, partida, clube)].append(
            {"id": jogador, "nomes": _variantes([nome, apelido], normalizar), "camisa": camisa}
        )

    votos: dict = defaultdict(Counter)
    for fonte, partida, clube, jogo_tm, clube_tm in pares:
        candidatos = [
            {"id": i, "nomes": _variantes(d["nomes"], normalizar), "camisa": d["camisa"]}
            for i, d in destino.get((jogo_tm, clube_tm), {}).items()
        ]
        for jogador, escolhido in casar_sumula(origem.get((fonte, partida, clube), []), candidatos).items():
            votos[(fonte, jogador)][escolhido] += 1

    resultado = {}
    for chave, contagem in votos.items():
        (primeiro, quantos), *resto = contagem.most_common(2)
        if not resto or resto[0][1] < quantos:  # empate entre dois: não arrisca
            resultado[chave] = primeiro
    return resultado


def _variantes(nomes: list, normalizar) -> list[str]:
    return [v for v in dict.fromkeys(normalizar(n) for n in nomes if n) if v]
