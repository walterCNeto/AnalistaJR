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
}
