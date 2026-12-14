"""Contas sobre técnicos e árbitros a partir das partidas já cruzadas."""

from datetime import date

import pandas as pd

from analistajr.entidades import normalizar

# Quando duas fontes têm o mesmo jogo, vale a primeira desta lista
PRIORIDADE = ("football_data", "openfootball", "statsbomb", "transfermarkt")
# Sem data de fim e sem sucessor, um mandato só é tido como atual se for recente
INICIO_MINIMO_DE_MANDATO_ABERTO = date(2020, 1, 1)
_AUXILIARES = ("assist", "auxiliar")


def partidas_unicas(partidas: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por jogo, mesmo que ele apareça em várias fontes.

    É o mesmo jogo quando os dois times são iguais e as datas diferem em até um
    dia (fuso). Partidas sem time cruzado ou sem data ficam de fora.
    """
    jogos = partidas.dropna(subset=["id_analistajr_casa", "id_analistajr_fora", "data"]).copy()
    jogos["data"] = pd.to_datetime(jogos["data"])
    times = ["id_analistajr_casa", "id_analistajr_fora"]
    jogos = jogos.sort_values(times + ["data"])
    intervalo = jogos.groupby(times)["data"].diff()
    jogos["jogo"] = (intervalo.isna() | (intervalo > pd.Timedelta(days=1))).cumsum()
    ordem = {fonte: i for i, fonte in enumerate(PRIORIDADE)}
    jogos["ordem"] = jogos["fonte"].map(ordem).fillna(len(ordem))
    # first() pega, em cada coluna, o primeiro valor preenchido na ordem das fontes
    return jogos.sort_values(["jogo", "ordem"]).groupby("jogo", as_index=False).first()


def eh_auxiliar(funcao) -> bool:
    return isinstance(funcao, str) and any(t in funcao.lower() for t in _AUXILIARES)


def fim_dos_mandatos(mandatos: pd.DataFrame, hoje: date | None = None) -> pd.DataFrame:
    """Acrescenta `ate` (último dia contado) e `fim_informado` a cada mandato.

    Sem data de fim, o mandato vai até o começo do próximo técnico da equipe; se
    não houver próximo, até hoje, desde que tenha começado a partir de 2020.
    """
    hoje = hoje or date.today()
    saida = mandatos.copy()
    inicios = pd.to_datetime(saida["inicio"])
    titulares = ~saida["funcao"].map(eh_auxiliar)
    ate, informado = [], []
    for indice, mandato in saida.iterrows():
        inicio, fim = inicios[indice], pd.to_datetime(mandato["fim"])
        informado.append(not pd.isna(fim))
        if pd.isna(inicio) or not titulares[indice]:
            ate.append(pd.NaT)
        elif not pd.isna(fim):
            ate.append(fim)
        else:
            depois = inicios[
                titulares & (saida["equipe_id"] == mandato["equipe_id"]) & (inicios > inicio)
            ]
            if len(depois):
                ate.append(depois.min() - pd.Timedelta(days=1))
            elif inicio.date() >= INICIO_MINIMO_DE_MANDATO_ABERTO:
                ate.append(pd.Timestamp(hoje))
            else:
                ate.append(pd.NaT)
    saida["ate"], saida["fim_informado"] = ate, informado
    return saida


def aproveitamento(mandatos: pd.DataFrame, partidas: pd.DataFrame, hoje: date | None = None) -> pd.DataFrame:
    """Jogos, vitórias, empates, derrotas e % de pontos em cada mandato.

    `partidas` deve vir de partidas_unicas(). Disputa de pênaltis conta como empate.
    """
    saida = fim_dos_mandatos(mandatos, hoje)
    jogos = partidas.dropna(subset=["gols_casa", "gols_fora"])
    contas = []
    for _, mandato in saida.iterrows():
        equipe = mandato["id_analistajr_equipe"]
        vazio = {"jogos": 0, "vitorias": 0, "empates": 0, "derrotas": 0, "aproveitamento": None}
        if pd.isna(mandato["ate"]) or pd.isna(equipe):
            contas.append(vazio)
            continue
        periodo = jogos[jogos["data"].between(pd.to_datetime(mandato["inicio"]), mandato["ate"])]
        casa = periodo[periodo["id_analistajr_casa"] == equipe]
        fora = periodo[periodo["id_analistajr_fora"] == equipe]
        saldo = pd.concat([casa["gols_casa"] - casa["gols_fora"], fora["gols_fora"] - fora["gols_casa"]])
        total = len(saldo)
        vitorias, empates = int((saldo > 0).sum()), int((saldo == 0).sum())
        contas.append(
            {
                "jogos": total,
                "vitorias": vitorias,
                "empates": empates,
                "derrotas": total - vitorias - empates,
                "aproveitamento": 100 * (3 * vitorias + empates) / (3 * total) if total else None,
            }
        )
    return saida.join(pd.DataFrame(contas, index=saida.index))


def jogos_apitados(arbitros: pd.DataFrame, partidas: pd.DataFrame) -> pd.DataFrame:
    """Conta os jogos de cada árbitro pelo nome (sem acentos nem maiúsculas)."""
    com_nome = partidas.dropna(subset=["arbitro"])
    contagem = com_nome["arbitro"].map(normalizar).value_counts()
    saida = arbitros.copy()
    saida["jogos"] = saida["nome"].map(normalizar).map(contagem).fillna(0).astype(int)
    return saida.sort_values(["jogos", "nome"], ascending=[False, True])
