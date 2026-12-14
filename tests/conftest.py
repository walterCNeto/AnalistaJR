"""Internet de mentira: nenhum teste acessa a rede."""

import json

import pytest
import requests

from analistajr.config import Caminhos


class Resposta:
    def __init__(self, status=200, corpo=None, headers=None):
        self.status_code = status
        self.content = b"" if corpo is None else json.dumps(corpo).encode()
        self.headers = headers or {}


class SessaoFalsa:
    """Mapeia o final da URL para uma resposta, ou uma tupla de respostas em ordem."""

    def __init__(self, rotas):
        self.rotas = rotas
        self.vez = {}
        self.headers = {}
        self.chamadas = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.chamadas.append({"url": url, "params": params, "headers": headers})
        for fim, resposta in self.rotas.items():
            if url.endswith(fim):
                if isinstance(resposta, tuple):
                    vez = self.vez.get(fim, 0)
                    self.vez[fim] = vez + 1
                    resposta = resposta[vez]
                if isinstance(resposta, Exception):
                    raise resposta
                return resposta if isinstance(resposta, Resposta) else Resposta(corpo=resposta)
        raise AssertionError(f"URL não prevista no teste: {url}")


@pytest.fixture(autouse=True)
def sem_rede(monkeypatch):
    def proibido(*args, **kwargs):
        raise AssertionError("teste tentou acessar a rede")

    monkeypatch.setattr(requests.Session, "request", proibido)


@pytest.fixture
def caminhos(tmp_path):
    return Caminhos(tmp_path / "data")


@pytest.fixture
def criar(caminhos):
    """Cria um coletor ligado à sessão falsa e sem esperas de verdade."""

    def _criar(classe, rotas, **kwargs):
        sessao = SessaoFalsa(rotas)
        kwargs.setdefault("intervalo_minimo", 0)
        kwargs.setdefault("dormir", lambda _: None)
        return classe(caminhos, sessao=sessao, **kwargs), sessao

    return _criar
