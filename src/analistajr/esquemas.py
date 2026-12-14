"""Formato das tabelas bronze. Toda fonte grava as mesmas colunas."""

import pyarrow as pa

TEXTO, INTEIRO, DECIMAL, LOGICO, DATA = (
    pa.string(),
    pa.int64(),
    pa.float64(),
    pa.bool_(),
    pa.date32(),
)

# Código do Cartola -> nome da coluna
SCOUTS = {
    "G": "gols",
    "A": "assistencias",
    "FT": "finalizacoes_na_trave",
    "FD": "finalizacoes_defendidas",
    "FF": "finalizacoes_para_fora",
    "FS": "faltas_sofridas",
    "PS": "penaltis_sofridos",
    "PP": "penaltis_perdidos",
    "I": "impedimentos",
    "V": "vitorias",
    "DP": "penaltis_defendidos",
    "SG": "jogos_sem_sofrer_gol",
    "DE": "defesas",
    "DS": "desarmes",
    "FC": "faltas_cometidas",
    "PC": "penaltis_cometidos",
    "GC": "gols_contra",
    "GS": "gols_sofridos",
    "CA": "cartoes_amarelos",
    "CV": "cartoes_vermelhos",
}

ESQUEMAS = {
    "partidas": pa.schema(
        [
            ("fonte", TEXTO),
            ("partida_id", TEXTO),
            ("competicao_id", TEXTO),
            ("competicao", TEXTO),
            ("temporada", TEXTO),
            ("data", DATA),
            ("rodada", TEXTO),
            ("fase", TEXTO),
            ("clube_casa_id", TEXTO),
            ("clube_casa", TEXTO),
            ("clube_fora_id", TEXTO),
            ("clube_fora", TEXTO),
            ("gols_casa", INTEIRO),
            ("gols_fora", INTEIRO),
            ("penaltis_casa", INTEIRO),
            ("penaltis_fora", INTEIRO),
            ("estadio", TEXTO),
            ("arbitro", TEXTO),
            ("situacao", TEXTO),
        ]
    ),
    "clubes": pa.schema(
        [
            ("fonte", TEXTO),
            ("clube_id", TEXTO),
            ("nome", TEXTO),
            ("sigla", TEXTO),
            ("pais", TEXTO),
            ("tipo", TEXTO),  # "clube" ou "selecao"; vazio quando a fonte não diz
        ]
    ),
    "jogadores": pa.schema(
        [
            ("fonte", TEXTO),
            ("jogador_id", TEXTO),
            ("nome", TEXTO),
            ("apelido", TEXTO),
            ("posicao", TEXTO),
            ("clube_id", TEXTO),
            ("nacionalidade", TEXTO),
            ("data_nascimento", TEXTO),
            ("preco_cartoletas", DECIMAL),
            ("media_cartola", DECIMAL),
        ]
    ),
    "eventos": pa.schema(
        [
            ("fonte", TEXTO),
            ("partida_id", TEXTO),
            ("evento_id", TEXTO),
            ("indice", INTEIRO),
            ("periodo", INTEIRO),
            ("minuto", INTEIRO),
            ("segundo", INTEIRO),
            ("tipo", TEXTO),
            ("clube_id", TEXTO),
            ("clube", TEXTO),
            ("jogador_id", TEXTO),
            ("jogador", TEXTO),
            ("x", DECIMAL),
            ("y", DECIMAL),
            ("x_fim", DECIMAL),
            ("y_fim", DECIMAL),
            ("destinatario_id", TEXTO),
            ("destinatario", TEXTO),
            ("resultado", TEXTO),
            ("passe_certo", LOGICO),
            ("xg", DECIMAL),
        ]
    ),
    # Rastreamento (fase 2)
    "escalacoes_tracking": pa.schema(
        [
            ("fonte", TEXTO),
            ("partida_id", TEXTO),
            ("jogador_id", TEXTO),
            ("jogador", TEXTO),
            ("clube_id", TEXTO),
            ("clube", TEXTO),
            ("lado", TEXTO),
            ("camisa", INTEIRO),
            ("posicao", TEXTO),
            ("titular", LOGICO),
        ]
    ),
    "tracking_resumo": pa.schema(
        [
            ("fonte", TEXTO),
            ("partida_id", TEXTO),
            ("jogador_id", TEXTO),
            ("jogador", TEXTO),
            ("clube_id", TEXTO),
            ("clube", TEXTO),
            ("lado", TEXTO),
            ("camisa", INTEIRO),
            ("posicao", TEXTO),
            ("titular", LOGICO),
            ("minutos", DECIMAL),
            ("distancia_km", DECIMAL),
            ("distancia_alta_km", DECIMAL),
            ("distancia_sprint_km", DECIMAL),
            ("sprints", INTEIRO),
            ("vel_max_kmh", DECIMAL),
            ("vel_p99_kmh", DECIMAL),
            ("vel_suspeita", LOGICO),
            ("x_medio", DECIMAL),
            ("y_medio", DECIMAL),
            ("pct_estimado", DECIMAL),
        ]
    ),
    "mapa_calor": pa.schema(
        [
            ("fonte", TEXTO),
            ("partida_id", TEXTO),
            ("jogador_id", TEXTO),
            ("clube_id", TEXTO),
            ("coluna", INTEIRO),
            ("linha", INTEIRO),
            ("proporcao", DECIMAL),
        ]
    ),
    # Quem estava na súmula de cada jogo (usado no cruzamento de jogadores)
    "escalacoes": pa.schema(
        [
            ("fonte", TEXTO),
            ("partida_id", TEXTO),
            ("jogador_id", TEXTO),
            ("jogador", TEXTO),
            ("apelido", TEXTO),
            ("clube_id", TEXTO),
            ("camisa", INTEIRO),
        ]
    ),
    "scouts": pa.schema(
        [
            ("fonte", TEXTO),
            ("temporada", INTEIRO),
            ("rodada", INTEIRO),
            ("jogador_id", TEXTO),
            ("apelido", TEXTO),
            ("clube_id", TEXTO),
            ("posicao", TEXTO),
            ("pontos", DECIMAL),
            ("entrou_em_campo", LOGICO),
        ]
        + [(coluna, INTEIRO) for coluna in SCOUTS.values()]
    ),
    # Mercado (fase 3, transfermarkt-datasets)
    "jogadores_mercado": pa.schema(
        [
            ("fonte", TEXTO),
            ("jogador_id", TEXTO),
            ("nome", TEXTO),
            ("nome_completo", TEXTO),
            ("data_nascimento", DATA),
            ("nacionalidade", TEXTO),
            ("pais_nascimento", TEXTO),
            ("posicao", TEXTO),
            ("posicao_detalhada", TEXTO),
            ("pe", TEXTO),
            ("altura_cm", INTEIRO),
            ("clube_id", TEXTO),
            ("clube", TEXTO),
            ("competicao_clube_id", TEXTO),
            ("ultima_temporada", INTEIRO),
            ("contrato_ate", DATA),
            ("empresario", TEXTO),
            ("valor_mercado_eur", INTEIRO),
            ("maior_valor_eur", INTEIRO),
        ]
    ),
    "clubes_mercado": pa.schema(
        [
            ("fonte", TEXTO),
            ("clube_id", TEXTO),
            ("nome", TEXTO),
            ("competicao_id", TEXTO),
            ("ultima_temporada", INTEIRO),
            ("estadio", TEXTO),
        ]
    ),
    "selecoes": pa.schema(
        [
            ("fonte", TEXTO),
            ("clube_id", TEXTO),
            ("nome", TEXTO),
            ("pais", TEXTO),
            ("confederacao", TEXTO),
            ("ranking_fifa", INTEIRO),
            ("valor_mercado_eur", INTEIRO),
        ]
    ),
    "competicoes": pa.schema(
        [
            ("fonte", TEXTO),
            ("competicao_id", TEXTO),
            ("nome", TEXTO),
            ("tipo", TEXTO),
            ("subtipo", TEXTO),
            ("pais", TEXTO),
            ("confederacao", TEXTO),
        ]
    ),
    "valores_mercado": pa.schema(
        [
            ("fonte", TEXTO),
            ("jogador_id", TEXTO),
            ("data", DATA),
            ("valor_eur", INTEIRO),
            ("clube_id", TEXTO),
            ("clube", TEXTO),
            ("competicao_clube_id", TEXTO),
        ]
    ),
    "transferencias": pa.schema(
        [
            ("fonte", TEXTO),
            ("jogador_id", TEXTO),
            ("jogador", TEXTO),
            ("data", DATA),
            ("temporada", TEXTO),
            ("clube_origem_id", TEXTO),
            ("clube_origem", TEXTO),
            ("clube_destino_id", TEXTO),
            ("clube_destino", TEXTO),
            ("valor_transferencia_eur", DECIMAL),
            ("valor_mercado_eur", DECIMAL),
            ("anunciada", LOGICO),  # data posterior ao retrato: ainda não aconteceu
        ]
    ),
    "aparicoes": pa.schema(
        [
            ("fonte", TEXTO),
            ("partida_id", TEXTO),
            ("jogador_id", TEXTO),
            ("clube_id", TEXTO),
            ("data", DATA),
            ("competicao_id", TEXTO),
            ("gols", INTEIRO),
            ("assistencias", INTEIRO),
            ("cartoes_amarelos", INTEIRO),
            ("cartoes_vermelhos", INTEIRO),
            ("minutos", INTEIRO),
        ]
    ),
    # Pessoas (fase 3, Wikidata)
    "clubes_brasil_tm": pa.schema(
        [("fonte", TEXTO), ("clube_id_transfermarkt", TEXTO), ("wikidata_id", TEXTO), ("nome", TEXTO)]
    ),
    "clubes_wikidata": pa.schema(
        [
            ("fonte", TEXTO),
            ("clube_id", TEXTO),
            ("nome", TEXTO),
            ("tipo", TEXTO),
            ("clube_id_transfermarkt", TEXTO),
        ]
    ),
    "tecnicos": pa.schema(
        [
            ("fonte", TEXTO),
            ("equipe_id", TEXTO),
            ("equipe", TEXTO),
            ("tipo_equipe", TEXTO),
            ("pessoa_id", TEXTO),
            ("pessoa", TEXTO),
            ("funcao", TEXTO),
            ("inicio", DATA),
            ("fim", DATA),
        ]
    ),
    "dirigentes": pa.schema(
        [
            ("fonte", TEXTO),
            ("equipe_id", TEXTO),
            ("equipe", TEXTO),
            ("tipo_equipe", TEXTO),
            ("pessoa_id", TEXTO),
            ("pessoa", TEXTO),
            ("funcao", TEXTO),
            ("inicio", DATA),
            ("fim", DATA),
        ]
    ),
    "arbitros": pa.schema(
        [
            ("fonte", TEXTO),
            ("pessoa_id", TEXTO),
            ("nome", TEXTO),
            ("nacionalidade", TEXTO),
            ("data_nascimento", DATA),
            ("fifa", LOGICO),
            ("brasileiro", LOGICO),
        ]
    ),
}
