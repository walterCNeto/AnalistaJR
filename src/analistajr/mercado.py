"""Consultas de mercado (transfermarkt-datasets) usadas pelo app."""

BRASILEIRAO = "BRA1"
NACIONALIDADE = "Brazil"

# Clubes do Brasileirão no conjunto + clubes brasileiros com ID do Transfermarkt no Wikidata
CLUBES_BRASILEIROS = f"""
    SELECT clube_id FROM dim_clube_mercado WHERE competicao_id = '{BRASILEIRAO}'
    UNION
    SELECT clube_id_transfermarkt FROM dim_clube_brasil
"""

BUSCA = """
    SELECT * FROM dim_jogador_mercado
    WHERE contains(lower(strip_accents(concat_ws(' ', nome, nome_completo))),
                   lower(strip_accents(?)))
    ORDER BY ultima_temporada DESC, valor_mercado_eur DESC NULLS LAST
    LIMIT 50
"""

TRANSFERENCIAS_DO_JOGADOR = """
    SELECT data, temporada, clube_origem, clube_destino,
           valor_transferencia_eur, valor_mercado_eur,
           CASE WHEN anunciada THEN 'anunciada' ELSE '' END AS situacao
    FROM fato_transferencia WHERE jogador_id = ? ORDER BY data DESC
"""

# Maiores transferências envolvendo clube brasileiro. As anunciadas (data depois do
# retrato) ficam fora dos totais e dos rankings
TRANSFERENCIAS_BRASILEIRAS = f"""
    WITH brasileiros AS ({CLUBES_BRASILEIROS})
    SELECT data, jogador, clube_origem, clube_destino, valor_transferencia_eur
    FROM fato_transferencia
    WHERE (clube_origem_id IN (SELECT * FROM brasileiros)
           OR clube_destino_id IN (SELECT * FROM brasileiros))
      AND NOT coalesce(anunciada, false) AND year(data) >= ?
    ORDER BY valor_transferencia_eur DESC NULLS LAST, data DESC
    LIMIT 100
"""

TOTAL_TRANSFERENCIAS_BRASILEIRAS = f"""
    WITH brasileiros AS ({CLUBES_BRASILEIROS})
    SELECT count(*) AS total FROM fato_transferencia
    WHERE (clube_origem_id IN (SELECT * FROM brasileiros)
           OR clube_destino_id IN (SELECT * FROM brasileiros))
      AND NOT coalesce(anunciada, false)
"""

VALIOSOS_BRASILEIROS = f"""
    SELECT nome, clube, posicao, data_nascimento, valor_mercado_eur
    FROM dim_jogador_mercado
    WHERE nacionalidade = '{NACIONALIDADE}'
      AND ultima_temporada = (SELECT max(ultima_temporada) FROM dim_jogador_mercado)
    ORDER BY valor_mercado_eur DESC NULLS LAST
    LIMIT 50
"""


def elencos_mais_valiosos(competicao: str | None) -> str:
    """Soma do valor de mercado do elenco da temporada mais recente de cada clube.

    Sem competição, considera todas as ligas do conjunto.
    """
    filtro = f"competicao_clube_id = '{BRASILEIRAO}'" if competicao else "competicao_clube_id IS NOT NULL"
    return f"""
        WITH atuais AS (
            SELECT * FROM dim_jogador_mercado
            WHERE {filtro}
            QUALIFY ultima_temporada = max(ultima_temporada) OVER (PARTITION BY competicao_clube_id)
        )
        SELECT coalesce(any_value(c.nome), any_value(a.clube)) AS clube,
               count(*) AS jogadores,
               count(a.valor_mercado_eur) AS com_valor,
               sum(a.valor_mercado_eur) AS valor_eur
        FROM atuais a
        LEFT JOIN dim_clube_canonico c ON c.id_analistajr = a.id_analistajr_clube
        GROUP BY a.clube_id
        ORDER BY valor_eur DESC NULLS LAST
        LIMIT 25
    """
