"""Cartola FC: atletas do mercado e pontuados por rodada (só a temporada atual)."""

from analistajr.collectors.base import Collector, ErroColeta, texto
from analistajr.esquemas import SCOUTS

URL = "https://api.cartola.globo.com"
MERCADO_ENCERRADO = 6  # status_mercado no fim da temporada


class CartolaCollector(Collector):
    fonte = "cartola"
    intervalo_minimo = 1.0

    def coletar(self, temporada: int | None = None, rodada: int | None = None) -> dict[str, int]:
        status = self.buscar_json(f"{URL}/mercado/status", "status", validade=600)
        atual = status["temporada"]
        if temporada and temporada != atual:
            raise ErroColeta(
                f"A API do Cartola só entrega a temporada atual ({atual}), não {temporada}."
            )
        acabou = status["status_mercado"] == MERCADO_ENCERRADO or status.get("game_over", False)
        ultima = status["rodada_atual"] if acabou else status["rodada_atual"] - 1
        rodadas = [rodada] if rodada else list(range(1, ultima + 1))

        mercado = self.buscar_json(f"{URL}/atletas/mercado", f"mercado_{atual}", validade=600)
        posicoes = {str(k): v["nome"] for k, v in mercado["posicoes"].items()}
        clubes: dict[str, dict] = {}
        jogadores: dict[str, dict] = {}
        self._juntar_clubes(clubes, mercado.get("clubes"))

        total_scouts = 0
        for numero in rodadas:
            dados = self._buscar_rodada(atual, numero, ultima, acabou)
            if not dados:
                print(f"  rodada {numero}: sem pontuação disponível", flush=True)
                continue
            self._juntar_clubes(clubes, dados.get("clubes"))
            linhas = []
            for atleta_id, atleta in dados["atletas"].items():
                posicao = posicoes.get(str(atleta.get("posicao_id")))
                scout = atleta.get("scout") or {}
                linhas.append(
                    {
                        "fonte": self.fonte,
                        "temporada": atual,
                        "rodada": numero,
                        "jogador_id": str(atleta_id),
                        "apelido": atleta.get("apelido"),
                        "clube_id": texto(atleta.get("clube_id")),
                        "posicao": posicao,
                        "pontos": atleta.get("pontuacao"),
                        "entrou_em_campo": atleta.get("entrou_em_campo"),
                        **{coluna: scout.get(sigla, 0) for sigla, coluna in SCOUTS.items()},
                    }
                )
                jogadores[str(atleta_id)] = {
                    "fonte": self.fonte,
                    "jogador_id": str(atleta_id),
                    "nome": atleta.get("apelido"),
                    "apelido": atleta.get("apelido"),
                    "posicao": posicao,
                    "clube_id": texto(atleta.get("clube_id")),
                }
            total_scouts += self.salvar_bronze("scouts", linhas, f"{atual}_{numero:02d}")

        # O mercado é mais completo e atual do que as rodadas
        for atleta in mercado["atletas"]:
            jogadores[str(atleta["atleta_id"])] = {
                "fonte": self.fonte,
                "jogador_id": str(atleta["atleta_id"]),
                "nome": atleta.get("nome"),
                "apelido": atleta.get("apelido"),
                "posicao": posicoes.get(str(atleta.get("posicao_id"))),
                "clube_id": texto(atleta.get("clube_id")),
                "preco_cartoletas": atleta.get("preco_num"),
                "media_cartola": atleta.get("media_num"),
            }

        usados = {j["clube_id"] for j in jogadores.values()}
        return {
            "clubes": self.salvar_bronze(
                "clubes", [c for i, c in clubes.items() if i in usados], str(atual)
            ),
            "jogadores": self.salvar_bronze("jogadores", list(jogadores.values()), str(atual)),
            "scouts": total_scouts,
        }

    def _buscar_rodada(self, temporada: int, rodada: int, ultima: int, acabou: bool):
        url = f"{URL}/atletas/pontuados/{rodada}"
        if rodada > ultima:  # em andamento: nunca reaproveitar como resultado final
            return self.buscar_json(url, f"pontuados_{temporada}_{rodada:02d}_parcial", validade=0)
        # A última rodada ainda pode receber correções
        validade = 3600 if rodada == ultima and not acabou else None
        return self.buscar_json(url, f"pontuados_{temporada}_{rodada:02d}", validade=validade)

    def _juntar_clubes(self, clubes: dict, novos: dict | None):
        """Alguns retornos trazem só a sigla no nome; guarda o nome mais completo."""
        for clube_id, clube in (novos or {}).items():
            sigla = clube.get("abreviacao")
            nome = clube.get("nome_fantasia")
            completo = bool(nome) and nome != sigla
            if not completo:
                nome = (clube.get("slug") or sigla or "").replace("-", " ").title()
            anterior = clubes.get(str(clube_id))
            if anterior is None or completo:
                clubes[str(clube_id)] = {
                    "fonte": self.fonte,
                    "clube_id": str(clube_id),
                    "nome": nome,
                    "sigla": sigla,
                    "pais": "Brasil",
                }
