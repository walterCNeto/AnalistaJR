"""Mercado: jogador, brasileiros e elencos mais valiosos (transfermarkt-datasets)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

import comum  # noqa: E402
from analistajr.consultas import consultar, legenda_coleta  # noqa: E402

comum.iniciar("Mercado", "💶")
if consultar("SELECT 1 FROM valores LIMIT 1").empty:
    comum.sem_dados()
    st.stop()

aba_jogador, aba_brasil, aba_elencos = st.tabs(["Jogador", "Brasileiros", "Elencos mais valiosos"])

with aba_jogador:
    jogador_id = comum.escolher("jogador", "Jogador", chave="_mercado")
    ficha = consultar("SELECT * FROM jogadores WHERE id = ?", [jogador_id])
    if not ficha.empty:
        ficha = ficha.iloc[0]
        um, dois = st.columns(2)
        um.metric("Clube atual" if ficha["ativo"] else "Último clube registrado", comum.texto(ficha["clube"]))
        dois.metric("Valor de mercado", comum.euros(ficha["valor_eur"]))
        st.caption(
            f"Maior valor: {comum.euros(ficha['maior_valor_eur'])} · "
            f"Empresário: {comum.texto(ficha['empresario'])}"
        )
        valores = consultar(
            "SELECT data, valor_eur FROM valores WHERE id_jogador = ? ORDER BY data", [jogador_id]
        )
        if valores.empty:
            comum.sem_dados()
        else:
            valores["Milhões de euros"] = valores["valor_eur"] / 1_000_000
            st.line_chart(valores, x="data", y="Milhões de euros", x_label="Data")
        if st.button("Abrir ficha completa"):
            comum.ir_para("jogador", jogador_id)

with aba_brasil:
    total = consultar(
        "SELECT count(*) AS n FROM jogadores WHERE nacionalidade = 'Brazil' AND valor_eur IS NOT NULL"
    )["n"][0]
    transferidos = consultar(
        "SELECT count(*) AS n FROM transferencias WHERE brasileira AND NOT anunciada"
    )["n"][0]
    um, dois = st.columns(2)
    um.metric("Brasileiros com valor", comum.milhares(total))
    dois.metric("Transferências com clube brasileiro", comum.milhares(transferidos))

    st.subheader("Brasileiros mais valiosos em atividade")
    valiosos = consultar(
        "SELECT * FROM jogadores WHERE nacionalidade = 'Brazil' AND ativo AND valor_eur IS NOT NULL "
        "ORDER BY valor_eur DESC, nome LIMIT 50"
    )
    comum.tabela(
        pd.DataFrame({
            "Jogador": valiosos["nome"],
            "Valor": valiosos["valor_eur"].map(comum.euros),
            "Clube": valiosos["clube"].map(comum.texto),
            "Posição": valiosos["posicao"].map(comum.texto),
            "Nascimento": valiosos["data_nascimento"].map(comum.dia),
        }),
        ["Jogador", "Valor", "Clube"], "colunas_valiosos",
    )

    st.subheader("Maiores transferências de ou para clube brasileiro")
    recente = consultar(
        "SELECT year(max(data)) AS ate FROM transferencias WHERE brasileira AND NOT anunciada"
    )["ate"][0]
    ate = 2001 if pd.isna(recente) else max(int(recente), 2001)
    desde = st.slider("A partir de", 2000, ate, max(ate - 2, 2000))
    maiores = consultar(
        "SELECT * FROM transferencias WHERE brasileira AND NOT anunciada AND year(data) >= ? "
        "ORDER BY valor_transferencia_eur DESC NULLS LAST, data DESC, jogador LIMIT 100",
        [desde],
    )
    comum.tabela(
        pd.DataFrame({
            "Jogador": maiores["jogador"],
            "Valor pago": maiores["valor_transferencia_eur"].map(comum.euros),
            "Para": maiores["clube_destino"],
            "De": maiores["clube_origem"],
            "Data": maiores["data"].map(comum.dia),
        }),
        ["Jogador", "Valor pago", "Para"], "colunas_maiores",
    )
    st.caption(
        "Clube brasileiro = clubes da Série A no conjunto e os que o Wikidata liga a um ID do "
        "Transfermarkt. Equipes de base e clubes sem esse ID podem ficar de fora."
    )

with aba_elencos:
    st.subheader("Brasileirão Série A")
    elencos = consultar(
        """
        SELECT c.nome AS clube, count(*) AS jogadores, count(j.valor_eur) AS com_valor,
               sum(j.valor_eur) AS valor_eur
        FROM elencos e JOIN jogadores j ON j.id = e.id_jogador JOIN clubes c ON c.id = e.id_equipe
        WHERE e.fonte = 'transfermarkt' AND j.serie_a
        GROUP BY c.nome ORDER BY valor_eur DESC NULLS LAST, clube
        """
    )
    if elencos.empty:
        comum.sem_dados()
    else:
        comum.tabela(
            pd.DataFrame({
                "Clube": elencos["clube"],
                "Valor do elenco": elencos["valor_eur"].map(comum.euros),
                "Jogadores": elencos["jogadores"],
                "Com valor informado": elencos["com_valor"],
            }),
            ["Clube", "Valor do elenco"], "colunas_elencos",
        )
    st.caption(
        "Soma do valor de mercado dos jogadores cujo clube atual é o indicado e que aparecem na "
        "temporada mais recente. Quem não tem valor informado não entra na soma."
    )

legenda_coleta(["transfermarkt", "wikidata"])
