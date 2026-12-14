"""De onde vêm os dados, quando foram coletados e o que eles não mostram."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

import comum  # noqa: E402
from analistajr.consultas import NOMES_FONTES, consultar, manifesto  # noqa: E402

LICENCAS = {
    "statsbomb": "Gratuito para pesquisa e estudo, com atribuição obrigatória (nome e logotipo)",
    "football_data": "Termos do serviço, com chave pessoal",
    "cartola": "Sem licença de reuso: somente para uso privado",
    "openfootball": "Domínio público (CC0)",
    "footballcsv": "Domínio público (CC0)",
    "skillcorner": "MIT; a SkillCorner pede crédito",
    "metrica": "Sem licença formal; pede uso responsável e citação",
    "transfermarkt": "CC0; derivado do Transfermarkt, rever os termos antes de republicar",
    "wikidata": "CC0",
}

comum.iniciar("Sobre os dados", "ℹ️")
gold = manifesto()
st.write(f"Dados publicados em **{comum.dia(gold['gerado_em'])}**.")

st.subheader("Atribuição")
comum.credito_statsbomb()

st.subheader("Cobertura por fonte")
cobertura = consultar("SELECT * FROM cobertura ORDER BY fonte, dado")
for fonte, licenca in LICENCAS.items():
    with st.expander(NOMES_FONTES.get(fonte, fonte)):
        datas = gold["fontes"].get(fonte)
        if datas:
            frase = f"**Coletado em:** {comum.dia(datas['coletado_em'])}"
            if "referencia" in datas:
                frase += f" (retrato de {comum.dia(datas['referencia'])})"
            st.markdown(frase)
        st.markdown(f"**Licença:** {licenca}.")
        linhas = cobertura[cobertura["fonte"] == fonte]
        if linhas.empty:
            comum.sem_dados()
        for linha in linhas.itertuples():
            periodo = ""
            if not comum.vazio(linha.de):
                periodo = f" (de {comum.dia(linha.de)} a {comum.dia(linha.ate)})"
            st.markdown(f"- {comum.milhares(linha.quantidade)} {linha.dado}{periodo}")

st.subheader("O que os dados não mostram")
st.markdown(
    "- **Rastreamento de transmissão** (SkillCorner): vem do vídeo da TV. Quem está fora do "
    "quadro tem a posição calculada por um modelo, então distância e velocidade têm erro. Não há "
    "rastreamento de jogos brasileiros.\n"
    "- **Wikidata é esparso**: faltam técnicos e, principalmente, presidentes.\n"
    "- **Cartola** é somente para uso privado.\n"
    "- **2018 a 2022 sem tabela oficial**: nesses anos a classificação é só a soma dos "
    "resultados, sem punições de tribunal.\n"
    "- **Modelos equivalentes**: Elo, Dixon-Coles e a média dos dois erram quase o mesmo; a "
    "diferença entre eles pode ser só sorte.\n"
    "- **Lances** (passes e chutes) só existem para a Copa de 2022.\n"
    "- **Mercado** não cobre a Série B. Entram jogadores ligados ao Brasileirão e às Copas de "
    "2022 e 2026 e brasileiros nas ligas cobertas."
)

st.subheader("Arquivos publicados")
arquivos = pd.DataFrame(gold["arquivos"])
st.dataframe(
    pd.DataFrame({
        "Arquivo": arquivos["arquivo"],
        "Linhas": arquivos["linhas"],
        "MB": arquivos["bytes"].map(lambda b: f"{b / 1_000_000:.3f}".replace(".", ",")),
    }),
    hide_index=True,
    width="stretch",
)
