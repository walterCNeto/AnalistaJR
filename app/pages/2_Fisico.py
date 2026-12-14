"""Métricas físicas: tabela, mapa de calor, ranking, comparação e formação média."""

import duckdb
import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from analistajr import fisico
from analistajr.config import caminhos_padrao
from analistajr.consultas import legenda_coleta
from analistajr.graficos import formacao_media, formatar, mapa_de_calor

st.set_page_config(page_title="AnalistaJR · Físico", page_icon="🏃", layout="wide")

METRICAS = {
    "minutos": "Minutos em campo",
    "distancia_km": "Distância (km)",
    "distancia_alta_km": "Alta intensidade, >19,8 km/h (km)",
    "distancia_sprint_km": "Sprint, >25,2 km/h (km)",
    "sprints": "Sprints (1 s ou mais)",
    "vel_max_kmh": "Velocidade máxima (km/h)",
    "vel_p99_kmh": "Velocidade P99 (km/h)",
    "pct_estimado": "% do tempo extrapolado",
}
AJUDA = {
    "vel_max_kmh": (
        "O instante mais rápido do jogador. É um único pico, sensível a erro de rastreamento: "
        f"acima de {fisico.VELOCIDADE_SUSPEITA_KMH:.0f} km/h aparece como suspeita."
    ),
    "vel_p99_kmh": (
        "99% dos instantes em que o jogador foi visto ficaram abaixo desta velocidade. "
        "Ignora picos isolados, por isso é mais confiável que a máxima."
    ),
    "pct_estimado": (
        "Parte do tempo em que o jogador estava fora do quadro da câmera e a posição foi "
        "calculada por um modelo, não observada. O tracking de transmissão vê melhor quem "
        "está perto da bola: quem fica longe dela (como os goleiros) tem mais extrapolação, "
        "e distâncias e sprints desses trechos podem sair para mais ou para menos."
    ),
}
FONTES = {
    "skillcorner": "SkillCorner (tracking de transmissão, A-League)",
    "metrica": "Metrica Sports (jogos de amostra anônimos)",
    "pff": "PFF FC (tracking de transmissão, Copa 2022)",
}
DE_TRANSMISSAO = ("skillcorner", "pff")


def consultar(sql: str, parametros: list | None = None) -> pd.DataFrame:
    with duckdb.connect(str(caminhos_padrao().banco), read_only=True) as conexao:
        return conexao.execute(sql, parametros or []).df()


def parar_sem_dados():
    st.info("Ainda não há dados de rastreamento. Rode no terminal:")
    st.code("python -m analistajr coletar skillcorner\npython -m analistajr coletar metrica")
    st.stop()


def mostrar(figura):
    st.pyplot(figura)
    plt.close(figura)


def tabela(linhas: pd.DataFrame) -> pd.DataFrame:
    saida = pd.DataFrame({"Jogador": linhas["jogador"], "Time": linhas["clube"]})
    for coluna, rotulo in METRICAS.items():
        saida[rotulo] = linhas[coluna].map(formatar)
    saida["Máxima suspeita?"] = linhas["vel_suspeita"].map(lambda s: "suspeita" if s == True else "")
    return saida


def ajuda_das_colunas() -> dict:
    return {METRICAS[c]: st.column_config.Column(help=texto) for c, texto in AJUDA.items()}


st.title("🏃 Físico e posicionamento")

if not caminhos_padrao().banco.exists():
    parar_sem_dados()
try:
    disponiveis = consultar("SELECT DISTINCT fonte FROM fato_tracking_resumo ORDER BY fonte DESC")
except duckdb.CatalogException:  # banco criado antes da fase 2
    parar_sem_dados()
if disponiveis.empty:
    parar_sem_dados()

fonte = st.selectbox("Fonte", list(disponiveis["fonte"]), format_func=lambda f: FONTES.get(f, f))
partidas = consultar(
    "SELECT * FROM fato_partida WHERE fonte = ? ORDER BY data, partida_id", [fonte]
)


def nome_da_partida(partida_id: str) -> str:
    p = partidas[partidas["partida_id"] == partida_id].iloc[0]
    data = "" if pd.isna(p["data"]) else f"{p['data']:%d/%m/%Y} · "
    placar = "x" if pd.isna(p["gols_casa"]) else f"{int(p['gols_casa'])} x {int(p['gols_fora'])}"
    return f"{data}{p['clube_casa']} {placar} {p['clube_fora']}"


partida_id = st.selectbox("Partida", list(partidas["partida_id"]), format_func=nome_da_partida)

if fonte in DE_TRANSMISSAO:
    st.warning(
        "**Atenção: tracking de transmissão.** Quem sai do enquadramento da câmera tem a "
        "posição estimada por um modelo, e há trechos sem dados (replays, bola parada). "
        "Distâncias, sprints e velocidades têm viés: compare com cautela. A coluna "
        "“% do tempo extrapolado” mostra quanto do tempo de cada jogador não foi visto."
    )

resumo = consultar(
    """
    SELECT * FROM fato_tracking_resumo
    WHERE fonte = ? AND partida_id = ?
    ORDER BY distancia_km DESC
    """,
    [fonte, partida_id],
)
calor = consultar(
    "SELECT * FROM fato_mapa_calor WHERE fonte = ? AND partida_id = ?", [fonte, partida_id]
)
por_id = resumo.set_index("jogador_id")


def nome_do_jogador(jogador_id: str) -> str:
    return f"{por_id.at[jogador_id, 'jogador']} ({por_id.at[jogador_id, 'clube']})"


aba_jogador, aba_ranking, aba_comparar, aba_formacao = st.tabs(
    ["Jogador", "Quem mais correu", "Comparar dois", "Formação média"]
)

with aba_jogador:
    jogador = st.selectbox("Jogador", list(por_id.index), format_func=nome_do_jogador)
    ficha = por_id.loc[jogador]
    colunas = st.columns(3)
    for numero, (coluna, rotulo) in enumerate(METRICAS.items()):
        colunas[numero % 3].metric(rotulo, formatar(ficha[coluna]), help=AJUDA.get(coluna))
    if ficha["vel_suspeita"] == True:  # noqa: E712
        st.warning(
            f"Velocidade máxima **suspeita** (acima de {fisico.VELOCIDADE_SUSPEITA_KMH:.0f} km/h): "
            "provável erro de rastreamento. Prefira a velocidade P99."
        )
    st.caption(
        "A velocidade máxima é o pico de um instante; a P99 é a velocidade que o jogador só "
        "superou em 1% do tempo em que foi visto."
    )
    mostrar(mapa_de_calor(calor[calor["jogador_id"] == jogador]))
    st.caption("Mapa de calor: onde o jogador passou o tempo. O time ataca da esquerda para a direita.")

with aba_ranking:
    ordem = st.selectbox(
        "Ordenar por",
        [c for c in METRICAS if c not in ("minutos", "pct_estimado")],
        format_func=METRICAS.get,
    )
    st.dataframe(
        tabela(resumo.sort_values(ordem, ascending=False)),
        hide_index=True,
        width="stretch",
        column_config=ajuda_das_colunas(),
    )

with aba_comparar:
    esquerda, direita = st.columns(2)
    escolhidos = []
    for numero, coluna in enumerate((esquerda, direita)):
        with coluna:
            escolhido = st.selectbox(
                f"Jogador {numero + 1}",
                list(por_id.index),
                index=min(numero, len(por_id) - 1),
                format_func=nome_do_jogador,
                key=f"comparar_{numero}",
            )
            escolhidos.append(escolhido)
            mostrar(mapa_de_calor(calor[calor["jogador_id"] == escolhido]))
    st.dataframe(
        pd.DataFrame(
            {
                "Métrica": METRICAS.values(),
                "Jogador 1": [formatar(por_id.at[escolhidos[0], c]) for c in METRICAS],
                "Jogador 2": [formatar(por_id.at[escolhidos[1], c]) for c in METRICAS],
            }
        ),
        hide_index=True,
        width="stretch",
    )

with aba_formacao:
    time_ = st.radio("Time", list(resumo["clube"].unique()), horizontal=True)
    titulares = resumo[(resumo["clube"] == time_) & (resumo["titular"] == True)]  # noqa: E712
    mostrar(formacao_media(titulares))
    st.caption(
        "Posição média dos titulares no tempo em que estiveram em campo, com e sem a bola. "
        "O time ataca da esquerda para a direita."
    )
    st.dataframe(
        pd.DataFrame(
            {
                "Camisa": titulares["camisa"],
                "Jogador": titulares["jogador"],
                "Posição": titulares["posicao"],
                "x médio (m)": titulares["x_medio"].map(formatar),
                "y médio (m)": titulares["y_medio"].map(formatar),
            }
        ),
        hide_index=True,
    )

creditos = {
    "skillcorner": "Fonte dos dados: **SkillCorner** (Open Data, licença MIT).",
    "metrica": "Fonte dos dados: **Metrica Sports** (sample data).",
    "pff": "Fonte dos dados: **PFF FC**.",
}
st.caption(creditos.get(fonte, ""))
legenda_coleta([fonte])
