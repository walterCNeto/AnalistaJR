"""PFF FC, Copa do Mundo 2022: lê o pacote que você colocou em data/manual/pff/.

Não baixa nada (o acesso é pedido à PFF). Procura, em qualquer subpasta:
  <jogo>.jsonl ou <jogo>.jsonl.bz2            tracking
  <pasta com "meta" no nome>/<jogo>.json      dados do jogo
  <pasta com "roster" no nome>/<jogo>.json    escalação
"""

import bz2
import json
from datetime import date
from pathlib import Path

from kloppy import pff

from analistajr import fisico
from analistajr.collectors.rastreamento import (
    ColetorRastreamento,
    elenco_do_kloppy,
    quadros_do_kloppy,
    somar,
)

# Os dados têm 29,97 quadros por segundo; um terço (~10) basta e poupa memória
AMOSTRAGEM = 1 / 3


def posicoes_estimadas(tracking: Path, elenco: list[dict]) -> set:
    """(frame, jogador_id) que a PFF marcou como ESTIMATED (fora da câmera)."""
    por_camisa = {(j["lado"], int(j["camisa"])): j["jogador_id"] for j in elenco}
    abrir = bz2.open if tracking.suffix == ".bz2" else open
    estimadas = set()
    with abrir(tracking, "rb") as linhas:
        for linha in linhas:
            quadro = json.loads(linha)
            for chave, lado in (("homePlayers", "casa"), ("awayPlayers", "fora")):
                for jogador in quadro.get(chave) or []:
                    if jogador.get("visibility") == "ESTIMATED":
                        jogador_id = por_camisa.get((lado, int(jogador["jerseyNum"])))
                        estimadas.add((quadro["frameNum"], jogador_id))
    return estimadas


class PFFCollector(ColetorRastreamento):
    fonte = "pff"

    @property
    def pasta(self) -> Path:
        return self.caminhos.manual / "pff"

    def jogos(self) -> dict[str, dict[str, Path]]:
        """Jogos que têm os três arquivos."""
        achados: dict[str, dict[str, Path]] = {}
        for arquivo in sorted(self.pasta.rglob("*")):
            nome = arquivo.name.lower()
            jogo = arquivo.name.split(".")[0]
            pasta = arquivo.parent.name.lower()
            if nome.endswith((".jsonl", ".jsonl.bz2")):
                achados.setdefault(jogo, {})["tracking"] = arquivo
            elif nome.endswith(".json") and "meta" in pasta:
                achados.setdefault(jogo, {})["meta"] = arquivo
            elif nome.endswith(".json") and "roster" in pasta:
                achados.setdefault(jogo, {})["roster"] = arquivo
        return {jogo: arquivos for jogo, arquivos in achados.items() if len(arquivos) == 3}

    def coletar(self, partida: str | None = None) -> dict[str, int]:
        if not self.pasta.is_dir():
            print(f"Aviso: a pasta {self.pasta} não existe; nada a fazer. Veja docs/FONTES.md.")
            return {}
        jogos = self.jogos()
        if partida:
            jogos = {j: a for j, a in jogos.items() if j == partida}
        if not jogos:
            alvo = f" (partida {partida})" if partida else ""
            print(f"Aviso: nenhum jogo com tracking, metadata e roster em {self.pasta}{alvo}.")
            return {}
        total: dict[str, int] = {}
        for numero, (partida_id, arquivos) in enumerate(jogos.items(), start=1):
            pronto = fisico.arquivo_quadros(self.caminhos, self.fonte, partida_id).exists()
            if pronto and not (self.atualizar or partida):
                print(f"  jogo {partida_id}: já convertido (use --atualizar para refazer)")
                continue
            print(f"  jogo {numero}/{len(jogos)} (id {partida_id}), pode demorar", flush=True)
            somar(total, self._coletar_jogo(partida_id, arquivos))
        return total

    def _coletar_jogo(self, partida_id: str, arquivos: dict[str, Path]) -> dict[str, int]:
        dataset = pff.load_tracking(
            meta_data=arquivos["meta"],
            roster_meta_data=arquivos["roster"],
            raw_data=arquivos["tracking"],
            sample_rate=AMOSTRAGEM,
            coordinates="pff",
        )
        elenco = elenco_do_kloppy(dataset)
        info = json.loads(arquivos["meta"].read_bytes())[0]
        quando = str(info.get("date") or "")[:10]
        return self.gravar_partida(
            partida_id,
            quadros_do_kloppy(dataset, posicoes_estimadas(arquivos["tracking"], elenco)),
            elenco,
            competicao="Copa do Mundo (PFF)",
            temporada="2022",
            data=date.fromisoformat(quando) if quando else None,
            estadio=(info.get("stadium") or {}).get("name"),
        )
