"""Desenhos de campo e formatação de números."""

from numbers import Integral

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from mplsoccer import Pitch, VerticalPitch

from analistajr import fisico

# Azul e laranja continuam diferentes para quem não distingue verde de vermelho
COR_CERTO = "#1f77b4"
COR_ERRADO = "#e66101"


def formatar(valor) -> str:
    """Contagens saem inteiras; métricas contínuas, com 3 casas e vírgula."""
    if pd.isna(valor):
        return "—"
    if isinstance(valor, (Integral, np.bool_)):
        return str(int(valor))
    return f"{valor:.3f}".replace(".", ",")


def mapa_de_passes(passes: pd.DataFrame):
    """Campo com os passes certos (azul) e errados (laranja).

    `passes` precisa das colunas x, y, x_fim, y_fim e passe_certo,
    nas coordenadas da StatsBomb.
    """
    campo = VerticalPitch(pitch_type="statsbomb", line_color="#888888")
    figura, eixo = campo.draw(figsize=(6, 9))
    grupos = (
        (True, COR_CERTO, "Passe certo", 0.6),
        (False, COR_ERRADO, "Passe errado", 0.9),
    )
    for certo, cor, rotulo, opacidade in grupos:
        grupo = passes[passes["passe_certo"] == certo]
        if grupo.empty:
            continue
        campo.arrows(
            grupo["x"], grupo["y"], grupo["x_fim"], grupo["y_fim"],
            ax=eixo, color=cor, alpha=opacidade, width=1.2,
            headwidth=4, headlength=4, label=rotulo,
        )
    if not passes.empty:
        eixo.legend(loc="upper center", bbox_to_anchor=(0.5, 0.0), ncol=2, frameon=False)
    return figura


def _campo_em_metros():
    return Pitch(
        pitch_type="custom",
        pitch_length=fisico.COMPRIMENTO,
        pitch_width=fisico.LARGURA,
        line_color="#888888",
        line_zorder=2,
    )


def mapa_de_calor(celulas: pd.DataFrame):
    """Mapa de calor de um jogador (colunas coluna, linha e proporcao)."""
    grade = np.zeros((fisico.GRADE_LINHAS, fisico.GRADE_COLUNAS))
    grade[celulas["linha"].astype(int), celulas["coluna"].astype(int)] = celulas["proporcao"]
    figura, eixo = _campo_em_metros().draw(figsize=(9, 6))
    eixo.pcolormesh(
        np.linspace(0, fisico.COMPRIMENTO, fisico.GRADE_COLUNAS + 1),
        np.linspace(0, fisico.LARGURA, fisico.GRADE_LINHAS + 1),
        np.ma.masked_equal(grade, 0),
        cmap="Oranges",
        zorder=1,
    )
    return figura


def formacao_media(jogadores: pd.DataFrame):
    """Posição média dos jogadores de um time (x_medio, y_medio, camisa)."""
    campo = _campo_em_metros()
    figura, eixo = campo.draw(figsize=(9, 6))
    campo.scatter(jogadores["x_medio"], jogadores["y_medio"], ax=eixo, s=420, color=COR_CERTO, zorder=3)
    for j in jogadores.itertuples():
        rotulo = "?" if pd.isna(j.camisa) else int(j.camisa)
        eixo.text(j.x_medio, j.y_medio, rotulo, ha="center", va="center", color="white", zorder=4)
    return figura


def grafico_de_calibragem(tabelas: dict[str, pd.DataFrame]):
    """Um quadro por modelo: previsto x observado, com intervalo de 95%.

    Na diagonal, o que o modelo disse é o que aconteceu.
    """
    colunas = min(3, len(tabelas))
    linhas = -(-len(tabelas) // colunas)
    figura, eixos = plt.subplots(
        linhas, colunas, figsize=(4 * colunas, 4 * linhas), sharex=True, sharey=True, squeeze=False
    )
    for eixo in eixos.flat[len(tabelas):]:
        eixo.set_visible(False)
    for eixo, (nome, t) in zip(eixos.flat, tabelas.items()):
        eixo.plot([0, 1], [0, 1], color="#999999", linewidth=1, linestyle="--")
        erros = [(t["observado"] - t["ic_inferior"]).clip(0), (t["ic_superior"] - t["observado"]).clip(0)]
        eixo.errorbar(
            t["previsto"], t["observado"], yerr=erros, fmt="o", markersize=6,
            color=COR_CERTO, ecolor=COR_CERTO, elinewidth=1.5, capsize=3,
        )
        eixo.set_title(nome)
        eixo.set_xlabel("Chance prevista")
        eixo.set_xlim(0, 1)
        eixo.set_ylim(0, 1)
        eixo.set_aspect("equal")
        eixo.spines[["top", "right"]].set_visible(False)
        eixo.grid(color="#dddddd", linewidth=0.5)
    for eixo in eixos[:, 0]:
        eixo.set_ylabel("Frequência que aconteceu")
    for eixo in eixos.flat:
        eixo.tick_params(labelbottom=True)
    figura.tight_layout()
    return figura


def matriz_de_placares(matriz: np.ndarray, casa: str, fora: str, maximo: int = 5):
    """Quadriculado de placares: quanto mais escuro, mais provável."""
    parte = matriz[: maximo + 1, : maximo + 1]
    figura, eixo = plt.subplots(figsize=(5.5, 5))
    eixo.imshow(parte, cmap="Blues", origin="upper")
    for i in range(parte.shape[0]):
        for j in range(parte.shape[1]):
            cor = "white" if parte[i, j] > parte.max() * 0.55 else "#222222"
            eixo.text(j, i, f"{100 * parte[i, j]:.1f}%".replace(".", ","),
                      ha="center", va="center", color=cor, fontsize=8)
    eixo.set_xticks(range(parte.shape[1]))
    eixo.set_yticks(range(parte.shape[0]))
    eixo.set_xlabel(f"Gols do {fora}")
    eixo.set_ylabel(f"Gols do {casa}")
    eixo.xaxis.set_label_position("top")
    eixo.xaxis.tick_top()
    figura.tight_layout()
    return figura


# ------------------------------------------------ eventos (coordenadas da StatsBomb, 120 x 80)


def mapa_de_chutes(chutes: pd.DataFrame):
    """Metade do campo de ataque. Tamanho da bolinha = xG; estrela = gol."""
    campo = VerticalPitch(pitch_type="statsbomb", half=True, line_color="#888888")
    figura, eixo = campo.draw(figsize=(6, 5))
    gol = chutes["resultado"] == "Gol"
    for grupo, marcador, cor, rotulo in (
        (chutes[~gol], "o", COR_CERTO, "Não foi gol"),
        (chutes[gol], "*", COR_ERRADO, "Gol"),
    ):
        if grupo.empty:
            continue
        campo.scatter(
            grupo["x"], grupo["y"], ax=eixo, marker=marcador, color=cor, alpha=0.75,
            s=40 + 700 * grupo["xg"].fillna(0).to_numpy(float), label=rotulo,
        )
    if not chutes.empty:
        eixo.legend(loc="lower center", ncol=2, frameon=False, markerscale=0.7)
    return figura


def mapa_de_calor_de_eventos(eventos: pd.DataFrame):
    """Onde o jogador participou dos lances (ataca da esquerda para a direita)."""
    campo = Pitch(pitch_type="statsbomb", line_color="#888888", line_zorder=2)
    figura, eixo = campo.draw(figsize=(9, 6))
    pontos = eventos.dropna(subset=["x", "y"])
    if not pontos.empty:
        contagem = campo.bin_statistic(pontos["x"], pontos["y"], bins=(12, 8))
        contagem["statistic"] = np.ma.masked_equal(contagem["statistic"], 0)
        campo.heatmap(contagem, ax=eixo, cmap="Oranges", zorder=1)
    return figura


def rede_de_passes(passes: pd.DataFrame, minimo: int = 3):
    """Posição média de quem passou e linhas entre quem mais trocou passes.

    `passes`: passes certos de um time, com jogador, id_jogador, id_destinatario, x e y.
    """
    campo = Pitch(pitch_type="statsbomb", line_color="#888888")
    figura, eixo = campo.draw(figsize=(9, 6))
    if passes.empty:
        return figura
    posicoes = passes.groupby("id_jogador").agg(
        x=("x", "mean"), y=("y", "mean"), total=("x", "size"), jogador=("jogador", "first")
    )
    pares = passes.dropna(subset=["id_destinatario"])
    pares = pares[pares["id_destinatario"].isin(posicoes.index)]
    ligacoes = pd.Series(
        [tuple(sorted(p)) for p in zip(pares["id_jogador"], pares["id_destinatario"])], dtype=object
    ).value_counts()
    maior = ligacoes.max() if len(ligacoes) else 1
    for (a, b), quantos in ligacoes[ligacoes >= minimo].items():
        campo.lines(
            posicoes.at[a, "x"], posicoes.at[a, "y"], posicoes.at[b, "x"], posicoes.at[b, "y"],
            ax=eixo, lw=1 + 7 * quantos / maior, color=COR_CERTO, alpha=0.45, zorder=2,
        )
    campo.scatter(
        posicoes["x"], posicoes["y"], ax=eixo, color=COR_CERTO,
        s=100 + 500 * posicoes["total"] / posicoes["total"].max(), zorder=3,
    )
    for p in posicoes.itertuples():
        eixo.text(p.x, p.y + 4.5, str(p.jogador).split()[-1], ha="center", fontsize=8, zorder=4)
    return figura


def linha_do_tempo_xg(chutes: pd.DataFrame, times: list[str]):
    """xG somado minuto a minuto; a bolinha marca gol."""
    figura, eixo = plt.subplots(figsize=(8, 4.5))
    fim = max(90, int(chutes["minuto"].max()) if len(chutes) else 90)
    for time, cor in zip(times, (COR_CERTO, COR_ERRADO)):
        do_time = chutes[chutes["clube"] == time].sort_values(["periodo", "minuto", "segundo"])
        soma = do_time["xg"].fillna(0).cumsum()
        # Os acréscimos de um tempo repetem minutos do seguinte: a linha nunca volta
        minutos = do_time["minuto"].cummax()
        eixo.step(
            [0, *minutos, fim], [0, *soma, soma.iloc[-1] if len(soma) else 0],
            where="post", color=cor, label=time, linewidth=2,
        )
        gols = do_time["resultado"] == "Gol"
        eixo.scatter(minutos[gols], soma[gols], color=cor, s=60, zorder=3)
    eixo.set_xlabel("Minuto")
    eixo.set_ylabel("xG somado")
    eixo.spines[["top", "right"]].set_visible(False)
    eixo.grid(color="#dddddd", linewidth=0.5)
    eixo.legend(frameon=False)
    figura.tight_layout()
    return figura
