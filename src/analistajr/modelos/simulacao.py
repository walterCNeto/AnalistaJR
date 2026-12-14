"""Monte Carlo da tabela: sorteia o placar de cada jogo que falta, milhares de vezes.

Desempate: pontos, vitórias, saldo de gols, gols pró e, por fim, sorteio. As
forças dos times ficam paradas durante a simulação, então a incerteza real é um
pouco maior que a mostrada.
"""

import numpy as np
import pandas as pd

from analistajr.modelos import base, poisson

SIMULACOES = 10_000
SEMENTE = 2026
REBAIXADOS = 4
# Posições que dão vaga (sem contar as vagas extras das copas)
G4, G6, ULTIMA_SUL_AMERICANA = 4, 6, 12


def campanha(jogos: pd.DataFrame, times: list) -> np.ndarray:
    """Matriz (times x 5): pontos, vitórias, gols pró, gols contra, jogos."""
    indice = {t: i for i, t in enumerate(times)}
    total = np.zeros((len(times), 5))
    for j in jogos.dropna(subset=["gols_casa", "gols_fora"]).itertuples():
        for time, pro, contra in (
            (j.casa, j.gols_casa, j.gols_fora),
            (j.fora, j.gols_fora, j.gols_casa),
        ):
            vitoria, empate = pro > contra, pro == contra
            total[indice[time]] += (3 * vitoria + empate, vitoria, pro, contra, 1)
    return total


def classificar(pontos, vitorias, gols_pro, gols_contra, sorteio) -> np.ndarray:
    """Posição (1 = campeão) de cada time em cada simulação (simulações x times)."""
    chave = (
        pontos * 1e9 + vitorias * 1e6 + (gols_pro - gols_contra + 500) * 1e3 + gols_pro + sorteio
    )
    ordem = np.argsort(-chave, axis=1)
    posicoes = np.empty_like(ordem)
    linhas = np.arange(len(chave))[:, None]
    posicoes[linhas, ordem] = np.arange(1, chave.shape[1] + 1)
    return posicoes


def simular(
    inicial: np.ndarray,
    restantes: list[tuple[int, int, np.ndarray]],
    n: int = SIMULACOES,
    semente: int = SEMENTE,
) -> pd.DataFrame:
    """`inicial` vem de campanha(); `restantes` tem (mandante, visitante, matriz de placares)."""
    sorteador = np.random.default_rng(semente)
    n_times = len(inicial)
    pontos, vitorias, pro, contra = (np.tile(inicial[:, c], (n, 1)) for c in range(4))
    for casa, fora, matriz in restantes:
        acumulada = np.cumsum(matriz.ravel())
        acumulada /= acumulada[-1]
        sorteados = np.searchsorted(acumulada, sorteador.random(n), side="right")
        gc, gf = np.divmod(sorteados, matriz.shape[1])
        for time, feitos, sofridos in ((casa, gc, gf), (fora, gf, gc)):
            ganhou = feitos > sofridos
            pontos[:, time] += 3 * ganhou + (feitos == sofridos)
            vitorias[:, time] += ganhou
            pro[:, time] += feitos
            contra[:, time] += sofridos
    posicoes = classificar(pontos, vitorias, pro, contra, sorteador.random((n, n_times)))
    return pd.DataFrame(
        {
            "titulo": (posicoes == 1).mean(axis=0),
            "g4": (posicoes <= G4).mean(axis=0),
            "g6": (posicoes <= G6).mean(axis=0),
            "sul_americana": ((posicoes > G6) & (posicoes <= ULTIMA_SUL_AMERICANA)).mean(axis=0),
            "rebaixamento": (posicoes > n_times - REBAIXADOS).mean(axis=0),
            "pontos_esperados": pontos.mean(axis=0),
            "posicao_media": posicoes.mean(axis=0),
        }
    )


def simular_temporada(
    jogos: pd.DataFrame,
    temporada: int,
    rodada: int,
    meia_vida: float,
    n: int = SIMULACOES,
    semente: int = SEMENTE,
) -> pd.DataFrame:
    """Probabilidades da tabela final vistas logo depois da `rodada`.

    Só entram como resultado conhecido os jogos disputados até o fim daquela
    rodada; o resto (inclusive adiados) é sorteado com um Dixon-Coles treinado
    apenas com o que se sabia até ali.
    """
    da_temporada = jogos[jogos["temporada"] == temporada]
    if da_temporada.empty:
        raise base.ErroColeta(f"Não há jogos da temporada {temporada}.")
    limite = base.fim_da_rodada(jogos, temporada, rodada)
    conhecidos = da_temporada[(da_temporada["data"] <= limite) & da_temporada["gols_casa"].notna()]
    faltam = da_temporada[~da_temporada.index.isin(conhecidos.index)]
    faltam = faltam[faltam["situacao"] != "cancelada"]

    times = sorted(set(da_temporada["casa"]) | set(da_temporada["fora"]))
    indice = {t: i for i, t in enumerate(times)}
    treinador = poisson.Treinador(jogos, meia_vida)
    modelo = treinador.modelo(limite + pd.Timedelta(days=1), temporada)
    restantes = [(indice[j.casa], indice[j.fora], modelo.matriz(j.casa, j.fora)) for j in faltam.itertuples()]

    inicial = campanha(conhecidos, times)
    saida = simular(inicial, restantes, n, semente)
    nomes = dict(zip(da_temporada["casa"], da_temporada["casa_nome"]))
    saida.insert(0, "time", times)
    saida.insert(1, "nome", [nomes.get(t, t) for t in times])
    saida.insert(2, "pontos", inicial[:, 0].astype(int))
    saida.insert(3, "jogos", inicial[:, 4].astype(int))
    return saida.sort_values(["pontos_esperados", "titulo"], ascending=False).reset_index(drop=True)


def tabela_final(jogos: pd.DataFrame, temporada: int) -> pd.DataFrame:
    """Classificação real da temporada (desempate sem confronto direto nem cartões)."""
    da_temporada = jogos[jogos["temporada"] == temporada]
    times = sorted(set(da_temporada["casa"]) | set(da_temporada["fora"]))
    total = campanha(da_temporada, times)
    posicoes = classificar(*(total[None, :, c] for c in range(4)), np.zeros((1, len(times))))[0]
    nomes = dict(zip(da_temporada["casa"], da_temporada["casa_nome"]))
    saida = pd.DataFrame(
        {"posicao": posicoes, "time": times, "nome": [nomes.get(t, t) for t in times],
         "pontos": total[:, 0].astype(int)}
    )
    return saida.sort_values("posicao").reset_index(drop=True)
