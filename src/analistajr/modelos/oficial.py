"""Classificação oficial (football-data.org) x soma dos resultados.

Uma diferença de pontos com o mesmo número de jogos indica punição (ou decisão
de tribunal). Ela entra como ajuste nos pontos de partida da simulação.
"""

import json

import duckdb
import pandas as pd

from analistajr.collectors.base import ErroColeta
from analistajr.collectors.football_data import URL, FootballDataCollector
from analistajr.config import Caminhos, caminhos_padrao
from analistajr.entidades import sem_uf
from analistajr.modelos import simulacao

PRIMEIRA_TEMPORADA = 2018


def buscar(temporadas: list[int], caminhos: Caminhos | None = None, coletor=None) -> dict:
    """{temporada: linhas da tabela oficial}; quem não estiver disponível fica de fora."""
    coletor = coletor or FootballDataCollector(caminhos or caminhos_padrao())
    tabelas = {}
    for ano in temporadas:
        try:
            resposta = coletor.buscar_json(
                f"{URL}/BSA/standings",
                f"BSA_{ano}_standings",
                params={"season": ano},
                headers={"X-Auth-Token": coletor.chave or ""},
                validade=6 * 3600 if ano == max(temporadas) else None,
            )
        except ErroColeta:
            continue  # o plano gratuito não dá temporadas antigas
        total = next(t for t in resposta["standings"] if t.get("type") == "TOTAL")
        tabelas[ano] = [
            {
                "clube_id": str(e["team"]["id"]),
                "nomes": [e["team"].get("name"), e["team"].get("shortName")],
                "pontos": e["points"],
                "jogos": e["playedGames"],
            }
            for e in total["table"]
        ]
    return tabelas


def identificar(linha: dict, por_id: dict, por_nome: dict, times: set) -> str | None:
    """id_analistajr do time da linha, entre os que jogaram a temporada."""
    achado = por_id.get(linha["clube_id"])
    if achado in times:
        return achado
    normas = {sem_uf(n) for n in linha["nomes"] if n}
    candidatos = [t for t in times if normas & por_nome.get(t, set())]
    return candidatos[0] if len(candidatos) == 1 else None


def comparar(jogos: pd.DataFrame, temporada: int, oficial: dict[str, dict]) -> tuple[dict, list]:
    """`oficial`: {time: {pontos, jogos}}. Devolve (ajustes de pontos, divergências)."""
    do_ano = jogos[jogos["temporada"] == temporada]
    times = sorted(set(do_ano["casa"]) | set(do_ano["fora"]))
    total = simulacao.campanha(do_ano, times)
    nomes = dict(zip(do_ano["casa"], do_ano["casa_nome"]))
    ajustes, divergencias = {}, []
    for time, (pontos, _, _, _, disputados) in zip(times, total):
        linha = oficial.get(time)
        if linha is None or (linha["pontos"] == pontos and linha["jogos"] == disputados):
            continue
        mesmo_numero = linha["jogos"] == disputados
        if mesmo_numero:
            ajustes[time] = int(linha["pontos"] - pontos)
        divergencias.append(
            {
                "temporada": temporada,
                "time": nomes.get(time, time),
                "pontos_oficiais": int(linha["pontos"]),
                "pontos_calculados": int(pontos),
                "jogos_oficiais": int(linha["jogos"]),
                "jogos_calculados": int(disputados),
                "aplicada": bool(mesmo_numero),
            }
        )
    return ajustes, divergencias


def conferir(jogos: pd.DataFrame, caminhos: Caminhos | None = None, coletor=None) -> dict:
    caminhos = caminhos or caminhos_padrao()
    temporadas = sorted(int(t) for t in jogos["temporada"].unique() if t >= PRIMEIRA_TEMPORADA)
    tabelas = buscar(temporadas, caminhos, coletor)
    with duckdb.connect(str(caminhos.banco), read_only=True) as conexao:
        mapa = conexao.execute("SELECT fonte, clube_id, nome, id_analistajr FROM mapa_clube").fetchall()
    por_id = {clube: i for fonte, clube, _, i in mapa if fonte == "football_data"}
    por_nome: dict = {}
    for _, _, nome, i in mapa:
        por_nome.setdefault(i, set()).add(sem_uf(nome))

    saida = {
        "conferidas": [],
        "sem_tabela": [t for t in temporadas if t not in tabelas],
        "nao_identificados": [],
        "ajustes": {},
        "divergencias": [],
    }
    for temporada, linhas in tabelas.items():
        do_ano = jogos[jogos["temporada"] == temporada]
        times = set(do_ano["casa"]) | set(do_ano["fora"])
        oficial = {}
        for linha in linhas:
            time = identificar(linha, por_id, por_nome, times)
            if time is None:
                saida["nao_identificados"].append(f"{temporada}: {linha['nomes'][0]}")
            else:
                oficial[time] = linha
        ajustes, divergencias = comparar(jogos, temporada, oficial)
        saida["conferidas"].append(temporada)
        saida["ajustes"][str(temporada)] = ajustes
        saida["divergencias"] += divergencias
    caminhos.modelos.mkdir(parents=True, exist_ok=True)
    (caminhos.modelos / "oficial.json").write_text(
        json.dumps(saida, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return saida


def ajustes_salvos(temporada: int, caminhos: Caminhos | None = None) -> dict:
    """Ajustes da última conferência (nenhum, se ainda não houve)."""
    arquivo = (caminhos or caminhos_padrao()).modelos / "oficial.json"
    if not arquivo.exists():
        return {}
    return json.loads(arquivo.read_text(encoding="utf-8"))["ajustes"].get(str(temporada), {})
