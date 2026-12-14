"""Respostas SPARQL falsas, escolhidas pelo texto da consulta."""

from datetime import date

import pyarrow.parquet as pq
from conftest import Resposta, SessaoFalsa

from analistajr import warehouse
from analistajr.collectors.wikidata import WikidataCollector, juntar_periodos

ENTIDADE = "http://www.wikidata.org/entity/"


def linha(**campos):
    saida = {}
    for nome, valor in campos.items():
        if valor.startswith("Q") and valor[1:].isdigit():
            valor = ENTIDADE + valor
        saida[nome] = {"value": valor}
    return saida


class Sparql(SessaoFalsa):
    def get(self, url, params=None, headers=None, timeout=None):
        self.chamadas.append({"url": url, "params": params, "headers": headers})
        consulta = params["query"]
        if "?papelLabel" in consulta and "P6087" in consulta:
            linhas = [
                # a mesma passagem vinda das duas direções, uma delas sem o fim
                linha(equipe="Q1", p="Q9", pLabel="Professor", inicio="2024-01-01T00:00:00Z"),
                linha(
                    equipe="Q1",
                    p="Q9",
                    pLabel="Professor",
                    inicio="2024-01-01T00:00:00Z",
                    fim="2024-12-31T00:00:00Z",
                ),
                linha(equipe="Q1", p="Q9", pLabel="Professor"),
            ]
        elif "P488" in consulta:
            linhas = [linha(equipe="Q1", p="Q8", pLabel="Presidenta")]
        elif "P1923" in consulta:
            linhas = [linha(c="Q2", cLabel="Brazil men's national football team", tm="3439")]
        elif "P118" in consulta:
            linhas = [linha(c="Q1", cLabel="Clube Um", tm="100")]
        elif "?fifa" in consulta:
            comum = {"p": "Q7", "pLabel": "Juíza", "fifa": "true"}
            linhas = [
                linha(**comum, pais="Q38", paisLabel="Itália"),
                linha(**comum, pais="Q155", paisLabel="Brasil"),
            ]
        else:
            linhas = [linha(c="Q1", cLabel="Clube Um", tm="100")]
        return Resposta(corpo={"results": {"bindings": linhas}})


def coletor_falso(caminhos):
    sessao = Sparql({})
    return (
        WikidataCollector(caminhos, sessao=sessao, intervalo_minimo=0, dormir=lambda _: None),
        sessao,
    )


def test_coleta(caminhos):
    coletor, sessao = coletor_falso(caminhos)
    total = coletor.coletar()
    assert total == {
        "clubes": 2,
        "clubes_wikidata": 2,
        "clubes_brasil_tm": 1,
        "tecnicos": 1,
        "dirigentes": 1,
        "arbitros": 1,
    }
    assert "AnalistaJR" in sessao.headers["User-Agent"]
    tecnico = pq.ParquetFile(
        caminhos.bronze / "wikidata" / "tecnicos" / "atual.parquet"
    ).read().to_pylist()[0]
    assert (tecnico["inicio"], tecnico["fim"]) == (date(2024, 1, 1), date(2024, 12, 31))
    assert tecnico["equipe"] == "Clube Um"
    arbitro = pq.ParquetFile(
        caminhos.bronze / "wikidata" / "arbitros" / "atual.parquet"
    ).read().to_pylist()[0]
    assert (arbitro["brasileiro"], arbitro["nacionalidade"], arbitro["fifa"]) == (True, "Brasil", True)
    assert warehouse.construir(caminhos)["fato_tecnico"] == 1
    # Segunda coleta vem toda do cache
    feitas = len(sessao.chamadas)
    coletor.coletar()
    assert len(sessao.chamadas) == feitas


def test_periodos_sem_data_so_ficam_se_nao_houver_datado():
    base = {"equipe_id": "Q1", "funcao": None, "inicio": None, "fim": None}
    so_sem_data = [base | {"pessoa_id": "a"}]
    assert juntar_periodos(so_sem_data) == so_sem_data
    misto = so_sem_data + [base | {"pessoa_id": "a", "inicio": date(2020, 1, 1)}]
    assert [p["inicio"] for p in juntar_periodos(misto)] == [date(2020, 1, 1)]


def test_mesma_passagem_com_datas_de_precisao_diferente():
    base = {"equipe_id": "Q1", "pessoa_id": "a", "funcao": None, "fim": None}
    linhas = [
        base | {"inicio": date(2024, 1, 1), "fim": date(2026, 1, 1)},  # só o ano
        base | {"inicio": date(2024, 9, 30), "fim": date(2026, 3, 2)},
        base | {"inicio": date(2019, 5, 2)},  # outra passagem
    ]
    assert [(p["inicio"], p["fim"]) for p in juntar_periodos(linhas)] == [
        (date(2019, 5, 2), None),
        (date(2024, 9, 30), date(2026, 3, 2)),
    ]
