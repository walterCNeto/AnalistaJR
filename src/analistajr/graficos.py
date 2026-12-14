"""Desenhos de campo e formatação de números."""

from numbers import Integral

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
