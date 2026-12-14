"""football-data.org (API v4): Brasileirão Série A (BSA) e Copa do Mundo (WC)."""

from datetime import datetime, timedelta, timezone

from analistajr.collectors.base import Collector, ErroColeta, texto
from analistajr.config import chave_football_data

URL = "https://api.football-data.org/v4/competitions"
COMPETICOES = ("BSA", "WC")
BRASILIA = timezone(timedelta(hours=-3))
SITUACOES = {
    "SCHEDULED": "agendada",
    "TIMED": "agendada",
    "IN_PLAY": "em andamento",
    "PAUSED": "em andamento",
    "FINISHED": "encerrada",
    "AWARDED": "decidida fora de campo",
    "POSTPONED": "adiada",
    "SUSPENDED": "suspensa",
    "CANCELLED": "cancelada",
}


def placar(score: dict) -> tuple:
    """Devolve (gols_casa, gols_fora, penaltis_casa, penaltis_fora).

    Na API v4 o `fullTime` de um jogo decidido nos pênaltis soma as cobranças,
    então elas são descontadas do placar.
    """
    total = score.get("fullTime") or {}
    penaltis = score.get("penalties") or {}
    casa, fora = total.get("home"), total.get("away")
    pen_casa, pen_fora = penaltis.get("home"), penaltis.get("away")
    if score.get("duration") == "PENALTY_SHOOTOUT" and None not in (casa, fora, pen_casa, pen_fora):
        casa, fora = casa - pen_casa, fora - pen_fora
    return casa, fora, pen_casa, pen_fora


class FootballDataCollector(Collector):
    fonte = "football_data"
    intervalo_minimo = 6.5  # plano gratuito: 10 requisições por minuto

    def __init__(self, *args, chave: str | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.chave = chave or chave_football_data()

    def coletar(self, competicoes=COMPETICOES, temporada: int | None = None) -> dict[str, int]:
        if not self.chave:
            raise ErroColeta(
                "Falta a chave do football-data.org. Copie .env.example para .env "
                "e preencha FOOTBALL_DATA_KEY."
            )
        total = {"partidas": 0, "clubes": 0, "jogadores": 0}
        for codigo in competicoes:
            for tabela, quantidade in self._coletar_competicao(codigo, temporada).items():
                total[tabela] += quantidade
        return total

    def _buscar(self, codigo: str, recurso: str, temporada: int | None):
        try:
            return self.buscar_json(
                f"{URL}/{codigo}/{recurso}",
                f"{codigo}_{temporada or 'atual'}_{recurso}",
                params={"season": temporada} if temporada else None,
                headers={"X-Auth-Token": self.chave},
                validade=6 * 3600,
            )
        except ErroColeta as erro:
            if erro.status in (400, 403, 404):
                raise ErroColeta(
                    f"O football-data.org recusou {codigo} {temporada or '(atual)'} "
                    f"(HTTP {erro.status}). Confira a chave e se o seu plano inclui essa temporada.",
                    erro.status,
                ) from erro
            raise

    def _coletar_competicao(self, codigo: str, temporada: int | None) -> dict[str, int]:
        resposta = self._buscar(codigo, "matches", temporada)
        equipes = self._buscar(codigo, "teams", temporada)

        partidas, ano = [], temporada
        for jogo in resposta["matches"]:
            ano = int(jogo["season"]["startDate"][:4])
            casa, fora = jogo.get("homeTeam") or {}, jogo.get("awayTeam") or {}
            gols_casa, gols_fora, pen_casa, pen_fora = placar(jogo.get("score") or {})
            inicio = datetime.fromisoformat(jogo["utcDate"].replace("Z", "+00:00"))
            arbitros = jogo.get("referees") or []
            partidas.append(
                {
                    "fonte": self.fonte,
                    "partida_id": str(jogo["id"]),
                    "competicao_id": codigo,
                    "competicao": (resposta.get("competition") or {}).get("name", codigo),
                    "temporada": str(ano),
                    "data": inicio.astimezone(BRASILIA).date(),
                    "rodada": texto(jogo.get("matchday")),
                    "fase": jogo.get("group") or jogo.get("stage"),
                    "clube_casa_id": texto(casa.get("id")),
                    "clube_casa": casa.get("name"),
                    "clube_fora_id": texto(fora.get("id")),
                    "clube_fora": fora.get("name"),
                    "gols_casa": gols_casa,
                    "gols_fora": gols_fora,
                    "penaltis_casa": pen_casa,
                    "penaltis_fora": pen_fora,
                    "arbitro": arbitros[0].get("name") if arbitros else None,
                    "situacao": SITUACOES.get(jogo.get("status"), jogo.get("status")),
                }
            )

        clubes, jogadores = [], {}
        for equipe in equipes["teams"]:
            clubes.append(
                {
                    "fonte": self.fonte,
                    "clube_id": str(equipe["id"]),
                    "nome": equipe.get("shortName") or equipe.get("name"),
                    "sigla": equipe.get("tla"),
                    "pais": (equipe.get("area") or {}).get("name"),
                }
            )
            for j in equipe.get("squad") or []:
                jogadores[str(j["id"])] = {
                    "fonte": self.fonte,
                    "jogador_id": str(j["id"]),
                    "nome": j.get("name"),
                    "apelido": j.get("name"),
                    "posicao": j.get("position"),
                    "clube_id": str(equipe["id"]),
                    "nacionalidade": j.get("nationality"),
                    "data_nascimento": j.get("dateOfBirth"),
                }

        particao = f"{codigo}_{ano or 'atual'}"
        return {
            "partidas": self.salvar_bronze("partidas", partidas, particao),
            "clubes": self.salvar_bronze("clubes", clubes, particao),
            "jogadores": self.salvar_bronze("jogadores", list(jogadores.values()), particao),
        }
