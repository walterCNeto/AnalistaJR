"""Metrica Sports sample data: 3 jogos anônimos (campo de 105 x 68).

Os jogos 1 e 2 vêm em CSV; o jogo 3, no formato EPTS da FIFA.
"""

from kloppy import metrica

from analistajr import fisico
from analistajr.collectors.base import ErroColeta
from analistajr.collectors.rastreamento import (
    ColetorRastreamento,
    elenco_do_kloppy,
    quadros_do_kloppy,
    somar,
)

URL = "https://raw.githubusercontent.com/metrica-sports/sample-data/master/data"
JOGOS = ("1", "2", "3")
# Os dados têm 25 quadros por segundo; metade (12,5) basta e poupa memória
AMOSTRAGEM = 0.5


class MetricaCollector(ColetorRastreamento):
    fonte = "metrica"

    def coletar(self, partida: str | None = None) -> dict[str, int]:
        jogos = JOGOS
        if partida:
            numero = partida.removeprefix("jogo")
            if numero not in JOGOS:
                raise ErroColeta("Os jogos de amostra da Metrica são jogo1, jogo2 e jogo3.")
            jogos = (numero,)
        total: dict[str, int] = {}
        for numero in jogos:
            print(f"  jogo de amostra {numero}", flush=True)
            somar(total, self._coletar_jogo(numero))
        return total

    def _baixar(self, numero: str, arquivo: str):
        nome = f"Sample_Game_{numero}_{arquivo}"
        return self.baixar_arquivo(f"{URL}/Sample_Game_{numero}/{nome}", nome)

    def _carregar(self, numero: str):
        if numero == "3":
            return metrica.load_tracking_epts(
                self._baixar(numero, "metadata.xml"),
                self._baixar(numero, "tracking.txt"),
                sample_rate=AMOSTRAGEM,
                coordinates="metrica",
            )
        return metrica.load_tracking_csv(
            self._baixar(numero, "RawTrackingData_Home_Team.csv"),
            self._baixar(numero, "RawTrackingData_Away_Team.csv"),
            sample_rate=AMOSTRAGEM,
            coordinates="metrica",
        )

    def _coletar_jogo(self, numero: str) -> dict[str, int]:
        partida_id = f"jogo{numero}"
        dataset = self._carregar(numero)
        quadros = quadros_do_kloppy(dataset)
        elenco = elenco_do_kloppy(dataset)
        if numero != "3":
            # Nos CSV o kloppy inverte o eixo y, mas continua dizendo que ele cresce
            # para baixo; desfaz, seguindo a documentação da Metrica ((0,0) = topo)
            quadros["y"] = fisico.LARGURA - quadros["y"]
        # Os jogos são anônimos e os IDs se repetem entre eles: prefixa com o jogo
        quadros["jogador_id"] = partida_id + "_" + quadros["jogador_id"]
        for jogador in elenco:
            jogador["jogador_id"] = f"{partida_id}_{jogador['jogador_id']}"
            jogador["clube_id"] = f"{partida_id}_{jogador['lado']}"
            nome = "Time da casa" if jogador["lado"] == "casa" else "Visitante"
            jogador["clube"] = f"{nome} ({partida_id})"
        return self.gravar_partida(
            partida_id, quadros, elenco, competicao="Metrica (jogos de amostra)"
        )
