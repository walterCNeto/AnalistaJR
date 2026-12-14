"""O que todas as páginas usam: busca, formatação, tabelas estreitas e créditos."""

import sys
from pathlib import Path

PASTA_APP = Path(__file__).resolve().parent
# No Streamlit Cloud só o requirements.txt é instalado: o pacote vem direto de src/
sys.path.insert(0, str(PASTA_APP.parent / "src"))

import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from analistajr.consultas import buscar, consultar, manifesto  # noqa: E402

LOGO_STATSBOMB = str(PASTA_APP / "assets" / "statsbomb.png")
TIPOS = {
    "jogador": ("Jogador", "pages/1_Jogador.py"),
    "clube": ("Clube", "pages/2_Clube_e_Seleção.py"),
    "selecao": ("Seleção", "pages/2_Clube_e_Seleção.py"),
    "tecnico": ("Técnico", "pages/6_Pessoas.py"),
    "arbitro": ("Árbitro", "pages/6_Pessoas.py"),
    "dirigente": ("Dirigente", "pages/6_Pessoas.py"),
}


def iniciar(titulo: str, icone: str) -> None:
    st.set_page_config(page_title=f"AnalistaJR · {titulo}", page_icon=icone, layout="centered")
    st.title(f"{icone} {titulo}")
    if not manifesto():
        st.info("Ainda não há dados publicados. No computador onde os dados foram coletados, rode:")
        st.code("python -m analistajr publicar")
        st.stop()


def vazio(valor) -> bool:
    return valor is None or (pd.api.types.is_scalar(valor) and (pd.isna(valor) or valor == ""))


def texto(valor) -> str:
    return "—" if vazio(valor) else str(valor)


def dia(valor) -> str:
    return "—" if vazio(valor) else f"{pd.Timestamp(valor):%d/%m/%Y}"


def milhares(valor) -> str:
    return "—" if vazio(valor) else f"{int(valor):,}".replace(",", ".")


def euros(valor) -> str:
    if vazio(valor):
        return "—"
    if valor >= 1_000_000:
        return f"€ {valor / 1_000_000:.3f} mi".replace(".", ",")
    return f"€ {milhares(valor)}"


def porcento(valor: float) -> str:
    return f"{100 * valor:.1f}%".replace(".", ",")


def mostrar(figura) -> None:
    st.pyplot(figura)
    plt.close(figura)


def sem_dados() -> None:
    st.caption("Sem dados nesta fonte.")


def tabela(dados: pd.DataFrame, principais: list[str], chave: str, ajuda: dict | None = None) -> None:
    """Mostra só as colunas principais (cabe no celular); o botão revela o resto."""
    colunas = principais
    if len(dados.columns) > len(principais) and st.toggle("Mostrar todas as colunas", key=chave):
        colunas = list(dados.columns)
    st.dataframe(
        dados[colunas], hide_index=True, width="stretch",
        column_config={c: st.column_config.Column(help=t) for c, t in (ajuda or {}).items()},
    )


def ir_para(tipo: str, identificador: str) -> None:
    st.session_state[f"escolhido_{tipo}"] = identificador
    if tipo in ("clube", "selecao"):
        st.session_state["tipo_equipe"] = tipo
    if tipo in ("tecnico", "arbitro", "dirigente"):
        st.session_state["escolhida_pessoa"] = (tipo, identificador)
    st.switch_page(TIPOS[tipo][1])


def escolher(tipo: str, rotulo: str, chave: str = "") -> str | None:
    """Caixa de busca + lista. Começa no último escolhido ou no mais conhecido."""
    termo = st.text_input(f"Buscar {rotulo.lower()}", key=f"busca_{tipo}{chave}",
                          placeholder="Digite o nome ou parte dele")
    atual = st.session_state.get(f"escolhido_{tipo}")
    if termo.strip():
        opcoes = buscar(termo, (tipo,), 50)
        if opcoes.empty:
            st.warning("Ninguém com esse nome.")
    else:
        opcoes = consultar(
            "SELECT * FROM busca WHERE tipo = ? ORDER BY peso DESC, nome, id LIMIT 100", [tipo]
        )
        if atual and atual not in set(opcoes["id"]):
            escolhido = consultar("SELECT * FROM busca WHERE tipo = ? AND id = ?", [tipo, atual])
            opcoes = pd.concat([escolhido, opcoes], ignore_index=True)
    if opcoes.empty:
        return None
    por_id = opcoes.drop_duplicates("id").set_index("id")
    ids = list(por_id.index)
    identificador = st.selectbox(
        rotulo, ids, index=ids.index(atual) if atual in ids else 0,
        format_func=lambda i: " · ".join(
            p for p in (por_id.at[i, "nome"], por_id.at[i, "detalhe"]) if p
        ),
        key=f"lista_{tipo}{chave}",
    )
    st.session_state[f"escolhido_{tipo}"] = identificador
    return identificador


def credito_statsbomb() -> None:
    """Os termos da StatsBomb pedem a citação da fonte e o logotipo."""
    st.image(LOGO_STATSBOMB, width=180)
    st.caption("Fonte dos dados: **StatsBomb** (StatsBomb Open Data).")
