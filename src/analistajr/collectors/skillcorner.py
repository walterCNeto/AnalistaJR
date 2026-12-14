"""SkillCorner Open Data: tracking de transmissão da A-League 2024/2025 (licença MIT)."""

import json
from datetime import datetime

import pandas as pd
from kloppy import skillcorner

from analistajr.collectors.base import ErroColeta
from analistajr.collectors.rastreamento import (
    ColetorRastreamento,
    elenco_do_kloppy,
    quadros_do_kloppy,
    somar,
)

URL = "https://raw.githubusercontent.com/SkillCorner/opendata/master/data"
# Os arquivos de tracking estão no Git LFS: o endereço comum devolve só um ponteiro
URL_LFS = "https://media.githubusercontent.com/media/SkillCorner/opendata/master/data"


def posicoes_estimadas(arquivo) -> set:
    """(frame, jogador_id) das posições que o SkillCorner extrapolou (fora da câmera)."""
    estimadas = set()
    with open(arquivo, "rb") as linhas:
        for linha in linhas:
            quadro = json.loads(linha)
            for jogador in quadro.get("player_data") or []:
                if jogador.get("is_detected") is False:
                    estimadas.add((quadro["frame"], str(jogador["player_id"])))
    return estimadas


class SkillCornerCollector(ColetorRastreamento):
    fonte = "skillcorner"

    def coletar(self, partida: str | None = None, todas: bool = False) -> dict[str, int]:
        """Sem argumentos, coleta a primeira partida da lista (cada uma tem ~90 MB)."""
        lista = self.buscar_json(f"{URL}/matches.json", "partidas", validade=86400)
        ids = [str(p["id"]) for p in lista]
        if partida:
            if partida not in ids:
                raise ErroColeta(f"Partida {partida} não existe. Disponíveis: {', '.join(ids)}")
            ids = [partida]
        elif not todas:
            ids = ids[:1]

        total: dict[str, int] = {}
        for numero, partida_id in enumerate(ids, start=1):
            print(f"  partida {numero}/{len(ids)} (id {partida_id})", flush=True)
            somar(total, self._coletar_partida(partida_id))
        return total

    def _coletar_partida(self, partida_id: str) -> dict[str, int]:
        pasta = f"matches/{partida_id}"
        meta = self.baixar_arquivo(
            f"{URL}/{pasta}/{partida_id}_match.json", f"{partida_id}_partida.json"
        )
        tracking = self.baixar_arquivo(
            f"{URL_LFS}/{pasta}/{partida_id}_tracking_extrapolated.jsonl",
            f"{partida_id}_tracking.jsonl",
        )
        eventos = self.baixar_arquivo(
            f"{URL}/{pasta}/{partida_id}_dynamic_events.csv", f"{partida_id}_dynamic_events.csv"
        )

        # Bronze dos eventos dinâmicos: cópia fiel, tudo como texto
        destino = self.caminhos.bronze / self.fonte / "eventos_dinamicos" / f"partida_id={partida_id}"
        destino.mkdir(parents=True, exist_ok=True)
        pd.read_csv(eventos, dtype="string").to_parquet(destino / "eventos.parquet", index=False)

        info = json.loads(meta.read_bytes())
        dataset = skillcorner.load(meta, tracking, coordinates="skillcorner")
        elenco = elenco_do_kloppy(dataset)
        apelidos = {str(p["id"]): p.get("short_name") for p in info["players"]}
        for jogador in elenco:
            jogador["jogador"] = apelidos.get(jogador["jogador_id"]) or jogador["jogador"]

        edicao = info.get("competition_edition") or {}
        quando = info.get("date_time")
        return self.gravar_partida(
            partida_id,
            quadros_do_kloppy(dataset, posicoes_estimadas(tracking)),
            elenco,
            competicao=(edicao.get("competition") or {}).get("name") or "A-League",
            temporada=(edicao.get("season") or {}).get("name"),
            data=datetime.fromisoformat(quando.replace("Z", "+00:00")).date() if quando else None,
            gols=(info.get("home_team_score"), info.get("away_team_score")),
            estadio=(info.get("stadium") or {}).get("name"),
        )
