"""Monte Carlo da tabela: sorteia o placar de cada jogo que falta, milhares de vezes.

Desempate: pontos, vitórias, saldo de gols, gols pró e, por fim, sorteio.

Há duas versões: a estática (forças paradas) e a dinâmica (o Elo de cada
simulação muda a cada jogo e os parâmetros vêm de um bootstrap).
"""

import numpy as np
import pandas as pd

from analistajr.modelos import base, elo, poisson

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


def _resumir(posicoes: np.ndarray, pontos: np.ndarray) -> pd.DataFrame:
    n_times = posicoes.shape[1]
    return pd.DataFrame(
        {
            "titulo": (posicoes == 1).mean(axis=0),
            "g4": (posicoes <= G4).mean(axis=0),
            "g6": (posicoes <= G6).mean(axis=0),
            "sul_americana": ((posicoes > G6) & (posicoes <= ULTIMA_SUL_AMERICANA)).mean(axis=0),
            "rebaixamento": (posicoes > n_times - REBAIXADOS).mean(axis=0),
            "pontos_esperados": pontos.mean(axis=0),
            "pontos_desvio": pontos.std(axis=0),
            "posicao_media": posicoes.mean(axis=0),
        }
    )


def _somar(totais, casa: int, fora: int, gols_casa: np.ndarray, gols_fora: np.ndarray) -> None:
    pontos, vitorias, pro, contra = totais
    for time, feitos, sofridos in ((casa, gols_casa, gols_fora), (fora, gols_fora, gols_casa)):
        ganhou = feitos > sofridos
        pontos[:, time] += 3 * ganhou + (feitos == sofridos)
        vitorias[:, time] += ganhou
        pro[:, time] += feitos
        contra[:, time] += sofridos


def simular(
    inicial: np.ndarray,
    restantes: list[tuple[int, int, np.ndarray]],
    n: int = SIMULACOES,
    semente: int = SEMENTE,
) -> pd.DataFrame:
    """Forças paradas. `inicial` vem de campanha(); `restantes` tem (mandante,
    visitante, matriz de placares)."""
    sorteador = np.random.default_rng(semente)
    n_times = len(inicial)
    totais = [np.tile(inicial[:, c], (n, 1)) for c in range(4)]
    for casa, fora, matriz in restantes:
        acumulada = np.cumsum(matriz.ravel())
        acumulada /= acumulada[-1]
        sorteados = np.searchsorted(acumulada, sorteador.random(n), side="right")
        _somar(totais, casa, fora, *np.divmod(sorteados, matriz.shape[1]))
    posicoes = classificar(*totais, sorteador.random((n, n_times)))
    return _resumir(posicoes, totais[0])


def sortear_placares(lam: np.ndarray, mu: np.ndarray, rho: np.ndarray, sorteador) -> tuple:
    """Um placar Dixon-Coles por simulação, cada uma com seus gols esperados.

    Sorteia dois Poisson e aceita com a probabilidade da correção dos placares
    baixos (amostragem por rejeição).
    """
    teto = np.maximum.reduce(
        [np.ones_like(lam), 1 - lam * mu * rho, 1 + lam * rho, 1 + mu * rho, 1 - rho]
    )
    casa, fora = np.empty(len(lam), int), np.empty(len(lam), int)
    faltam = np.arange(len(lam))
    while len(faltam):
        l, m, r = lam[faltam], mu[faltam], rho[faltam]
        x, y = sorteador.poisson(l), sorteador.poisson(m)
        tau = np.ones(len(faltam))
        tau = np.where((x == 0) & (y == 0), 1 - l * m * r, tau)
        tau = np.where((x == 0) & (y == 1), 1 + l * r, tau)
        tau = np.where((x == 1) & (y == 0), 1 + m * r, tau)
        tau = np.where((x == 1) & (y == 1), 1 - r, tau)
        aceito = sorteador.random(len(faltam)) * teto[faltam] < tau
        casa[faltam[aceito]], fora[faltam[aceito]] = x[aceito], y[aceito]
        faltam = faltam[~aceito]
    return casa, fora


def simular_dinamico(
    inicial: np.ndarray,
    partidas: list[tuple[int, int]],
    lam: np.ndarray,
    mu: np.ndarray,
    rho: np.ndarray,
    notas: np.ndarray,
    k: float,
    mando_elo: float,
    inclinacao: float,
    n: int = SIMULACOES,
    semente: int = SEMENTE,
) -> pd.DataFrame:
    """Forças que mudam e parâmetros incertos.

    `lam` e `mu` são (amostras x partidas), em ordem cronológica: cada simulação
    sorteia uma amostra do bootstrap e fica com ela. Depois de cada jogo o Elo é
    atualizado, e o quanto a diferença de notas mudou desde o início mexe nos
    gols esperados: log(lambda) sobe inclinacao/2 a cada 400 pontos, log(mu) desce.
    """
    sorteador = np.random.default_rng(semente)
    n_times = len(inicial)
    amostra = sorteador.integers(0, len(rho), n)
    rho_de_cada = rho[amostra]
    elos = np.tile(np.asarray(notas, float), (n, 1))
    totais = [np.tile(inicial[:, c], (n, 1)) for c in range(4)]
    for i, (casa, fora) in enumerate(partidas):
        mudanca = (elos[:, casa] - elos[:, fora]) - (notas[casa] - notas[fora])
        fator = np.exp(inclinacao / 2 * mudanca / 400)
        gc, gf = sortear_placares(
            lam[amostra, i] * fator, mu[amostra, i] / fator, rho_de_cada, sorteador
        )
        _somar(totais, casa, fora, gc, gf)

        saldo = np.abs(gc - gf)
        peso = np.where(saldo <= 1, 1.0, np.where(saldo == 2, 1.5, (11 + saldo) / 8))
        resultado = (np.sign(gc - gf) + 1) / 2
        esperado = 1 / (1 + 10 ** (-(elos[:, casa] + mando_elo - elos[:, fora]) / 400))
        ganho = k * peso * (resultado - esperado)
        elos[:, casa] += ganho
        elos[:, fora] -= ganho
    posicoes = classificar(*totais, sorteador.random((n, n_times)))
    return _resumir(posicoes, totais[0])


def inclinacao_do_elo(modelo, times: list, notas: np.ndarray, mando_elo: float) -> float:
    """Quanto log(gols da casa / gols de fora) muda a cada 400 pontos de Elo."""
    x, y = [], []
    for i, casa in enumerate(times):
        for j, fora in enumerate(times):
            if i != j:
                lam, mu = modelo.gols_esperados(casa, fora)
                x.append((notas[i] + mando_elo - notas[j]) / 400)
                y.append(np.log(lam / mu))
    if np.ptp(x) == 0:
        return 0.0
    return float(max(0.0, np.polyfit(x, y, 1)[0]))


class Ponto:
    """O que se sabia logo depois de uma rodada: o ponto de partida da simulação.

    Só entram como resultado conhecido os jogos disputados até o fim daquela
    rodada; o resto (inclusive adiados) é sorteado. `ajustes` são pontos tirados
    ou dados fora de campo.
    """

    def __init__(self, jogos, temporada: int, rodada: int, meia_vida: float,
                 penalidade_mando: float | None = None, ajustes: dict | None = None):
        da_temporada = jogos[jogos["temporada"] == temporada]
        if da_temporada.empty:
            raise base.ErroColeta(f"Não há jogos da temporada {temporada}.")
        self.jogos, self.temporada = jogos, temporada
        self.limite = base.fim_da_rodada(jogos, temporada, rodada)
        ja_foi = (da_temporada["data"] <= self.limite) & da_temporada["gols_casa"].notna()
        faltam = da_temporada[~ja_foi & (da_temporada["situacao"] != "cancelada")]
        faltam = faltam.sort_values(["data", "casa"])
        self.times = sorted(set(da_temporada["casa"]) | set(da_temporada["fora"]))
        indice = {t: i for i, t in enumerate(self.times)}
        self.partidas = [(indice[j.casa], indice[j.fora]) for j in faltam.itertuples()]
        self.inicial = campanha(da_temporada[ja_foi], self.times)
        for time, pontos in (ajustes or {}).items():
            if time in indice:
                self.inicial[indice[time], 0] += pontos
        self.nomes = dict(zip(da_temporada["casa"], da_temporada["casa_nome"]))
        self.treinador = poisson.Treinador(jogos, meia_vida, penalidade_mando=penalidade_mando)
        self.corte = self.limite + pd.Timedelta(days=1)
        self.modelo = self.treinador.modelo(self.corte, temporada)

    def notas_elo(self, k: float, mando: float) -> np.ndarray:
        ate = self.jogos[self.jogos["temporada"] <= self.temporada].copy()
        ate.loc[ate["data"] > self.limite, ["gols_casa", "gols_fora"]] = np.nan
        motor = elo.percorrer(ate, k, mando)[1]
        return np.array([motor.nota(t) for t in self.times])

    def _montar(self, previsao: pd.DataFrame) -> pd.DataFrame:
        previsao.insert(0, "time", self.times)
        previsao.insert(1, "nome", [self.nomes.get(t, t) for t in self.times])
        previsao.insert(2, "pontos", self.inicial[:, 0].astype(int))
        previsao.insert(3, "jogos", self.inicial[:, 4].astype(int))
        ordenada = previsao.sort_values(["pontos_esperados", "titulo"], ascending=False)
        return ordenada.reset_index(drop=True)

    def estatica(self, n: int = SIMULACOES, semente: int = SEMENTE) -> pd.DataFrame:
        restantes = [
            (c, f, self.modelo.matriz(self.times[c], self.times[f])) for c, f in self.partidas
        ]
        return self._montar(simular(self.inicial, restantes, n, semente))

    def dinamica(self, k: float, mando_elo: float, n: int = SIMULACOES,
                 amostras: int = poisson.AMOSTRAS_BOOTSTRAP, semente: int = SEMENTE) -> pd.DataFrame:
        modelos = self.treinador.amostras(self.corte, self.temporada, amostras, semente)
        gols = np.array(
            [[m.gols_esperados(self.times[c], self.times[f]) for c, f in self.partidas] for m in modelos]
        ).reshape(len(modelos), len(self.partidas), 2)
        notas = self.notas_elo(k, mando_elo)
        inclinacao = inclinacao_do_elo(self.modelo, self.times, notas, mando_elo)
        return self._montar(
            simular_dinamico(
                self.inicial, self.partidas, gols[..., 0], gols[..., 1],
                np.array([m.rho for m in modelos]), notas, k, mando_elo, inclinacao, n, semente,
            )
        )


def tabela_final(jogos: pd.DataFrame, temporada: int, ajustes: dict | None = None) -> pd.DataFrame:
    """Classificação real da temporada (desempate sem confronto direto nem cartões)."""
    da_temporada = jogos[jogos["temporada"] == temporada]
    times = sorted(set(da_temporada["casa"]) | set(da_temporada["fora"]))
    total = campanha(da_temporada, times)
    for time, pontos in (ajustes or {}).items():
        if time in times:
            total[times.index(time), 0] += pontos
    posicoes = classificar(*(total[None, :, c] for c in range(4)), np.zeros((1, len(times))))[0]
    nomes = dict(zip(da_temporada["casa"], da_temporada["casa_nome"]))
    saida = pd.DataFrame(
        {"posicao": posicoes, "time": times, "nome": [nomes.get(t, t) for t in times],
         "pontos": total[:, 0].astype(int)}
    )
    return saida.sort_values("posicao").reset_index(drop=True)
