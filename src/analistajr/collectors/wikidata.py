"""Wikidata (CC0), pelo serviço SPARQL: técnicos, árbitros e dirigentes.

Os identificadores abaixo foram descobertos consultando o próprio Wikidata e
estão documentados em docs/FONTES.md. O escopo é pequeno de propósito: clubes
das Séries A e B do Brasileirão e seleções da Copa de 2026.
"""

import hashlib
from datetime import date

from analistajr.collectors.base import Collector

URL = "https://query.wikidata.org/sparql"
VALIDADE = 7 * 24 * 3600
LOTE = 40  # equipes por consulta, para não estourar o tempo do servidor

# Itens
SERIE_A, SERIE_B = "Q206813", "Q610175"
COPA_2026 = "Q5020214"
SELECAO_MASCULINA = "Q135408445"
SELECAO_REINO_UNIDO = "Q918214"  # vem junto por causa da Inglaterra e da Escócia
HUMANO = "Q5"
BRASIL = "Q155"
ARBITRO = "Q859528"
ARBITRO_FIFA = "Q20994440"
# Clubes da Série A de 2026 sem "Série A/B" no campo de liga do Wikidata
CLUBES_EXTRAS = {"Q2622870": "Mirassol"}

_ROTULOS = 'SERVICE wikibase:label {{ bd:serviceParam wikibase:language "{linguas}". }}'
PORTUGUES = "pt-br,pt,en,mul"
INGLES = "en,mul"

CLUBES = f"""SELECT DISTINCT ?c ?cLabel ?tm WHERE {{
  {{ VALUES ?serie {{ wd:{SERIE_A} wd:{SERIE_B} }} ?c p:P118/ps:P118 ?serie . }}
  UNION {{ VALUES ?c {{ {" ".join("wd:" + q for q in CLUBES_EXTRAS)} }} }}
  FILTER NOT EXISTS {{ ?c wdt:P31 wd:{HUMANO} }}
  OPTIONAL {{ ?c wdt:P7223 ?tm }}
  {_ROTULOS.format(linguas=PORTUGUES)}
}}"""

SELECOES = f"""SELECT DISTINCT ?c ?cLabel ?tm WHERE {{
  wd:{COPA_2026} wdt:P1923 ?time .
  ?time wdt:P1532|wdt:P17 ?pais .
  ?c wdt:P31 wd:{SELECAO_MASCULINA} ; wdt:P1532 ?pais .
  FILTER(?c != wd:{SELECAO_REINO_UNIDO})
  OPTIONAL {{ ?c wdt:P7223 ?tm }}
  {_ROTULOS.format(linguas=INGLES)}
}}"""

CLUBES_BRASILEIROS_TM = f"""SELECT DISTINCT ?c ?cLabel ?tm WHERE {{
  ?c wdt:P17 wd:{BRASIL} ; wdt:P7223 ?tm .
  {_ROTULOS.format(linguas=PORTUGUES)}
}}"""

TECNICOS = """SELECT DISTINCT ?equipe ?p ?pLabel ?papelLabel ?inicio ?fim WHERE {{
  VALUES ?equipe {{ {equipes} }}
  {{ ?equipe p:P286 ?st . ?st ps:P286 ?p . }} UNION {{ ?p p:P6087 ?st . ?st ps:P6087 ?equipe . }}
  ?p wdt:P31 wd:Q5 .
  FILTER NOT EXISTS {{ ?st wikibase:rank wikibase:DeprecatedRank }}
  OPTIONAL {{ ?st pq:P2868|pq:P3831 ?papel }}
  OPTIONAL {{ ?st pq:P580 ?inicio }}
  OPTIONAL {{ ?st pq:P582 ?fim }}
  {rotulos}
}}"""

DIRIGENTES = """SELECT DISTINCT ?equipe ?p ?pLabel ?papelLabel ?inicio ?fim WHERE {{
  VALUES ?equipe {{ {equipes} }}
  ?equipe p:P488 ?st . ?st ps:P488 ?p .
  ?p wdt:P31 wd:Q5 .
  FILTER NOT EXISTS {{ ?st wikibase:rank wikibase:DeprecatedRank }}
  OPTIONAL {{ ?st pq:P2868|pq:P3831 ?papel }}
  OPTIONAL {{ ?st pq:P580 ?inicio }}
  OPTIONAL {{ ?st pq:P582 ?fim }}
  {rotulos}
}}"""

ARBITROS = f"""SELECT DISTINCT ?p ?pLabel ?nascimento ?pais ?paisLabel ?fifa WHERE {{
  {{ ?p wdt:P106 wd:{ARBITRO} ; wdt:P27 wd:{BRASIL} . }}
  UNION {{ ?p wdt:P106|wdt:P39 wd:{ARBITRO_FIFA} . }}
  ?p wdt:P31 wd:{HUMANO} .
  OPTIONAL {{ ?p wdt:P569 ?nascimento }}
  OPTIONAL {{ ?p wdt:P27 ?pais }}
  BIND(EXISTS {{ ?p wdt:P106|wdt:P39 wd:{ARBITRO_FIFA} }} AS ?fifa)
  {_ROTULOS.format(linguas=PORTUGUES)}
}}"""


def _valor(linha: dict, nome: str) -> str | None:
    return linha.get(nome, {}).get("value")


def _qid(linha: dict, nome: str) -> str | None:
    """Identificador (Q...) de uma entidade; "valor desconhecido" vira vazio."""
    valor = (_valor(linha, nome) or "").rsplit("/", 1)[-1]
    return valor if valor.startswith("Q") and valor[1:].isdigit() else None


def _dia(linha: dict, nome: str) -> date | None:
    try:
        return date.fromisoformat((_valor(linha, nome) or "")[:10])
    except ValueError:
        return None


def _mesma_passagem(a: date, b: date) -> bool:
    """Inícios a até um mês um do outro, ou um deles só com o ano (vem como 1º de janeiro)."""
    so_o_ano = any(d.month == 1 and d.day == 1 for d in (a, b))
    return abs((a - b).days) <= 31 or (so_o_ano and a.year == b.year)


def _mais_precisa(a: date | None, b: date | None) -> date | None:
    """Entre duas datas do mesmo acontecimento, evita a que só tem o ano."""
    if a and b:
        return b if (a.month, a.day) == (1, 1) else a
    return a or b


def juntar_periodos(linhas: list[dict]) -> list[dict]:
    """Une os registros repetidos de um mesmo mandato.

    Eles aparecem porque lemos as duas direções (equipe→pessoa e pessoa→equipe),
    às vezes com datas de precisão diferente. Fica a data mais precisa. Um
    registro sem data nenhuma é descartado quando o par já tem um mandato datado.
    """
    pares: dict[tuple, list[dict]] = {}
    for linha in linhas:
        pares.setdefault((linha["equipe_id"], linha["pessoa_id"]), []).append(dict(linha))
    saida = []
    for registros in pares.values():
        mandatos: list[dict] = []
        sem_inicio = [r for r in registros if not r["inicio"]]
        for r in sorted((r for r in registros if r["inicio"]), key=lambda r: r["inicio"]):
            anterior = mandatos[-1] if mandatos else None
            if anterior and _mesma_passagem(anterior["inicio"], r["inicio"]):
                anterior["inicio"] = _mais_precisa(anterior["inicio"], r["inicio"])
                anterior["fim"] = _mais_precisa(anterior["fim"], r["fim"])
                anterior["funcao"] = anterior["funcao"] or r["funcao"]
            else:
                mandatos.append(r)
        for r in sem_inicio:
            datado = next((m for m in mandatos if not r["fim"] or m["fim"] in (None, r["fim"])), None)
            if datado:
                datado["fim"] = datado["fim"] or r["fim"]
            else:
                mandatos.append(r)
        saida.extend(mandatos)
    return saida


class WikidataCollector(Collector):
    fonte = "wikidata"
    intervalo_minimo = 2.0

    def consultar(self, nome: str, consulta: str) -> list[dict]:
        marca = hashlib.sha1(consulta.encode()).hexdigest()[:10]
        dados = self.buscar_json(
            URL,
            f"{nome}_{marca}",
            params={"query": consulta, "format": "json"},
            headers={"Accept": "application/sparql-results+json"},
            validade=VALIDADE,
        )
        return dados["results"]["bindings"]

    def _equipes(self, nome: str, consulta: str, tipo: str) -> dict[str, dict]:
        equipes: dict[str, dict] = {}
        for linha in self.consultar(nome, consulta):
            qid = _qid(linha, "c")
            if not qid:
                continue
            equipe = equipes.setdefault(
                qid,
                {
                    "fonte": self.fonte,
                    "clube_id": qid,
                    "nome": _valor(linha, "cLabel") or qid,
                    "tipo": tipo,
                    "clube_id_transfermarkt": None,
                },
            )
            equipe["clube_id_transfermarkt"] = equipe["clube_id_transfermarkt"] or _valor(linha, "tm")
        return equipes

    def _mandatos(self, nome: str, modelo: str, equipes: dict[str, dict]) -> list[dict]:
        ids, linhas = sorted(equipes), []
        for inicio in range(0, len(ids), LOTE):
            consulta = modelo.format(
                equipes=" ".join("wd:" + q for q in ids[inicio : inicio + LOTE]),
                rotulos=_ROTULOS.format(linguas=PORTUGUES).replace("{{", "{").replace("}}", "}"),
            )
            for linha in self.consultar(f"{nome}_{inicio // LOTE:02d}", consulta):
                equipe, pessoa = _qid(linha, "equipe"), _qid(linha, "p")
                if equipe not in equipes or not pessoa:
                    continue
                linhas.append(
                    {
                        "fonte": self.fonte,
                        "equipe_id": equipe,
                        "equipe": equipes[equipe]["nome"],
                        "tipo_equipe": equipes[equipe]["tipo"],
                        "pessoa_id": pessoa,
                        "pessoa": _valor(linha, "pLabel") or pessoa,
                        "funcao": _valor(linha, "papelLabel"),
                        "inicio": _dia(linha, "inicio"),
                        "fim": _dia(linha, "fim"),
                    }
                )
        return juntar_periodos(linhas)

    def _arbitros(self) -> list[dict]:
        arbitros: dict[str, dict] = {}
        for linha in self.consultar("arbitros", ARBITROS):
            qid = _qid(linha, "p")
            if not qid:
                continue
            arbitro = arbitros.setdefault(
                qid,
                {
                    "fonte": self.fonte,
                    "pessoa_id": qid,
                    "nome": _valor(linha, "pLabel") or qid,
                    "nacionalidade": None,
                    "data_nascimento": _dia(linha, "nascimento"),
                    "fifa": _valor(linha, "fifa") == "true",
                    "brasileiro": False,
                },
            )
            pais = _valor(linha, "paisLabel")
            if _qid(linha, "pais") == BRASIL:
                arbitro["brasileiro"] = True
                arbitro["nacionalidade"] = pais
            elif not arbitro["nacionalidade"]:
                arbitro["nacionalidade"] = pais
        return list(arbitros.values())

    def coletar(self) -> dict[str, int]:
        clubes = self._equipes("clubes", CLUBES, "clube")
        selecoes = self._equipes("selecoes", SELECOES, "selecao")
        equipes = clubes | selecoes
        brasileiros = [
            {
                "fonte": self.fonte,
                "clube_id_transfermarkt": _valor(linha, "tm"),
                "wikidata_id": _qid(linha, "c"),
                "nome": _valor(linha, "cLabel"),
            }
            for linha in self.consultar("clubes_brasil_tm", CLUBES_BRASILEIROS_TM)
        ]
        padrao = [
            {
                "fonte": self.fonte,
                "clube_id": e["clube_id"],
                "nome": e["nome"],
                "pais": "Brazil" if e["tipo"] == "clube" else None,
                "tipo": e["tipo"],
            }
            for e in equipes.values()
        ]
        tabelas = {
            "clubes": padrao,
            "clubes_wikidata": list(equipes.values()),
            "clubes_brasil_tm": brasileiros,
            "tecnicos": self._mandatos("tecnicos", TECNICOS, equipes),
            "dirigentes": self._mandatos("dirigentes", DIRIGENTES, clubes),
            "arbitros": self._arbitros(),
        }
        return {
            tabela: self.salvar_bronze(tabela, linhas, "atual") for tabela, linhas in tabelas.items()
        }
