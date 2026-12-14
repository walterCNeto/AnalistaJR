"""Brasileirão Série A de temporadas antigas, para os modelos de projeção.

- footballcsv (repositório cache.wfb): 2003 a 2017, em CSV;
- openfootball (repositório south-america): 2018 a 2025, em texto "Football.TXT".

A temporada atual vem de football-data.org, openfootball (JSON) e transfermarkt.
"""

import csv
import io
import re
from datetime import date, datetime

from analistajr.collectors.base import Collector, ErroColeta

URL_CSV = "https://raw.githubusercontent.com/footballcsv/cache.wfb/master/{ano}/br.1.csv"
URL_TXT = "https://raw.githubusercontent.com/openfootball/south-america/master/brazil/{ano}_br1.txt"
ANOS_CSV = range(2003, 2018)
ANOS_TXT = range(2018, 2026)
COMPETICAO = "Campeonato Brasileiro Série A"

_MESES = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
_DIA = re.compile(r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) ([A-Z][a-z]{2}) (\d{1,2})(?: (\d{4}))?")
_JOGO = re.compile(
    r"(?:\d{1,2}:\d{2}\s+)?(?P<casa>.+?)\s+v\s+(?P<fora>.+?)"
    r"(?:\s+(?P<gc>\d+)-(?P<gf>\d+)(?:\s+\(\d+-\d+\))?)?"
)
_RODADA = re.compile(r"(?:▪\s*)?Matchday (\d+)")


def ler_csv(texto: str) -> list[dict]:
    """Jogos de um CSV do footballcsv. "(*)" marca resultado decidido fora de campo."""
    jogos = []
    for linha in csv.DictReader(io.StringIO(texto)):
        placar = re.match(r"(\d+)-(\d+)", linha.get("FT") or "")
        comentario = (linha.get("Comments") or "").strip()
        situacao = "encerrada" if placar else "sem placar"
        if comentario == "awd.":
            situacao = "decidida fora de campo"
        elif comentario == "cancelled":
            situacao = "cancelada"
        jogos.append(
            {
                "rodada": linha.get("Round"),
                "data": datetime.strptime(linha["Date"], "%a %b %d %Y").date(),
                "casa": linha["Team 1"].strip(),
                "fora": linha["Team 2"].strip(),
                "gols_casa": int(placar[1]) if placar else None,
                "gols_fora": int(placar[2]) if placar else None,
                "situacao": situacao,
            }
        )
    return jogos


def ler_txt(texto: str, temporada: int) -> list[dict]:
    """Jogos de um arquivo Football.TXT. A data vale até aparecer outra; o ano,
    quando omitido, é o da última data que o trouxe."""
    jogos, rodada, dia, ano = [], None, None, temporada
    for linha in texto.splitlines():
        linha = linha.strip()
        if not linha or linha.startswith(("#", "=")):
            continue
        if achado := _RODADA.fullmatch(linha):
            rodada = achado[1]
        elif achado := _DIA.fullmatch(linha):
            ano = int(achado[3] or ano)
            dia = date(ano, _MESES[achado[1]], int(achado[2]))
        elif achado := _JOGO.fullmatch(linha):
            jogou = achado["gc"] is not None
            jogos.append(
                {
                    "rodada": rodada,
                    "data": dia,
                    "casa": achado["casa"],
                    "fora": achado["fora"],
                    "gols_casa": int(achado["gc"]) if jogou else None,
                    "gols_fora": int(achado["gf"]) if jogou else None,
                    "situacao": "encerrada" if jogou else "sem placar",
                }
            )
        else:
            raise ErroColeta(f"Linha não reconhecida no arquivo de {temporada}: {linha!r}")
    return jogos


class _Historico(Collector):
    intervalo_minimo = 0.5
    url = ""
    extensao = ""
    sufixo = ""

    def ler(self, texto: str, ano: int) -> list[dict]:
        raise NotImplementedError

    def coletar(self, anos) -> dict[str, int]:
        total = {"partidas": 0, "clubes": 0}
        for ano in anos:
            arquivo = self.baixar_arquivo(self.url.format(ano=ano), f"br1_{ano}.{self.extensao}")
            particao = f"br.1_{ano}{self.sufixo}"
            partidas, clubes = [], {}
            for jogo in self.ler(arquivo.read_text(encoding="utf-8-sig"), ano):
                casa, fora = jogo["casa"], jogo["fora"]
                for nome in (casa, fora):
                    clubes[nome] = {
                        "fonte": self.fonte,
                        "clube_id": nome,
                        "nome": nome,
                        "pais": "Brazil",
                        "tipo": "clube",
                    }
                partidas.append(
                    {
                        "fonte": self.fonte,
                        "partida_id": f"br.1_{ano}|{jogo['data']}|{casa}|{fora}",
                        "competicao_id": "br.1",
                        "competicao": COMPETICAO,
                        "temporada": str(ano),
                        "data": jogo["data"],
                        "rodada": jogo["rodada"],
                        "clube_casa_id": casa,
                        "clube_casa": casa,
                        "clube_fora_id": fora,
                        "clube_fora": fora,
                        "gols_casa": jogo["gols_casa"],
                        "gols_fora": jogo["gols_fora"],
                        "situacao": jogo["situacao"],
                    }
                )
            total["partidas"] += self.salvar_bronze("partidas", partidas, particao)
            total["clubes"] += self.salvar_bronze("clubes", list(clubes.values()), particao)
        return total


class FootballCsvCollector(_Historico):
    fonte = "footballcsv"
    url = URL_CSV
    extensao = "csv"

    def ler(self, texto: str, ano: int) -> list[dict]:
        return ler_csv(texto)

    def coletar(self, anos=ANOS_CSV) -> dict[str, int]:
        return super().coletar(anos)


class OpenFootballTxtCollector(_Historico):
    fonte = "openfootball"
    url = URL_TXT
    extensao = "txt"
    sufixo = "_txt"  # não sobrescreve o JSON de `coletar openfootball`

    def ler(self, texto: str, ano: int) -> list[dict]:
        return ler_txt(texto, ano)

    def coletar(self, anos=ANOS_TXT) -> dict[str, int]:
        return super().coletar(anos)
