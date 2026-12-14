"""Desenhos de campo e formatação de números."""

import pandas as pd
from mplsoccer import VerticalPitch

# Azul e laranja continuam diferentes para quem não distingue verde de vermelho
COR_CERTO = "#1f77b4"
COR_ERRADO = "#e66101"


def formatar(valor: float) -> str:
    """Número com 3 casas decimais e vírgula, como em português."""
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
