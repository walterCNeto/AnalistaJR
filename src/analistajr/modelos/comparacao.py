"""Comparação pareada: dois modelos previram os mesmos jogos, quem errou menos?"""

import numpy as np
from scipy import stats

REAMOSTRAGENS = 5000
SEMENTE = 2026


def perda_log(p: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Log loss de cada jogo."""
    return -np.log(np.clip(p[np.arange(len(y)), y], 1e-15, 1))


def perda_rps(p: np.ndarray, y: np.ndarray) -> np.ndarray:
    """RPS de cada jogo."""
    acumulado = np.cumsum(p - np.eye(3)[y], axis=1)[:, :2]
    return (acumulado**2).sum(axis=1) / 2


def bootstrap_pareado(
    a: np.ndarray, b: np.ndarray, reamostragens: int = REAMOSTRAGENS, semente: int = SEMENTE
) -> dict:
    """Média de a - b (perdas por jogo) e IC 95% reamostrando jogos inteiros.

    Negativo = o primeiro modelo errou menos.
    """
    d = np.asarray(a, float) - np.asarray(b, float)
    sorteador = np.random.default_rng(semente)
    medias = np.empty(reamostragens)
    for inicio in range(0, reamostragens, 500):
        bloco = min(500, reamostragens - inicio)
        medias[inicio : inicio + bloco] = d[sorteador.integers(0, len(d), (bloco, len(d)))].mean(axis=1)
    baixo, alto = np.percentile(medias, [2.5, 97.5])
    return {"diferenca": float(d.mean()), "ic_inferior": float(baixo), "ic_superior": float(alto)}


def diebold_mariano(a: np.ndarray, b: np.ndarray) -> dict:
    """Teste de Diebold-Mariano (horizonte 1, correção de Harvey-Leybourne-Newbold)."""
    d = np.asarray(a, float) - np.asarray(b, float)
    n = len(d)
    desvio = d.std()
    if desvio == 0:
        return {"estatistica": 0.0, "p_valor": 1.0}
    estatistica = d.mean() / (desvio / np.sqrt(n)) * np.sqrt((n - 1) / n)
    return {"estatistica": float(estatistica), "p_valor": float(2 * stats.t.sf(abs(estatistica), n - 1))}
