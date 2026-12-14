"""openfootball (domínio público): ligas em football.json e Copa em worldcup.json."""

import re
from datetime import date

from analistajr.collectors.base import Collector, ErroColeta

URL = "https://raw.githubusercontent.com/openfootball"


def placar(score) -> tuple:
    """Devolve (gols_casa, gols_fora, penaltis_casa, penaltis_fora).

    O placar pode vir como {"ft": [..], "et": [..], "p": [..]} ou, em alguns
    0 a 0, direto como uma lista [0, 0].
    """
    if not score:
        return None, None, None, None
    if isinstance(score, list):
        score = {"ft": score}
    gols = score.get("et") or score.get("ft") or [None, None]
    penaltis = score.get("p") or [None, None]
    return gols[0], gols[1], penaltis[0], penaltis[1]


class OpenFootballCollector(Collector):
    fonte = "openfootball"
    intervalo_minimo = 0.5

    def coletar(self, competicao: str = "br.1", temporada: str | None = None) -> dict[str, int]:
        temporada = temporada or str(date.today().year)
        if not re.fullmatch(r"\d{4}(-\d{2})?", temporada):
            raise ErroColeta("Temporada do openfootball deve ser como 2026 ou 2025-26.")
        if not re.fullmatch(r"[a-z]+(\.[a-z0-9]+)?", competicao):
            raise ErroColeta("Competição do openfootball deve ser como br.1, en.1 ou copa.")

        if competicao == "copa":
            url = f"{URL}/worldcup.json/master/{temporada}/worldcup.json"
        else:
            url = f"{URL}/football.json/master/{temporada}/{competicao}.json"
        particao = f"{competicao}_{temporada}"
        try:
            dados = self.buscar_json(url, particao, validade=6 * 3600)
        except ErroColeta as erro:
            if erro.status == 404:
                raise ErroColeta(
                    f"O openfootball não tem {competicao} na temporada {temporada}."
                ) from erro
            raise

        partidas, clubes = [], {}
        for jogo in dados["matches"]:
            casa, fora, dia = jogo["team1"], jogo["team2"], jogo.get("date")
            gols_casa, gols_fora, pen_casa, pen_fora = placar(jogo.get("score"))
            for nome in (casa, fora):
                clubes[nome] = {"fonte": self.fonte, "clube_id": nome, "nome": nome}
            partidas.append(
                {
                    "fonte": self.fonte,
                    "partida_id": f"{particao}|{dia}|{casa}|{fora}",
                    "competicao_id": competicao,
                    "competicao": dados.get("name", competicao),
                    "temporada": temporada,
                    "data": date.fromisoformat(dia) if dia else None,
                    "rodada": jogo.get("round"),
                    "fase": jogo.get("group"),
                    "clube_casa_id": casa,
                    "clube_casa": casa,
                    "clube_fora_id": fora,
                    "clube_fora": fora,
                    "gols_casa": gols_casa,
                    "gols_fora": gols_fora,
                    "penaltis_casa": pen_casa,
                    "penaltis_fora": pen_fora,
                    "estadio": jogo.get("ground"),
                    "situacao": "encerrada" if gols_casa is not None else "sem placar",
                }
            )
        return {
            "partidas": self.salvar_bronze("partidas", partidas, particao),
            "clubes": self.salvar_bronze("clubes", list(clubes.values()), particao),
        }
