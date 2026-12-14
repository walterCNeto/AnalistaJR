"""StatsBomb Open Data: partidas, escalações e eventos.

Lê os JSONs direto do repositório oficial, para guardar o bruto e passar pelo
cache e pelas novas tentativas da classe base.
"""

from datetime import date

from analistajr.collectors.base import Collector, ErroColeta, texto

URL = "https://raw.githubusercontent.com/statsbomb/open-data/master/data"

TIPOS = {
    "50/50": "Dividida",
    "Bad Behaviour": "Cartão",
    "Ball Receipt*": "Recebimento",
    "Ball Recovery": "Recuperação",
    "Block": "Bloqueio",
    "Carry": "Condução",
    "Clearance": "Corte",
    "Dispossessed": "Desarmado",
    "Dribble": "Drible",
    "Dribbled Past": "Driblado",
    "Duel": "Duelo",
    "Error": "Erro",
    "Foul Committed": "Falta cometida",
    "Foul Won": "Falta sofrida",
    "Goal Keeper": "Goleiro",
    "Half End": "Fim do tempo",
    "Half Start": "Início do tempo",
    "Injury Stoppage": "Paralisação por lesão",
    "Interception": "Interceptação",
    "Miscontrol": "Domínio errado",
    "Offside": "Impedimento",
    "Own Goal Against": "Gol contra",
    "Own Goal For": "Gol contra a favor",
    "Pass": "Passe",
    "Player Off": "Jogador saiu",
    "Player On": "Jogador voltou",
    "Pressure": "Pressão",
    "Referee Ball-Drop": "Bola ao chão",
    "Shield": "Proteção de bola",
    "Shot": "Chute",
    "Starting XI": "Escalação inicial",
    "Substitution": "Substituição",
    "Tactical Shift": "Mudança tática",
}
RESULTADOS_PASSE = {
    None: "Certo",
    "Incomplete": "Errado",
    "Out": "Saiu do campo",
    "Pass Offside": "Impedimento",
    "Unknown": "Desconhecido",
    "Injury Clearance": "Bola para atendimento",
}
RESULTADOS_CHUTE = {
    "Goal": "Gol",
    "Saved": "Defendido",
    "Saved Off Target": "Defendido",
    "Saved to Post": "Defendido",
    "Off T": "Para fora",
    "Wayward": "Para fora",
    "Blocked": "Bloqueado",
    "Post": "Trave",
}
# None = não dá para dizer se o passe foi certo ou errado
PASSE_CERTO = {None: True, "Incomplete": False, "Out": False, "Pass Offside": False}


def normalizar_evento(evento: dict, partida_id: str) -> dict:
    tipo = evento["type"]["name"]
    passe = evento.get("pass") or {}
    chute = evento.get("shot") or {}
    local = evento.get("location") or [None, None]
    fim = (
        passe.get("end_location")
        or chute.get("end_location")
        or (evento.get("carry") or {}).get("end_location")
        or [None, None]
    )
    resultado = passe_certo = None
    if tipo == "Pass":
        original = (passe.get("outcome") or {}).get("name")
        resultado = RESULTADOS_PASSE.get(original, original)
        passe_certo = PASSE_CERTO.get(original)
    elif tipo == "Shot":
        original = (chute.get("outcome") or {}).get("name")
        resultado = RESULTADOS_CHUTE.get(original, original)
    time_ = evento.get("team") or {}
    jogador = evento.get("player") or {}
    destinatario = passe.get("recipient") or {}
    return {
        "fonte": "statsbomb",
        "partida_id": partida_id,
        "evento_id": evento["id"],
        "indice": evento.get("index"),
        "periodo": evento.get("period"),
        "minuto": evento.get("minute"),
        "segundo": evento.get("second"),
        "tipo": TIPOS.get(tipo, tipo),
        "clube_id": texto(time_.get("id")),
        "clube": time_.get("name"),
        "jogador_id": texto(jogador.get("id")),
        "jogador": jogador.get("name"),
        "x": local[0],
        "y": local[1],
        "x_fim": fim[0],
        "y_fim": fim[1],
        "destinatario_id": texto(destinatario.get("id")),
        "destinatario": destinatario.get("name"),
        "resultado": resultado,
        "passe_certo": passe_certo,
        "xg": chute.get("statsbomb_xg"),
    }


class StatsBombCollector(Collector):
    fonte = "statsbomb"
    intervalo_minimo = 0.2

    def coletar(self, competicao: int, temporada: int) -> dict[str, int]:
        try:
            partidas = self.buscar_json(
                f"{URL}/matches/{competicao}/{temporada}.json",
                f"partidas_{competicao}_{temporada}",
                validade=86400,
            )
        except ErroColeta as erro:
            if erro.status == 404:
                raise ErroColeta(
                    f"A StatsBomb não tem a competição {competicao}, temporada {temporada}. "
                    f"Veja a lista em {URL}/competitions.json"
                ) from erro
            raise

        linhas_partidas, clubes, jogadores, total_eventos = [], {}, {}, 0
        sumulas = []
        for numero, partida in enumerate(partidas, start=1):
            partida_id = str(partida["match_id"])
            print(f"  partida {numero}/{len(partidas)} (id {partida_id})", flush=True)
            eventos = self.buscar_json(f"{URL}/events/{partida_id}.json", f"eventos_{partida_id}")
            escalacoes = self.buscar_json(
                f"{URL}/lineups/{partida_id}.json", f"escalacoes_{partida_id}"
            )

            casa, fora = partida["home_team"], partida["away_team"]
            for dados, lado in ((casa, "home"), (fora, "away")):
                clube_id = str(dados[f"{lado}_team_id"])
                clubes[clube_id] = {
                    "fonte": self.fonte,
                    "clube_id": clube_id,
                    "nome": dados[f"{lado}_team_name"],
                    "pais": (dados.get("country") or {}).get("name"),
                }
            for equipe in escalacoes:
                for j in equipe["lineup"]:
                    posicoes = j.get("positions") or []
                    sumulas.append(
                        {
                            "fonte": self.fonte,
                            "partida_id": partida_id,
                            "jogador_id": str(j["player_id"]),
                            "jogador": j["player_name"],
                            "apelido": j.get("player_nickname"),
                            "clube_id": str(equipe["team_id"]),
                            "camisa": j.get("jersey_number"),
                        }
                    )
                    anterior = jogadores.get(str(j["player_id"]), {})
                    jogadores[str(j["player_id"])] = {
                        "fonte": self.fonte,
                        "jogador_id": str(j["player_id"]),
                        "nome": j["player_name"],
                        "apelido": j.get("player_nickname") or j["player_name"],
                        "posicao": posicoes[0]["position"] if posicoes else anterior.get("posicao"),
                        "clube_id": str(equipe["team_id"]),
                        "nacionalidade": (j.get("country") or {}).get("name"),
                    }

            linhas_partidas.append(self._linha_partida(partida, eventos))
            total_eventos += self.salvar_bronze(
                "eventos", [normalizar_evento(e, partida_id) for e in eventos], partida_id
            )

        particao = f"{competicao}_{temporada}"
        return {
            "partidas": self.salvar_bronze("partidas", linhas_partidas, particao),
            "clubes": self.salvar_bronze("clubes", list(clubes.values()), particao),
            "jogadores": self.salvar_bronze("jogadores", list(jogadores.values()), particao),
            "escalacoes": self.salvar_bronze("escalacoes", sumulas, particao),
            "eventos": total_eventos,
        }

    def _linha_partida(self, partida: dict, eventos: list[dict]) -> dict:
        casa, fora = partida["home_team"], partida["away_team"]
        # Disputa de pênaltis é o período 5 e não entra no placar
        disputa = [e for e in eventos if e.get("period") == 5 and e["type"]["name"] == "Shot"]
        convertidos = [
            e["team"]["id"] for e in disputa if e["shot"]["outcome"]["name"] == "Goal"
        ]
        return {
            "fonte": self.fonte,
            "partida_id": str(partida["match_id"]),
            "competicao_id": str(partida["competition"]["competition_id"]),
            "competicao": partida["competition"]["competition_name"],
            "temporada": partida["season"]["season_name"],
            "data": date.fromisoformat(partida["match_date"]),
            "rodada": texto(partida.get("match_week")),
            "fase": (partida.get("competition_stage") or {}).get("name"),
            "clube_casa_id": str(casa["home_team_id"]),
            "clube_casa": casa["home_team_name"],
            "clube_fora_id": str(fora["away_team_id"]),
            "clube_fora": fora["away_team_name"],
            "gols_casa": partida.get("home_score"),
            "gols_fora": partida.get("away_score"),
            "penaltis_casa": convertidos.count(casa["home_team_id"]) if disputa else None,
            "penaltis_fora": convertidos.count(fora["away_team_id"]) if disputa else None,
            "estadio": (partida.get("stadium") or {}).get("name"),
            "arbitro": (partida.get("referee") or {}).get("name"),
            "situacao": "encerrada",
        }
