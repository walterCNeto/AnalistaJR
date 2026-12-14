"""Base dos coletores: cache em disco, novas tentativas, limite de ritmo."""

import json
import time
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import requests

from analistajr import __version__
from analistajr.config import Caminhos, caminhos_padrao
from analistajr.esquemas import ESQUEMAS

USER_AGENT = f"AnalistaJR/{__version__} (coletor educacional de dados de futebol)"
STATUS_TEMPORARIOS = {429, 500, 502, 503, 504}
ESPERA_MAXIMA = 120.0


class ErroColeta(RuntimeError):
    """Falha de coleta com mensagem pronta para mostrar ao usuário."""

    def __init__(self, mensagem: str, status: int | None = None):
        super().__init__(mensagem)
        self.status = status


class Collector:
    fonte = "base"
    intervalo_minimo = 1.0  # segundos entre requisições

    def __init__(
        self,
        caminhos: Caminhos | None = None,
        sessao=None,
        intervalo_minimo: float | None = None,
        tentativas: int = 4,
        espera_base: float = 1.0,
        atualizar: bool = False,
        dormir=time.sleep,
        relogio=time.monotonic,
    ):
        self.caminhos = caminhos or caminhos_padrao()
        self.sessao = sessao or requests.Session()
        self.sessao.headers["User-Agent"] = USER_AGENT
        if intervalo_minimo is not None:
            self.intervalo_minimo = intervalo_minimo
        self.tentativas = tentativas
        self.espera_base = espera_base
        self.atualizar = atualizar
        self._dormir = dormir
        self._relogio = relogio
        self._ultima_requisicao: float | None = None

    def buscar_json(
        self,
        url: str,
        nome: str,
        *,
        params: dict | None = None,
        headers: dict | None = None,
        validade: float | None = None,
    ):
        """Devolve o JSON da URL, guardando o bruto em data/raw/<fonte>/<nome>.json.

        `validade` é o tempo em segundos que o arquivo guardado continua valendo
        (None = para sempre, 0 = sempre baixar de novo). Resposta 204 devolve None.
        """
        arquivo = self.caminhos.raw / self.fonte / f"{nome}.json"
        if not self.atualizar and arquivo.exists():
            # No Windows o relógio do arquivo pode estar um pouco à frente: sem idade negativa
            idade = max(0.0, time.time() - arquivo.stat().st_mtime)
            if validade is None or idade < validade:
                try:
                    return json.loads(arquivo.read_bytes())
                except ValueError:
                    pass  # arquivo corrompido: baixa de novo

        resposta = self._requisitar(url, params, headers)
        if resposta.status_code == 204:
            return None
        try:
            dados = json.loads(resposta.content)
        except ValueError as erro:
            raise ErroColeta(f"A resposta de {url} não é um JSON válido.") from erro
        self._gravar(arquivo, resposta.content)
        return dados

    def baixar_arquivo(self, url: str, nome: str) -> Path:
        """Baixa um arquivo qualquer para data/raw/<fonte>/<nome>, com o mesmo cache."""
        arquivo = self.caminhos.raw / self.fonte / nome
        if self.atualizar or not arquivo.exists():
            self._gravar(arquivo, self._requisitar(url, None, None).content)
        return arquivo

    def _requisitar(self, url, params, headers):
        motivo, status = "sem resposta", None
        for tentativa in range(self.tentativas):
            self._esperar_vez()
            espera = self.espera_base * 2**tentativa
            try:
                resposta = self.sessao.get(url, params=params, headers=headers, timeout=60)
            except requests.RequestException as erro:
                motivo, status = type(erro).__name__, None
            else:
                if resposta.status_code < 400:
                    return resposta
                status = resposta.status_code
                motivo = f"HTTP {status}"
                if status not in STATUS_TEMPORARIOS:
                    raise ErroColeta(f"{motivo} em {url}", status)
                pedido = resposta.headers.get("Retry-After", "")
                if pedido.isdigit():
                    espera = max(espera, float(pedido))
            if tentativa < self.tentativas - 1:
                self._dormir(min(espera, ESPERA_MAXIMA))
        raise ErroColeta(
            f"Desisti de {url} após {self.tentativas} tentativas ({motivo}).", status
        )

    def _esperar_vez(self):
        if self._ultima_requisicao is not None:
            falta = self.intervalo_minimo - (self._relogio() - self._ultima_requisicao)
            if falta > 0:
                self._dormir(falta)
        self._ultima_requisicao = self._relogio()

    @staticmethod
    def _gravar(arquivo: Path, conteudo: bytes):
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        temporario = arquivo.with_name(arquivo.name + ".tmp")
        temporario.write_bytes(conteudo)
        temporario.replace(arquivo)

    def salvar_bronze(self, tabela: str, linhas: list[dict], particao: str) -> int:
        """Grava linhas em data/bronze/<fonte>/<tabela>/<particao>.parquet."""
        return salvar_parquet(self.caminhos, self.fonte, tabela, linhas, particao)


def salvar_parquet(caminhos: Caminhos, fonte: str, tabela: str, linhas: list[dict], particao: str) -> int:
    pasta = caminhos.bronze / fonte / tabela
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / f"{particao}.parquet"
    temporario = pasta / f"{particao}.parquet.tmp"
    pq.write_table(pa.Table.from_pylist(linhas, schema=ESQUEMAS[tabela]), temporario)
    temporario.replace(destino)
    return len(linhas)


def texto(valor) -> str | None:
    """IDs viram texto, porque cada fonte usa um tipo diferente."""
    return None if valor is None else str(valor)
