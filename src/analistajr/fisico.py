"""Métricas físicas calculadas a partir do rastreamento (tracking).

Entrada: "quadros" no formato único dos coletores, um por jogador e instante:
frame, periodo, tempo_s (desde o início do período), jogador_id, x, y
(metros, origem no canto, campo de 105 x 68) e detectado (False quando a fonte
estimou a posição).
"""

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from analistajr.collectors.base import ErroColeta, salvar_parquet
from analistajr.config import Caminhos, caminhos_padrao

COMPRIMENTO, LARGURA = 105.0, 68.0

ALTA_INTENSIDADE_KMH = 19.8
SPRINT_KMH = 25.2
SPRINT_DURACAO_MINIMA_S = 1.0
# Ninguém corre a mais de 12 m/s (43,2 km/h): é erro de rastreamento e é descartado
VELOCIDADE_MAXIMA_MS = 12.0
# Média móvel aplicada à velocidade (em x e em y) para tirar o tremor da posição
JANELA_SUAVIZACAO_S = 0.7
# Buraco até este tamanho (bola parada, replay) é preenchido em linha reta na
# distância total. Acima disso, considera-se que o jogador saiu do campo.
LACUNA_MAXIMA_S = 180.0
# Só buracos curtos contam para alta intensidade, sprint e velocidade máxima
LACUNA_CURTA_S = 1.0
# Acima disto a velocidade máxima é marcada como suspeita: é mais do que os jogadores
# mais rápidos atingem em jogo, então tende a ser erro de rastreamento
VELOCIDADE_SUSPEITA_KMH = 36.0
# A velocidade máxima é um pico isolado, muito sensível a erro: só vale onde a
# posição foi de fato vista (detectado) em toda a janela de suavização

GRADE_COLUNAS, GRADE_LINHAS = 21, 14  # células de 5 x 4,857 m

COLUNAS_QUADROS = ["frame", "periodo", "tempo_s", "jogador_id", "x", "y", "detectado"]
FONTES_TRACKING = ("skillcorner", "metrica", "pff")


def intervalo_entre_quadros(quadros: pd.DataFrame) -> float:
    """Segundos entre dois quadros seguidos (0,1 s a 10 quadros por segundo)."""
    passos = []
    for _, grupo in quadros.groupby("periodo"):
        passos.extend(np.diff(np.unique(grupo["tempo_s"].to_numpy(float))))
    if not passos:
        raise ErroColeta("Não há quadros suficientes para calcular velocidades.")
    return round(float(np.median(passos)), 4)


def _trechos_verdadeiros(mascara: np.ndarray) -> list[int]:
    """Tamanho de cada sequência seguida de True."""
    bordas = np.diff(np.concatenate(([0], mascara.astype(np.int8), [0])))
    return list(np.flatnonzero(bordas == -1) - np.flatnonzero(bordas == 1))


def _medir_trecho(
    t: np.ndarray, x: np.ndarray, y: np.ndarray, visto: np.ndarray, dt: float
) -> dict:
    """Mede um trecho contínuo de um jogador (um período, sem saída de campo)."""
    posicao = np.rint((t - t[0]) / dt).astype(int)
    grade = np.arange(posicao[-1] + 1) * dt
    gx, gy = np.interp(grade, t - t[0], x), np.interp(grade, t - t[0], y)

    # Intervalos dentro de um buraco longo demais para medir intensidade
    em_lacuna = np.zeros(len(grade) - 1, dtype=bool)
    for inicio, fim in zip(posicao[:-1], posicao[1:]):
        if (fim - inicio) * dt > LACUNA_CURTA_S + 1e-9:
            em_lacuna[inicio:fim] = True

    vx, vy = np.diff(gx) / dt, np.diff(gy) / dt
    impossivel = np.hypot(vx, vy) > VELOCIDADE_MAXIMA_MS
    vx[impossivel] = vy[impossivel] = np.nan
    janela = max(1, int(round(JANELA_SUAVIZACAO_S / dt))) | 1  # sempre ímpar

    def suavizar(sx: np.ndarray, sy: np.ndarray) -> np.ndarray:
        media = pd.DataFrame({"x": sx, "y": sy}).rolling(janela, center=True, min_periods=1).mean()
        modulo = np.hypot(media["x"].to_numpy(), media["y"].to_numpy())
        modulo[impossivel | np.isnan(sx)] = 0.0
        return np.nan_to_num(modulo)

    velocidade = suavizar(vx, vy)
    # Para a intensidade, o buraco fica fora também da média dos vizinhos
    intensa = suavizar(np.where(em_lacuna, np.nan, vx), np.where(em_lacuna, np.nan, vy))

    passo = velocidade * dt
    alta = intensa > ALTA_INTENSIDADE_KMH / 3.6
    sprint = intensa > SPRINT_KMH / 3.6
    minimo = SPRINT_DURACAO_MINIMA_S - 1e-9
    amostra_vista = np.interp(grade, t - t[0], visto.astype(float)) == 1
    intervalo_visto = pd.Series(amostra_vista[:-1] & amostra_vista[1:], dtype=float)
    janela_vista = intervalo_visto.rolling(janela, center=True, min_periods=1).min() == 1
    return {
        "segundos": (len(grade) - 1) * dt,
        "distancia": float(passo.sum()),
        "alta": float(passo[alta].sum()),
        "sprint": float(passo[sprint].sum()),
        "sprints": sum(1 for n in _trechos_verdadeiros(sprint) if n * dt >= minimo),
        "vel_vistas": intensa[janela_vista.to_numpy()],
        "amostras": len(grade),
    }


def orientar(quadros: pd.DataFrame, elenco: pd.DataFrame) -> pd.DataFrame:
    """Gira o campo para que os dois times ataquem sempre da esquerda para a direita.

    Em cada período, o jogador com posição média mais afastada do meio-campo é
    tomado como goleiro; se ele está na metade direita, o time é girado 180 graus.
    """
    dados = quadros.merge(elenco[["jogador_id", "lado"]], on="jogador_id", how="left")
    medias = dados.groupby(["periodo", "lado", "jogador_id"])["x"].mean() - COMPRIMENTO / 2
    for (periodo, lado), grupo in medias.groupby(["periodo", "lado"]):
        if grupo.iloc[int(grupo.abs().to_numpy().argmax())] > 0:
            alvo = (dados["periodo"] == periodo) & (dados["lado"] == lado)
            dados.loc[alvo, "x"] = COMPRIMENTO - dados.loc[alvo, "x"]
            dados.loc[alvo, "y"] = LARGURA - dados.loc[alvo, "y"]
    return dados.drop(columns="lado")


def grade_de_calor(x, y) -> np.ndarray:
    """Matriz (linhas x colunas) com a fração do tempo em cada célula; soma 1."""
    colunas = (np.asarray(x, float) / COMPRIMENTO * GRADE_COLUNAS).astype(int)
    linhas = (np.asarray(y, float) / LARGURA * GRADE_LINHAS).astype(int)
    grade = np.zeros((GRADE_LINHAS, GRADE_COLUNAS))
    np.add.at(
        grade,
        (np.clip(linhas, 0, GRADE_LINHAS - 1), np.clip(colunas, 0, GRADE_COLUNAS - 1)),
        1,
    )
    total = grade.sum()
    return grade / total if total else grade


def calcular(quadros: pd.DataFrame, elenco: pd.DataFrame) -> tuple[list[dict], list[dict]]:
    """Devolve (resumo por jogador, células do mapa de calor) de uma partida."""
    dt = intervalo_entre_quadros(quadros)
    quadros = quadros.sort_values(["jogador_id", "periodo", "tempo_s"]).drop_duplicates(
        ["jogador_id", "periodo", "tempo_s"]
    )
    orientados = orientar(quadros, elenco)
    fichas = elenco.drop_duplicates("jogador_id").set_index("jogador_id")

    resumo, mapa = [], []
    for jogador_id, grupo in orientados.groupby("jogador_id", sort=False):
        trechos = []
        for _, periodo in grupo.groupby("periodo"):
            t = periodo["tempo_s"].to_numpy(float)
            x, y = periodo["x"].to_numpy(float), periodo["y"].to_numpy(float)
            visto = (periodo["detectado"] != False).to_numpy(bool)  # noqa: E712
            cortes = np.flatnonzero(np.diff(t) > LACUNA_MAXIMA_S) + 1
            for indices in np.split(np.arange(len(t)), cortes):
                trechos.append(
                    _medir_trecho(t[indices], x[indices], y[indices], visto[indices], dt)
                )
        vistas = np.concatenate([tr.pop("vel_vistas") for tr in trechos])
        vel_max = float(vistas.max(initial=0.0)) * 3.6
        vel_p99 = float(np.percentile(vistas, 99)) * 3.6 if len(vistas) else 0.0
        total = {chave: sum(tr[chave] for tr in trechos) for chave in trechos[0]}
        detectados = int((grupo["detectado"] != False).sum())  # noqa: E712 (vazio = detectado)
        ficha = fichas.loc[jogador_id]
        comum = {
            "fonte": ficha["fonte"],
            "partida_id": ficha["partida_id"],
            "jogador_id": jogador_id,
            "clube_id": ficha["clube_id"],
        }
        resumo.append(
            comum
            | {
                "jogador": ficha["jogador"],
                "clube": ficha["clube"],
                "lado": ficha["lado"],
                "camisa": None if pd.isna(ficha["camisa"]) else int(ficha["camisa"]),
                "posicao": None if pd.isna(ficha["posicao"]) else ficha["posicao"],
                "titular": None if pd.isna(ficha["titular"]) else bool(ficha["titular"]),
                "minutos": total["segundos"] / 60,
                "distancia_km": total["distancia"] / 1000,
                "distancia_alta_km": total["alta"] / 1000,
                "distancia_sprint_km": total["sprint"] / 1000,
                "sprints": int(total["sprints"]),
                "vel_max_kmh": vel_max,
                "vel_p99_kmh": vel_p99,
                "vel_suspeita": vel_max > VELOCIDADE_SUSPEITA_KMH,
                "x_medio": float(grupo["x"].mean()),
                "y_medio": float(grupo["y"].mean()),
                "pct_estimado": max(0.0, 100 * (1 - detectados / total["amostras"])),
            }
        )
        grade = grade_de_calor(grupo["x"], grupo["y"])
        for linha, coluna in zip(*np.nonzero(grade)):
            mapa.append(
                comum
                | {
                    "coluna": int(coluna),
                    "linha": int(linha),
                    "proporcao": float(grade[linha, coluna]),
                }
            )
    resumo.sort(key=lambda r: -r["distancia_km"])
    return resumo, mapa


def arquivo_quadros(caminhos: Caminhos, fonte: str, partida_id: str):
    return caminhos.bronze / fonte / "tracking" / f"partida_id={partida_id}" / "quadros.parquet"


def processar_partida(partida_id: str, caminhos: Caminhos | None = None, fonte: str | None = None):
    """Lê o bronze de uma partida, calcula as métricas e grava as tabelas fato."""
    caminhos = caminhos or caminhos_padrao()
    achadas = [
        f
        for f in ([fonte] if fonte else FONTES_TRACKING)
        if arquivo_quadros(caminhos, f, partida_id).exists()
    ]
    if not achadas:
        raise ErroColeta(
            f"Não há rastreamento da partida '{partida_id}'. Rode antes: "
            "python -m analistajr coletar skillcorner|metrica|pff"
        )
    if len(achadas) > 1:
        raise ErroColeta(f"A partida '{partida_id}' existe em {achadas}: use --fonte.")
    fonte = achadas[0]
    # ParquetFile lê só o arquivo, sem interpretar o nome da pasta como coluna
    quadros = pq.ParquetFile(arquivo_quadros(caminhos, fonte, partida_id)).read().to_pandas()
    elenco = pq.ParquetFile(
        caminhos.bronze / fonte / "escalacoes_tracking" / f"{partida_id}.parquet"
    ).read().to_pandas()
    resumo, mapa = calcular(quadros, elenco)
    salvar_parquet(caminhos, fonte, "tracking_resumo", resumo, partida_id)
    salvar_parquet(caminhos, fonte, "mapa_calor", mapa, partida_id)
    return resumo, mapa
