"""Uma camada gold mínima e inventada, gravada com os mesmos esquemas do `publicar`."""

import json
from datetime import date
from pathlib import Path

import pandas as pd

from analistajr import publicar

JOGADOR, COLEGA, ARTILHEIRO = "J_um", "J_dois", "J_tres"
CLUBE, RIVAL, SELECAO = "C_azul", "C_verde", "C_brasil"

MODELO = {
    "temporada": 2026,
    "ultimo_jogo": "2026-12-02",
    "jogos": 2,
    "elo": {"k": 15, "mando": 80, "logistico": [-0.8, 0.2, 1.7]},
    "dixon_coles": {"base": 0.0, "mando": 0.3, "rho": -0.03},
    "times": {
        CLUBE: {"nome": "Azul", "ataque": 0.2, "defesa": 0.1, "desvio_mando": 0.0, "elo": 1600.0},
        RIVAL: {"nome": "Verde", "ataque": -0.1, "defesa": 0.0, "desvio_mando": 0.0, "elo": 1450.0},
    },
}
BACKTEST = {
    "temporadas": [2025, 2026],
    "metricas": [
        {"temporada": "todas", "modelo": m, "log_loss": 1.0, "brier": 0.6, "rps": 0.2, "acerto": 0.5}
        for m in ("elo", "ensemble")
    ],
    "comparacoes": [{"metrica": "log_loss", "a": "elo", "b": "ensemble", "diferenca": 0.001,
                     "ic_inferior": -0.01, "ic_superior": 0.01}],
    "calibragem": {"elo": [{"previsto": 0.5, "observado": 0.5, "ic_inferior": 0.4,
                            "ic_superior": 0.6}]},
}


def _evento(indice, tipo, jogador, nome, x, **extra):
    return {"partida_id": "1", "indice": indice, "periodo": 1, "minuto": indice, "segundo": 0,
            "tipo": tipo, "clube": "Brasil", "id_jogador": jogador, "jogador": nome, "x": x,
            "y": 40.0, "x_fim": x + 10 if x else None, "y_fim": 30.0 if x else None, **extra}


def _tabelas() -> dict[str, list[dict]]:
    jogador = {"id": JOGADOR, "nome": "João Teste", "nome_completo": "João da Silva Teste",
               "data_nascimento": date(2000, 1, 2), "nacionalidade": "Brazil",
               "posicao": "Attack", "clube": "Azul", "id_clube": CLUBE, "serie_a": True,
               "ativo": True, "valor_eur": 5_000_000, "maior_valor_eur": 8_000_000,
               "empresario": "Agência X", "fontes": "cartola,statsbomb,transfermarkt"}
    colega = {"id": COLEGA, "nome": "Pedro Colega", "nacionalidade": "Brazil", "ativo": False,
              "serie_a": False, "fontes": "statsbomb"}
    passes = [
        _evento(i, "Passe", JOGADOR, "João Teste", 40.0 + i, id_destinatario=COLEGA,
                passe_certo=True)
        for i in range(1, 5)
    ]
    mandato = {"pessoa_id": "Q1", "pessoa": "Mestre Técnico", "equipe": "Azul", "id_equipe": CLUBE,
               "tipo_equipe": "clube", "inicio": date(2025, 1, 1), "fim_informado": False,
               "jogos": 2, "vitorias": 1, "empates": 1, "derrotas": 0, "aproveitamento": 66.667}
    fisico = {"fonte": "skillcorner", "partida_id": "9", "jogador_id": "s1", "id_jogador": JOGADOR,
              "jogador": "João Teste", "clube": "Azul", "camisa": 9, "posicao": "CF",
              "titular": True, "minutos": 90.0, "distancia_km": 10.5, "distancia_alta_km": 1.0,
              "distancia_sprint_km": 0.3, "sprints": 12, "vel_max_kmh": 37.0, "vel_p99_kmh": 28.0,
              "vel_suspeita": True, "x_medio": 60.0, "y_medio": 30.0, "pct_estimado": 45.0}
    resultado = {"competicao": "Brasileirão Série A", "temporada": 2026, "id_casa": CLUBE,
                 "id_fora": RIVAL, "casa": "Azul", "fora": "Verde"}
    busca = [
        ("jogador", JOGADOR, "João Teste", "Azul", "joao teste joao da silva teste"),
        ("jogador", COLEGA, "Pedro Colega", "Brazil", "pedro colega"),
        ("clube", CLUBE, "Azul", "Série A", "azul"),
        ("selecao", SELECAO, "Brasil", "seleção", "brasil brazil"),
        ("tecnico", "Q1", "Mestre Técnico", "Azul", "mestre tecnico"),
        ("arbitro", "Q2", "Juiz Teste", "Brasil", "juiz teste"),
        ("dirigente", "Q3", "Dona Presidente", "Azul", "dona presidente"),
    ]
    return {
        "clubes": [{"id": CLUBE, "nome": "Azul", "serie_a": True},
                   {"id": RIVAL, "nome": "Verde", "serie_a": True}],
        "selecoes": [{"id": SELECAO, "nome": "Brasil", "nome_original": "Brazil"}],
        "jogadores": [jogador, colega],
        "elencos": [
            {"id_equipe": CLUBE, "id_jogador": JOGADOR, "fonte": "transfermarkt", "posicao": "CF"},
            {"id_equipe": SELECAO, "id_jogador": JOGADOR, "fonte": "statsbomb", "posicao": "CF"},
        ],
        "tecnicos": [mandato],
        "arbitros": [{"pessoa_id": "Q2", "nome": "Juiz Teste", "nacionalidade": "Brasil",
                      "fifa": True, "brasileiro": True, "jogos": 3}],
        "dirigentes": [{"pessoa_id": "Q3", "pessoa": "Dona Presidente", "equipe": "Azul",
                        "id_equipe": CLUBE, "tipo_equipe": "clube"}],
        "busca": [dict(zip(("tipo", "id", "nome", "detalhe", "chave"), b), peso=1.0) for b in busca],
        "resultados": [
            resultado | {"data": date(2026, 11, 1), "rodada": 1, "gols_casa": 2, "gols_fora": 1},
            resultado | {"data": date(2026, 12, 2), "rodada": 2, "gols_casa": 0, "gols_fora": 0},
        ],
        "partidas": [
            {"fonte": "statsbomb", "partida_id": "1", "competicao": "FIFA World Cup",
             "temporada": "2022", "data": date(2022, 12, 1), "casa": "Brasil", "fora": "França",
             "gols_casa": 1, "gols_fora": 1, "penaltis_casa": 4, "penaltis_fora": 2},
            {"fonte": "skillcorner", "partida_id": "9", "competicao": "A-League",
             "temporada": "2024/2025", "data": date(2024, 11, 30), "casa": "Azul", "fora": "Verde",
             "gols_casa": 2, "gols_fora": 0},
        ],
        "eventos": [
            *passes,
            _evento(5, "Chute", JOGADOR, "João Teste", 108.0, resultado="Gol", xg=0.4),
            _evento(6, "Substituição", COLEGA, "Pedro Colega", None),
        ],
        "eventos_jogador": [{"partida_id": "1", "id_jogador": JOGADOR, "jogador": "João Teste",
                             "clube": "Brasil", "passes_certos": 4, "passes_errados": 0,
                             "chutes": 1, "gols": 1, "xg": 0.4, "conducoes": 0, "dribles": 0,
                             "recuperacoes": 0}],
        "escalacoes": [{"partida_id": "1", "clube": "Brasil", "id_jogador": JOGADOR,
                        "jogador": "João Teste", "camisa": 9, "titular": True}],
        "cartola": [{"id_jogador": JOGADOR, "apelido": "João", "temporada": 2026, "rodada": r,
                     "clube": "Azul", "pontos": 5.5, "entrou_em_campo": True, "gols": 1,
                     "assistencias": 0} for r in (1, 2)],
        "fisico": [fisico],
        "mapa_calor": [{"fonte": "skillcorner", "partida_id": "9", "jogador_id": "s1", "coluna": 3,
                        "linha": 4, "proporcao": 1.0}],
        "valores": [{"id_jogador": JOGADOR, "data": date(a, 1, 1), "valor_eur": v, "clube": "Azul"}
                    for a, v in ((2025, 8_000_000), (2026, 5_000_000))],
        "transferencias": [{"id_jogador": JOGADOR, "jogador": "João Teste",
                            "data": date(2025, 7, 1), "clube_origem": "Verde",
                            "clube_destino": "Azul", "valor_transferencia_eur": 3_000_000.0,
                            "anunciada": False, "brasileira": True}],
        "elo": [{"data": date(2026, m, 1), "temporada": 2026, "id_clube": CLUBE, "nome": "Azul",
                 "nota": n} for m, n in ((11, 1590.0), (12, 1600.0))],
        "simulacoes": [
            {"rodada": r, "time": t, "nome": n, "pontos": 3, "jogos": 1, "titulo": p, "g4": 1.0,
             "g6": 1.0, "sul_americana": 0.0, "rebaixamento": 0.0, "pontos_esperados": 60 * p}
            for r in (0, 1, 2) for t, n, p in ((CLUBE, "Azul", 0.7), (RIVAL, "Verde", 0.3))
        ],
        "modelos": [{"nome": "modelo", "conteudo": json.dumps(MODELO)},
                    {"nome": "backtest", "conteudo": json.dumps(BACKTEST)}],
        "cobertura": [{"fonte": "statsbomb", "dado": "jogos", "quantidade": 1,
                       "de": date(2022, 12, 1), "ate": date(2022, 12, 1)}],
    }


def criar(pasta: Path, vazio: bool = False) -> Path:
    """Grava o gold sintético em `pasta`; com `vazio`, todas as tabelas sem linhas."""
    tabelas = {} if vazio else _tabelas()
    linhas = {
        nome: publicar.gravar(pasta, nome, pd.DataFrame(tabelas.get(nome, [])))
        for nome in publicar.TABELAS
    }
    coleta = {f: {"coletado_em": "2026-12-13"} for f in
              ("statsbomb", "transfermarkt", "cartola", "skillcorner", "wikidata", "openfootball")}
    manifesto = publicar._manifesto(pasta, linhas, coleta, {"clubes_wikidata": 2})
    (pasta / "manifesto.json").write_text(json.dumps(manifesto), encoding="utf-8")
    return pasta
