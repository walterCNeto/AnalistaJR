"""Ficha do jogador: tudo o que as fontes têm, ligado pelo id_analistajr."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st  # noqa: E402

import comum  # noqa: E402
from analistajr import fisico  # noqa: E402
from analistajr.consultas import NOMES_FONTES, consultar, legenda_coleta  # noqa: E402
from analistajr.graficos import (  # noqa: E402
    formatar,
    mapa_de_calor,
    mapa_de_calor_de_eventos,
    mapa_de_chutes,
    mapa_de_passes,
)

comum.iniciar("Jogador", "👤")
jogador_id = comum.escolher("jogador", "Jogador")
if jogador_id is None:
    st.stop()
ficha = consultar("SELECT * FROM jogadores WHERE id = ?", [jogador_id])
if ficha.empty:
    st.warning("Jogador não encontrado nos dados.")
    st.stop()
ficha = ficha.iloc[0]

# ---------------------------------------------------------------- dados básicos
st.header(ficha["nome"])
if not comum.vazio(ficha["nome_completo"]) and ficha["nome_completo"] != ficha["nome"]:
    st.caption(ficha["nome_completo"])
um, dois = st.columns(2)
um.metric("Clube" if ficha["ativo"] else "Último clube registrado", comum.texto(ficha["clube"]))
dois.metric("Valor de mercado", comum.euros(ficha["valor_eur"]))
altura = "—" if comum.vazio(ficha["altura_cm"]) else f"{int(ficha['altura_cm'])} cm"
st.markdown(
    f"- **Nascimento:** {comum.dia(ficha['data_nascimento'])}\n"
    f"- **Nacionalidade:** {comum.texto(ficha['nacionalidade'])}\n"
    f"- **Posição:** {comum.texto(ficha['posicao'])}\n"
    f"- **Altura:** {altura} · **Pé:** {comum.texto(ficha['pe'])}\n"
    f"- **Maior valor:** {comum.euros(ficha['maior_valor_eur'])} · "
    f"**Contrato até:** {comum.dia(ficha['contrato_ate'])}\n"
    f"- **Empresário:** {comum.texto(ficha['empresario'])}"
)
fontes = comum.texto(ficha["fontes"]).split(",")
st.caption("Fontes deste jogador: " + ", ".join(NOMES_FONTES.get(f, f) for f in fontes) + ".")

# ---------------------------------------------------------------- mercado
st.subheader("Valor de mercado no tempo")
valores = consultar("SELECT data, valor_eur FROM valores WHERE id_jogador = ? ORDER BY data", [jogador_id])
if valores.empty:
    comum.sem_dados()
else:
    valores["Milhões de euros"] = valores["valor_eur"] / 1_000_000
    st.line_chart(valores, x="data", y="Milhões de euros", x_label="Data")
st.caption("Fonte: transfermarkt-datasets.")

st.subheader("Transferências")
transferencias = consultar(
    "SELECT * FROM transferencias WHERE id_jogador = ? ORDER BY data DESC", [jogador_id]
)
if transferencias.empty:
    comum.sem_dados()
else:
    saida = transferencias.assign(
        Data=transferencias["data"].map(comum.dia),
        De=transferencias["clube_origem"],
        Para=transferencias["clube_destino"],
        **{
            "Valor pago": transferencias["valor_transferencia_eur"].map(comum.euros),
            "Valor de mercado": transferencias["valor_mercado_eur"].map(comum.euros),
            "Situação": transferencias["anunciada"].map(lambda a: "anunciada" if a else ""),
        },
    )[["Data", "De", "Para", "Valor pago", "Valor de mercado", "Situação"]]
    comum.tabela(saida, ["Data", "De", "Para"], "colunas_transferencias")
st.caption("Fonte: transfermarkt-datasets. “Anunciada” = data posterior ao retrato dos dados.")

# ---------------------------------------------------------------- Cartola
st.subheader("Cartola FC por rodada")
scouts = consultar(
    "SELECT * FROM cartola WHERE id_jogador = ? ORDER BY temporada, rodada", [jogador_id]
)
if scouts.empty:
    comum.sem_dados()
else:
    temporada = st.selectbox("Temporada", sorted(scouts["temporada"].unique(), reverse=True))
    do_ano = scouts[scouts["temporada"] == temporada]
    jogou = do_ano[do_ano["entrou_em_campo"] == True]  # noqa: E712
    um, dois, tres = st.columns(3)
    um.metric("Jogos", len(jogou))
    dois.metric("Gols", int(do_ano["gols"].sum()))
    tres.metric("Assistências", int(do_ano["assistencias"].sum()))
    st.bar_chart(do_ano, x="rodada", y="pontos", x_label="Rodada", y_label="Pontos")
    nomes = {
        "rodada": "Rodada", "pontos": "Pontos", "gols": "Gols", "assistencias": "Assistências",
        "finalizacoes": "Finalizações", "desarmes": "Desarmes", "defesas": "Defesas",
        "faltas_cometidas": "Faltas", "cartoes_amarelos": "Amarelos",
        "cartoes_vermelhos": "Vermelhos", "clube": "Clube",
    }
    saida = do_ano[list(nomes)].rename(columns=nomes)
    saida["Pontos"] = saida["Pontos"].map(formatar)
    comum.tabela(saida, ["Rodada", "Pontos", "Gols", "Assistências"], "colunas_cartola")
st.caption("Fonte: Cartola FC (somente para estudo pessoal).")

# ---------------------------------------------------------------- eventos StatsBomb
st.subheader("Lances na Copa de 2022")
por_jogo = consultar(
    """
    SELECT e.*, p.data, p.casa, p.fora, p.gols_casa, p.gols_fora
    FROM eventos_jogador e JOIN partidas p ON p.fonte = 'statsbomb' AND p.partida_id = e.partida_id
    WHERE e.id_jogador = ? ORDER BY p.data
    """,
    [jogador_id],
)
if por_jogo.empty:
    comum.sem_dados()
else:
    nomes_dos_jogos = {
        j.partida_id: f"{comum.dia(j.data)} · {j.casa} {int(j.gols_casa)} x {int(j.gols_fora)} {j.fora}"
        for j in por_jogo.itertuples()
    }
    partida = st.selectbox(
        "Jogo", ["todos", *nomes_dos_jogos],
        format_func=lambda i: nomes_dos_jogos.get(i, f"Todos os {len(nomes_dos_jogos)} jogos"),
    )
    escolhidos = por_jogo if partida == "todos" else por_jogo[por_jogo["partida_id"] == partida]
    um, dois, tres = st.columns(3)
    um.metric("Passes certos", int(escolhidos["passes_certos"].sum()))
    dois.metric("Passes errados", int(escolhidos["passes_errados"].sum()))
    tres.metric("Chutes", int(escolhidos["chutes"].sum()))
    um, dois, tres = st.columns(3)
    um.metric("Gols", int(escolhidos["gols"].sum()))
    dois.metric("xG", formatar(float(escolhidos["xg"].sum())), help="Gols esperados pelos chutes")
    tres.metric("Dribles", int(escolhidos["dribles"].sum()))

    eventos = consultar(
        "SELECT * FROM eventos WHERE id_jogador = ? AND periodo < 5", [jogador_id]
    )
    if partida != "todos":
        eventos = eventos[eventos["partida_id"] == partida]
    passes, chutes, calor = st.tabs(["Passes", "Chutes", "Mapa de calor"])
    with passes:
        comum.mostrar(mapa_de_passes(eventos[(eventos["tipo"] == "Passe") & eventos["passe_certo"].notna()]))
        st.caption("Azul: passe certo. Laranja: errado. O time ataca de baixo para cima.")
    with chutes:
        do_chute = eventos[eventos["tipo"] == "Chute"]
        if do_chute.empty:
            st.caption("Nenhum chute.")
        else:
            comum.mostrar(mapa_de_chutes(do_chute))
            st.caption("Bolinha maior = chance melhor de gol (xG). Estrela = gol.")
    with calor:
        comum.mostrar(mapa_de_calor_de_eventos(eventos))
        st.caption("Onde o jogador participou dos lances. O time ataca da esquerda para a direita.")
    comum.credito_statsbomb()

# ---------------------------------------------------------------- físico
st.subheader("Físico (rastreamento)")
fisicos = consultar(
    """
    SELECT f.*, p.casa, p.fora FROM fisico f
    JOIN partidas p USING (fonte, partida_id) WHERE f.id_jogador = ? ORDER BY f.fonte, f.partida_id
    """,
    [jogador_id],
)
if fisicos.empty:
    comum.sem_dados()
for linha in fisicos.to_dict("records"):
    st.markdown(f"**{linha['casa']} x {linha['fora']}** · {NOMES_FONTES.get(linha['fonte'])}")
    um, dois, tres = st.columns(3)
    um.metric("Distância (km)", formatar(linha["distancia_km"]))
    dois.metric("Sprints", comum.texto(linha["sprints"]))
    tres.metric("Velocidade P99 (km/h)", formatar(linha["vel_p99_kmh"]))
    st.caption(
        f"Velocidade máxima: {formatar(linha['vel_max_kmh'])} km/h · tempo extrapolado: "
        f"{formatar(linha['pct_estimado'])}%."
    )
    if linha["vel_suspeita"] == True:  # noqa: E712
        st.warning(f"Velocidade máxima suspeita (acima de {fisico.VELOCIDADE_SUSPEITA_KMH:.0f} km/h).")
    comum.mostrar(mapa_de_calor(consultar(
        "SELECT * FROM mapa_calor WHERE fonte = ? AND partida_id = ? AND jogador_id = ?",
        [linha["fonte"], linha["partida_id"], linha["jogador_id"]],
    )))

legenda_coleta(["transfermarkt", "cartola", "statsbomb", "skillcorner"])
