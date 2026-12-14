import numpy as np
import pytest
import requests
from conftest import Resposta

from analistajr.collectors.base import Collector, ErroColeta
from analistajr.graficos import formatar

URL = "https://exemplo.test/x.json"


def test_cache_em_disco_evita_nova_requisicao(criar, caminhos):
    coletor, sessao = criar(Collector, {"x.json": {"a": 1}})
    assert coletor.buscar_json(URL, "x") == {"a": 1}
    assert coletor.buscar_json(URL, "x") == {"a": 1}
    assert len(sessao.chamadas) == 1
    assert (caminhos.raw / "base" / "x.json").exists()
    assert "AnalistaJR" in sessao.headers["User-Agent"]


def test_validade_zero_e_atualizar_baixam_de_novo(criar):
    coletor, sessao = criar(Collector, {"x.json": {"a": 1}})
    coletor.buscar_json(URL, "x")
    coletor.buscar_json(URL, "x", validade=0)
    coletor.atualizar = True
    coletor.buscar_json(URL, "x")
    assert len(sessao.chamadas) == 3


def test_tenta_de_novo_com_espera_crescente(criar):
    esperas = []
    rotas = {
        "x.json": (
            requests.ConnectionError(),
            Resposta(503),
            Resposta(429, headers={"Retry-After": "30"}),
            Resposta(corpo={"ok": True}),
        )
    }
    coletor, _ = criar(Collector, rotas, dormir=esperas.append)
    assert coletor.buscar_json(URL, "x") == {"ok": True}
    assert esperas == [1.0, 2.0, 30.0]


def test_desiste_depois_das_tentativas(criar):
    coletor, sessao = criar(Collector, {"x.json": Resposta(500)}, tentativas=3)
    with pytest.raises(ErroColeta):
        coletor.buscar_json(URL, "x")
    assert len(sessao.chamadas) == 3


def test_erro_definitivo_nao_repete(criar):
    coletor, sessao = criar(Collector, {"x.json": Resposta(404)})
    with pytest.raises(ErroColeta) as erro:
        coletor.buscar_json(URL, "x")
    assert erro.value.status == 404
    assert len(sessao.chamadas) == 1


def test_respeita_intervalo_entre_requisicoes(criar):
    agora, esperas = [100.0], []
    coletor, _ = criar(
        Collector,
        {"x.json": {}},
        intervalo_minimo=5,
        relogio=lambda: agora[0],
        dormir=esperas.append,
    )
    coletor.buscar_json(URL, "x")
    agora[0] += 2
    coletor.buscar_json(URL, "y")
    assert esperas == [3.0]


def test_numeros_com_tres_casas():
    assert formatar(85.12345) == "85,123"
    assert formatar(7.0) == "7,000"
    # Contagens (sprints, gols...) saem inteiras
    assert formatar(7) == "7"
    assert formatar(np.int64(12)) == "12"
    assert formatar(None) == formatar(float("nan")) == "—"
