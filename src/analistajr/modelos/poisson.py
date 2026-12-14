"""Dixon-Coles: gols de Poisson com força de ataque e defesa por time.

    gols do mandante  ~ Poisson(exp(base + ataque_casa - defesa_fora + mando))
    gols do visitante ~ Poisson(exp(base + ataque_fora - defesa_casa))

`rho` corrige a frequência dos placares baixos (0x0, 1x0, 0x1, 1x1) e jogos
antigos pesam menos: o peso cai pela metade a cada `meia_vida` dias.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import gammaln

MEIAS_VIDAS = (180, 365, 730, 1460)
# Força da penalização L2 do desvio de mando de cada clube (maior = mais perto do mando global)
PENALIDADES_MANDO = (3.0, 10.0, 30.0, 100.0)
AMOSTRAS_BOOTSTRAP = 200
MAXIMO_DE_GOLS = 10
# Puxa levemente cada força para o seu ponto de partida (média ou "recém-promovido")
PENALIDADE = 1.0
PESO_MINIMO = 1e-3


@dataclass
class Modelo:
    times: list
    base: float
    mando: float
    rho: float
    ataque: np.ndarray
    defesa: np.ndarray
    partida_ataque: float = 0.0  # força presumida de quem não tem jogos
    partida_defesa: float = 0.0
    desvio_mando: np.ndarray | None = None  # quanto o mando de cada clube foge do global

    def mando_de(self, time: str) -> float:
        if self.desvio_mando is None or time not in self.times:
            return self.mando
        return self.mando + float(self.desvio_mando[self.times.index(time)])

    def forcas(self, time: str) -> tuple[float, float]:
        if time in self.times:
            i = self.times.index(time)
            return float(self.ataque[i]), float(self.defesa[i])
        return self.partida_ataque, self.partida_defesa

    def gols_esperados(self, casa: str, fora: str) -> tuple[float, float]:
        ac, dc = self.forcas(casa)
        af, df = self.forcas(fora)
        return (
            float(np.exp(self.base + ac - df + self.mando_de(casa))),
            float(np.exp(self.base + af - dc)),
        )

    def matriz(self, casa: str, fora: str) -> np.ndarray:
        return matriz_de_placares(*self.gols_esperados(casa, fora), self.rho)


def matriz_de_placares(lam: float, mu: float, rho: float, maximo: int = MAXIMO_DE_GOLS) -> np.ndarray:
    """matriz[i, j] = chance de o mandante fazer i gols e o visitante j (soma 1)."""
    gols = np.arange(maximo + 1)
    casa = np.exp(gols * np.log(lam) - lam - gammaln(gols + 1))
    fora = np.exp(gols * np.log(mu) - mu - gammaln(gols + 1))
    m = np.outer(casa, fora)
    m[0, 0] *= 1 - lam * mu * rho
    m[0, 1] *= 1 + lam * rho
    m[1, 0] *= 1 + mu * rho
    m[1, 1] *= 1 - rho
    m = np.clip(m, 0, None)
    return m / m.sum()


def resultado_da_matriz(m: np.ndarray) -> np.ndarray:
    """[vitória do mandante, empate, vitória do visitante]."""
    return np.array([np.tril(m, -1).sum(), np.trace(m), np.triu(m, 1).sum()])


def ajustar(
    casa: np.ndarray,
    fora: np.ndarray,
    gols_casa: np.ndarray,
    gols_fora: np.ndarray,
    pesos: np.ndarray,
    n_times: int,
    priori_ataque: np.ndarray | None = None,
    priori_defesa: np.ndarray | None = None,
    penalidade: float = PENALIDADE,
    inicial: np.ndarray | None = None,
    penalidade_mando: float | None = None,
) -> np.ndarray:
    """Máxima verossimilhança ponderada. Devolve [base, mando, rho, ataques, defesas]
    e, se `penalidade_mando` for informada, mais o desvio de mando de cada time.

    `casa` e `fora` são índices de 0 a n_times - 1.
    """
    n = n_times
    por_clube = penalidade_mando is not None
    x, y = np.asarray(gols_casa, float), np.asarray(gols_fora, float)
    pa = np.zeros(n_times) if priori_ataque is None else priori_ataque
    pd_ = np.zeros(n_times) if priori_defesa is None else priori_defesa
    z00, z01 = (x == 0) & (y == 0), (x == 0) & (y == 1)
    z10, z11 = (x == 1) & (y == 0), (x == 1) & (y == 1)

    def perda(v):
        base, mando, rho = v[:3]
        ataque, defesa = v[3 : 3 + n], v[3 + n : 3 + 2 * n]
        desvio = v[3 + 2 * n :]
        log_l = base + mando + ataque[casa] - defesa[fora]
        if por_clube:
            log_l = log_l + desvio[casa]
        log_m = base + ataque[fora] - defesa[casa]
        lam, mu = np.exp(log_l), np.exp(log_m)
        tau = np.ones_like(lam)
        tau[z00] = 1 - lam[z00] * mu[z00] * rho
        tau[z01] = 1 + lam[z01] * rho
        tau[z10] = 1 + mu[z10] * rho
        tau[z11] = 1 - rho
        tau = np.clip(tau, 1e-10, None)
        valor = -np.sum(pesos * (np.log(tau) + x * log_l - lam + y * log_m - mu))
        valor += penalidade * (np.sum((ataque - pa) ** 2) + np.sum((defesa - pd_) ** 2))

        # derivadas em relação a log(lambda), log(mu) e rho
        dl, dm, dr = x - lam, y - mu, np.zeros_like(lam)
        cruzado = -lam * mu * rho / tau
        dl[z00] += cruzado[z00]
        dm[z00] += cruzado[z00]
        dr[z00] = -lam[z00] * mu[z00] / tau[z00]
        dl[z01] += lam[z01] * rho / tau[z01]
        dr[z01] = lam[z01] / tau[z01]
        dm[z10] += mu[z10] * rho / tau[z10]
        dr[z10] = mu[z10] / tau[z10]
        dr[z11] = -1 / tau[z11]
        dl, dm, dr = pesos * dl, pesos * dm, pesos * dr

        g = np.zeros_like(v)
        g[0] = -(dl.sum() + dm.sum())
        g[1] = -dl.sum()
        g[2] = -dr.sum()
        if por_clube:
            valor += penalidade_mando * np.sum(desvio**2)
            g[3 + 2 * n :] = -np.bincount(casa, dl, n) + 2 * penalidade_mando * desvio
        g[3 : 3 + n_times] = -(
            np.bincount(casa, dl, n_times) + np.bincount(fora, dm, n_times)
        ) + 2 * penalidade * (ataque - pa)
        g[3 + n : 3 + 2 * n] = (
            np.bincount(fora, dl, n_times) + np.bincount(casa, dm, n_times)
        ) + 2 * penalidade * (defesa - pd_)
        return valor, g

    if inicial is None:
        inicial = np.concatenate(([0.0, 0.25, 0.0], pa, pd_, np.zeros(n if por_clube else 0)))
    limites = [(-3, 3), (-1, 2), (-0.2, 0.2)] + [(-3, 3)] * (2 * n)
    limites += [(-1, 1)] * (n if por_clube else 0)
    v = minimize(perda, inicial, jac=True, method="L-BFGS-B", bounds=limites).x
    # Sem penalidade, base e forças não são únicas: centraliza em zero
    if penalidade == 0:
        media_a, media_d = v[3 : 3 + n].mean(), v[3 + n : 3 + 2 * n].mean()
        v[0] += media_a - media_d
        v[3 : 3 + n] -= media_a
        v[3 + n : 3 + 2 * n] -= media_d
    return v


def priori_de_promovidos(jogos: pd.DataFrame) -> tuple[float, float]:
    """Força de ataque e defesa típica de quem acabou de subir, medida no passado."""
    times = {t: set(g["casa"]) for t, g in jogos.groupby("temporada")}
    feitos = sofridos = partidas = 0.0
    for temporada, atuais in times.items():
        if temporada - 1 not in times:
            continue
        novos = atuais - times[temporada - 1]
        do_ano = jogos[(jogos["temporada"] == temporada) & jogos["gols_casa"].notna()]
        casa, fora = do_ano[do_ano["casa"].isin(novos)], do_ano[do_ano["fora"].isin(novos)]
        feitos += casa["gols_casa"].sum() + fora["gols_fora"].sum()
        sofridos += casa["gols_fora"].sum() + fora["gols_casa"].sum()
        partidas += len(casa) + len(fora)
    disputados = jogos.dropna(subset=["gols_casa"])
    if not partidas or disputados.empty:
        return 0.0, 0.0
    media = (disputados["gols_casa"].sum() + disputados["gols_fora"].sum()) / (2 * len(disputados))
    return float(np.log(feitos / partidas / media)), float(-np.log(sofridos / partidas / media))


class Treinador:
    """Refaz o ajuste em várias datas, reaproveitando a solução anterior."""

    def __init__(
        self,
        jogos: pd.DataFrame,
        meia_vida: float,
        penalidade: float = PENALIDADE,
        penalidade_mando: float | None = None,
    ):
        self.meia_vida, self.penalidade = meia_vida, penalidade
        self.penalidade_mando = penalidade_mando
        self.times = sorted(set(jogos["casa"]) | set(jogos["fora"]))
        indice = {t: i for i, t in enumerate(self.times)}
        self.jogos = jogos
        dados = jogos[jogos["gols_casa"].notna() & (jogos["situacao"] != "decidida fora de campo")]
        self.casa = dados["casa"].map(indice).to_numpy()
        self.fora = dados["fora"].map(indice).to_numpy()
        self.gols_casa = dados["gols_casa"].to_numpy(float)
        self.gols_fora = dados["gols_fora"].to_numpy(float)
        self.datas = dados["data"].to_numpy("datetime64[D]")
        self._inicial = None

    def _dados(self, corte: pd.Timestamp, temporada: int):
        """Jogos anteriores ao corte, seus pesos e o ponto de partida das forças."""
        passado = self.jogos[self.jogos["temporada"] < temporada]
        partida_a, partida_d = priori_de_promovidos(passado)
        anteriores = set(passado.loc[passado["temporada"] == temporada - 1, "casa"])
        atuais = set(self.jogos.loc[self.jogos["temporada"] == temporada, "casa"])
        novos = atuais - anteriores if anteriores else set()
        pa = np.array([partida_a if t in novos else 0.0 for t in self.times])
        pd_ = np.array([partida_d if t in novos else 0.0 for t in self.times])

        idade = (np.datetime64(corte, "D") - self.datas).astype(float)
        pesos = np.where(idade > 0, 0.5 ** (np.maximum(idade, 0) / self.meia_vida), 0.0)
        usar = pesos >= PESO_MINIMO
        linhas = [x[usar] for x in (self.casa, self.fora, self.gols_casa, self.gols_fora)]
        return linhas, pesos[usar], (pa, pd_), (partida_a, partida_d)

    def _ajustar(self, linhas, pesos, prioris, inicial):
        return ajustar(
            *linhas, pesos, len(self.times), *prioris, self.penalidade, inicial,
            self.penalidade_mando,
        )

    def _modelo(self, v: np.ndarray, partida: tuple) -> Modelo:
        n = len(self.times)
        desvio = v[3 + 2 * n :] if self.penalidade_mando is not None else None
        return Modelo(
            self.times, float(v[0]), float(v[1]), float(v[2]), v[3 : 3 + n], v[3 + n : 3 + 2 * n],
            *partida, desvio,
        )

    def modelo(self, corte: pd.Timestamp, temporada: int) -> Modelo:
        """Modelo com os jogos anteriores a `corte`, para prever a `temporada`."""
        linhas, pesos, prioris, partida = self._dados(corte, temporada)
        self._inicial = self._ajustar(linhas, pesos, prioris, self._inicial)
        return self._modelo(self._inicial, partida)

    def amostras(
        self, corte: pd.Timestamp, temporada: int, quantas: int = AMOSTRAS_BOOTSTRAP,
        semente: int = 2026,
    ) -> list[Modelo]:
        """Bootstrap: refaz o ajuste sorteando os jogos (com reposição)."""
        linhas, pesos, prioris, partida = self._dados(corte, temporada)
        central = self._ajustar(linhas, pesos, prioris, self._inicial)
        sorteador = np.random.default_rng(semente)
        total = len(pesos)
        saida = []
        for _ in range(quantas):
            vezes = np.bincount(sorteador.integers(0, total, total), minlength=total)
            saida.append(self._modelo(self._ajustar(linhas, pesos * vezes, prioris, central), partida))
        return saida
