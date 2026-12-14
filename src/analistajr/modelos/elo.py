"""Elo com vantagem de mando e ajuste por saldo de gols.

O Elo dá uma nota a cada time. Para virar probabilidades de vitória, empate e
derrota, a diferença de notas passa por um modelo logístico ordenado, ajustado
só com jogos anteriores.
"""

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit

NOTA_INICIAL = 1500.0
GRADE_K = (10, 15, 20, 25, 30, 40)
GRADE_MANDO = (40, 60, 80, 100, 120)
# As primeiras temporadas servem para as notas se acomodarem
TEMPORADAS_DE_AQUECIMENTO = 2


def multiplicador(saldo: int) -> float:
    """Goleada pesa mais (fórmula do World Football Elo)."""
    saldo = abs(saldo)
    if saldo <= 1:
        return 1.0
    return 1.5 if saldo == 2 else (11 + saldo) / 8


def esperado(nota_casa: float, nota_fora: float, mando: float) -> float:
    """Pontuação esperada do mandante (vitória = 1, empate = 0,5)."""
    return 1 / (1 + 10 ** (-(nota_casa + mando - nota_fora) / 400))


class Elo:
    def __init__(self, k: float, mando: float):
        self.k, self.mando = k, mando
        self.notas: dict[str, float] = {}
        self.times_da_temporada: set[str] = set()
        self.temporada: int | None = None

    def nota(self, time: str) -> float:
        return self.notas.get(time, NOTA_INICIAL)

    def nova_temporada(self, temporada: int, times: set[str]) -> None:
        """Quem sobe herda a nota média de quem saiu (a lista de times é pública
        antes do campeonato)."""
        if self.temporada is not None:
            sairam = [self.nota(t) for t in self.times_da_temporada - times]
            if sairam:
                media = sum(sairam) / len(sairam)
                for time in times - self.times_da_temporada:
                    self.notas[time] = media
        self.temporada, self.times_da_temporada = temporada, set(times)

    def atualizar(self, casa: str, fora: str, gols_casa: int, gols_fora: int) -> float:
        saldo = int(gols_casa - gols_fora)
        resultado = 1.0 if saldo > 0 else 0.0 if saldo < 0 else 0.5
        ganho = self.k * multiplicador(saldo) * (resultado - esperado(self.nota(casa), self.nota(fora), self.mando))
        self.notas[casa] = self.nota(casa) + ganho
        self.notas[fora] = self.nota(fora) - ganho
        return ganho


def percorrer(jogos: pd.DataFrame, k: float, mando: float, corte: pd.Series | None = None):
    """Devolve (diferença de notas antes de cada jogo, motor final, histórico).

    A diferença de cada jogo usa apenas partidas anteriores ao corte dele (por
    padrão, a própria data). O histórico tem a nota dos dois times depois de
    cada partida disputada.
    """
    corte = jogos["data"] if corte is None else corte
    times = {
        t: set(g["casa"]) | set(g["fora"]) for t, g in jogos.groupby("temporada")
    }
    disputados = jogos[jogos["gols_casa"].notna() & (jogos["situacao"] != "decidida fora de campo")]
    disputados = disputados.sort_values("data", kind="stable")
    motor = Elo(k, mando)
    diferencas = np.zeros(len(jogos))
    historico, proximo = [], 0
    linhas = list(disputados[["data", "temporada", "casa", "fora", "gols_casa", "gols_fora"]].itertuples(index=False))

    def avancar_temporada(temporada: int) -> None:
        for t in sorted(times):
            if t <= temporada and (motor.temporada is None or t > motor.temporada):
                motor.nova_temporada(t, times[t])

    def aplicar_ate(limite) -> None:
        nonlocal proximo
        while proximo < len(linhas) and linhas[proximo].data < limite:
            j = linhas[proximo]
            avancar_temporada(j.temporada)
            motor.atualizar(j.casa, j.fora, j.gols_casa, j.gols_fora)
            historico.append((j.data, j.temporada, j.casa, motor.nota(j.casa)))
            historico.append((j.data, j.temporada, j.fora, motor.nota(j.fora)))
            proximo += 1

    posicoes = np.argsort(corte.to_numpy(), kind="stable")
    temporadas, casas, foras = jogos["temporada"].to_numpy(), jogos["casa"].to_numpy(), jogos["fora"].to_numpy()
    limites = corte.to_numpy()
    for i in posicoes:
        aplicar_ate(pd.Timestamp(limites[i]))
        avancar_temporada(temporadas[i])
        diferencas[i] = motor.nota(casas[i]) + mando - motor.nota(foras[i])
    aplicar_ate(pd.Timestamp.max)
    return diferencas, motor, pd.DataFrame(historico, columns=["data", "temporada", "time", "nota"])


def _probabilidades(parametros: np.ndarray, diferencas: np.ndarray) -> np.ndarray:
    c1, log_largura, b = parametros
    x = np.asarray(diferencas, float) / 400
    fora = expit(c1 - b * x)
    fora_ou_empate = expit(c1 + np.exp(log_largura) - b * x)
    return np.column_stack([1 - fora_ou_empate, fora_ou_empate - fora, fora])


def ajustar_logistico(diferencas: np.ndarray, resultados: np.ndarray) -> np.ndarray:
    """Parâmetros que dão a menor log loss. Resultado: 0 casa, 1 empate, 2 fora."""
    linhas = np.arange(len(resultados))

    def perda(parametros):
        p = _probabilidades(parametros, diferencas)[linhas, resultados]
        return -np.log(np.clip(p, 1e-12, None)).mean()

    return minimize(perda, np.array([-1.0, 0.0, 2.0]), method="BFGS").x


def probabilidades(parametros, diferencas) -> np.ndarray:
    """Matriz (jogos x 3) com as chances de casa, empate e fora."""
    return _probabilidades(np.asarray(parametros, float), diferencas)


def escolher_parametros(jogos: pd.DataFrame, resultados: np.ndarray, treino: np.ndarray) -> dict:
    """K e mando com menor log loss nas temporadas de treino (`treino` é uma máscara)."""
    primeiras = sorted(jogos["temporada"].unique())[:TEMPORADAS_DE_AQUECIMENTO]
    avaliados = treino & ~jogos["temporada"].isin(primeiras).to_numpy()
    if not avaliados.any():
        avaliados = treino
    dados = jogos[treino]
    melhor = None
    posicoes = np.flatnonzero(avaliados[treino])
    for k in GRADE_K:
        for mando in GRADE_MANDO:
            diferencas = percorrer(dados, k, mando)[0][posicoes]
            ajuste = ajustar_logistico(diferencas, resultados[avaliados])
            p = probabilidades(ajuste, diferencas)[np.arange(len(posicoes)), resultados[avaliados]]
            perda = float(-np.log(np.clip(p, 1e-12, None)).mean())
            if melhor is None or perda < melhor["log_loss_treino"]:
                melhor = {"k": k, "mando": mando, "logistico": ajuste.tolist(), "log_loss_treino": perda}
    return melhor
