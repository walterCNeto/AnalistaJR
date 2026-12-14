"""Cruzamento de clubes e jogadores entre as fontes (id_analistajr).

Cada entidade canônica junta no máximo um registro de cada fonte. As fontes são
processadas em ordem, e cada registro novo procura um grupo que já existe.

Clubes: correção manual, ID do Transfermarkt informado pelo Wikidata, nome
normalizado igual e, por fim, nome muito parecido (rapidfuzz).

Jogadores: com data de nascimento, mesma data e nome parecido. Sem data de
nascimento, só com nome muito parecido **e** mesmo clube no mesmo ano.
"""

import csv
import hashlib
import re
import unicodedata
from collections import defaultdict
from itertools import combinations

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from rapidfuzz import fuzz

from analistajr import escalacoes, warehouse
from analistajr.config import Caminhos, caminhos_padrao

ORDEM_CLUBES = ("transfermarkt", "wikidata", "football_data", "cartola",
                "statsbomb", "skillcorner", "pff", "metrica")
# Fontes em que o ID é o próprio nome: o mesmo clube aparece com várias grafias
# (uma por temporada), então entram por último e sem o limite de um registro por grupo
FONTES_COM_APELIDOS = ("openfootball", "footballcsv")
_UFS = {"al", "ba", "ce", "df", "go", "mg", "pa", "pb", "pe", "pr", "rj", "rn", "rs", "sc", "se", "sp"}
ORDEM_JOGADORES = ("transfermarkt", "football_data", "statsbomb", "cartola",
                   "skillcorner", "pff", "metrica")
# De onde vem o nome mostrado, em ordem de preferência
NOME_PREFERIDO = ("cartola", "football_data", "transfermarkt", "openfootball", "wikidata",
                  "statsbomb", "footballcsv", "skillcorner", "pff", "metrica")
ANONIMAS = {"metrica"}  # jogos de amostra sem nomes reais: nunca cruzam

LIMIAR_CLUBE = 90
LIMIAR_COM_NASCIMENTO = 88
LIMIAR_NACIONALIDADE_DIFERENTE = 95
LIMIAR_SEM_NASCIMENTO = 92

_LETRAS = str.maketrans({"ø": "o", "ł": "l", "đ": "d", "ß": "ss", "æ": "ae", "œ": "oe", "ı": "i"})
_SIGLAS_DE_CLUBE = {
    "fc", "ec", "sc", "se", "cr", "ca", "ac", "afc", "cf", "cd", "saf", "fbpa", "fbc", "fr", "af",
    "clube", "club", "futebol", "football", "foot", "ball", "futbol", "esporte", "esportivo", "esportiva", "atletica",
    "sport", "sociedade", "associacao", "regatas", "de", "do", "da", "dos", "das", "e", "the",
    "rb", "red", "bull",
}
_ESTADOS = {"mg": "mineiro", "pr": "paranaense", "go": "goianiense"}
_PALAVRAS_DE_SELECAO = {"national", "football", "soccer", "association", "men", "mens", "s", "team"}
# Grafias diferentes do mesmo país (já sem acento e em minúsculas)
_PAISES = {
    "brasil": "brazil",
    "usa": "united states",
    "united states of america": "united states",
    "korea republic": "south korea",
    "korea south": "south korea",
    "czechia": "czech republic",
    "congo dr": "dr congo",
    "democratic republic of the congo": "dr congo",
    "cape verde islands": "cape verde",
    "cabo verde": "cape verde",
    "bosnia h": "bosnia and herzegovina",
    "bosnia herzegovina": "bosnia and herzegovina",
    "turkiye": "turkey",
    "iran islamic republic of": "iran",
    "cote d ivoire": "ivory coast",
    "canadian": "canada",
    "venezuela bolivarian republic": "venezuela",
}


def normalizar(texto: str | None) -> str:
    """Minúsculas, sem acentos nem pontuação."""
    decomposto = unicodedata.normalize("NFKD", (texto or "").lower().translate(_LETRAS))
    sem_acentos = "".join(c for c in decomposto if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", sem_acentos).split())


def normalizar_pais(texto: str | None) -> str | None:
    nome = normalizar(texto)
    return _PAISES.get(nome, nome) or None


def normalizar_clube(nome: str | None, tipo: str = "clube") -> str:
    """"Clube Atlético Mineiro", "CA Mineiro" e "Atlético-MG" viram "atletico mineiro"."""
    original = normalizar(nome)
    if tipo == "selecao":
        sobra = " ".join(p for p in original.split() if p not in _PALAVRAS_DE_SELECAO)
        return _PAISES.get(sobra, sobra) or original
    palavras = original.replace("s a f", "saf").split()
    palavras = ["atletico" if p == "athletico" else p for p in palavras]
    for i, palavra in enumerate(palavras[:-1]):
        if palavra == "ca" and palavras[i + 1] in _ESTADOS.values():
            palavras[i] = "atletico"
    if len(palavras) > 1 and palavras[-1] in _ESTADOS and {"atletico", "america"} & set(palavras):
        palavras[-1] = _ESTADOS[palavras[-1]]
    return " ".join(p for p in palavras if p not in _SIGLAS_DE_CLUBE) or original


def sem_uf(nome: str | None) -> str:
    """"Flamengo RJ" -> "flamengo"; "América MG" -> "america mineiro"."""
    palavras = normalizar(nome).split()
    if len(palavras) > 1 and palavras[-1] in _UFS:
        ambiguo = {"atletico", "athletico", "america"} & set(palavras)
        if ambiguo and palavras[-1] in _ESTADOS:
            palavras[-1] = _ESTADOS[palavras[-1]]
        elif not ambiguo:
            palavras.pop()
    return normalizar_clube(" ".join(palavras))


def novo_id(prefixo: str, fonte: str, id_na_fonte: str) -> str:
    """Estável entre execuções enquanto o primeiro registro do grupo for o mesmo."""
    return f"{prefixo}_{hashlib.sha1(f'{fonte}|{id_na_fonte}'.encode()).hexdigest()[:12]}"


class Grupo:
    def __init__(self):
        self.membros: dict[str, dict] = {}
        self.apelidos: list[dict] = []  # outras grafias de uma fonte que já está em membros

    def entrar(self, registro: dict, metodo: str, score: float) -> None:
        registro["metodo"], registro["score"] = metodo, score
        if registro["fonte"] in self.membros:
            self.apelidos.append(registro)
        else:
            self.membros[registro["fonte"]] = registro

    def todos(self) -> list[dict]:
        return [*self.membros.values(), *self.apelidos]

    def primeiro(self, campo: str):
        for fonte in NOME_PREFERIDO:
            if self.membros.get(fonte, {}).get(campo):
                return self.membros[fonte][campo]
        return next((m[campo] for m in self.membros.values() if m.get(campo)), None)


def _atribuir(propostas: list[tuple], desempate) -> list[tuple]:
    """De várias propostas (score, registro, grupo), cada grupo aceita só uma por fonte."""
    por_grupo = defaultdict(list)
    for score, registro, grupo in propostas:
        por_grupo[id(grupo)].append((score, desempate(registro, grupo), registro, grupo))
    aceitas = []
    for candidatas in por_grupo.values():
        candidatas.sort(key=lambda c: (c[0], c[1]), reverse=True)
        if len(candidatas) > 1 and candidatas[0][:2] == candidatas[1][:2]:
            continue  # empate: ninguém leva, fica para o arquivo manual
        aceitas.append((candidatas[0][0], candidatas[0][2], candidatas[0][3]))
    return aceitas


# ---------------------------------------------------------------- clubes


def ler_manual(caminhos: Caminhos) -> list[dict]:
    arquivo = caminhos.mapeamentos / "clubes_manual.csv"
    if not arquivo.exists():
        return []
    with arquivo.open(encoding="utf-8-sig", newline="") as origem:
        return [linha for linha in csv.DictReader(origem) if linha.get("nome_canonico")]


def _aplicar_manual(registros: list[dict], manual: list[dict]) -> list[Grupo]:
    por_id = {(r["fonte"], r["id"]): r for r in registros}
    por_nome = {(r["fonte"], r["nome"]): r for r in registros}
    grupos: dict[str, Grupo] = {}
    for linha in manual:
        registro = por_id.get((linha["fonte"], linha.get("clube_id")))
        registro = registro or por_nome.get((linha["fonte"], linha.get("nome")))
        if registro is None or "metodo" in registro:
            continue
        grupo = grupos.setdefault(linha["nome_canonico"], Grupo())
        if registro["fonte"] in grupo.membros and registro["fonte"] not in FONTES_COM_APELIDOS:
            continue
        grupo.entrar(registro, "manual", 100.0)
    return list(grupos.values())


def _compativel_clube(registro: dict, grupo: Grupo) -> bool:
    for membro in grupo.todos():
        if membro["tipo"] != registro["tipo"]:
            return False
        if registro["pais"] and membro["pais"] and registro["pais"] != membro["pais"]:
            return False
        if registro["tm_id"] and membro["tm_id"] and registro["tm_id"] != membro["tm_id"]:
            return False
    return True


def _score_clube(registro: dict, grupo: Grupo) -> float:
    melhor = 0.0
    for membro in grupo.membros.values():
        if membro["norma"] == registro["norma"]:
            return 100.0
        if registro["tipo"] == "clube":  # seleções só com nome igual (Niger x Nigeria)
            score = fuzz.token_sort_ratio(registro["norma"], membro["norma"])
            melhor = max(melhor, score if score >= LIMIAR_CLUBE else 0.0)
    return melhor


def cruzar_clubes(registros: list[dict], manual: list[dict] = ()) -> list[Grupo]:
    """`registros`: fonte, id, nome, pais, tipo e tm_id (ID do Transfermarkt, se houver)."""
    for r in registros:
        r.pop("metodo", None)
        r["pais"] = normalizar_pais(r.get("pais"))
        r["tipo"] = r.get("tipo") or "clube"
        r["tm_id"] = r["id"] if r["fonte"] == "transfermarkt" else r.get("tm_id")
        apelido = r["fonte"] in FONTES_COM_APELIDOS and r["tipo"] == "clube"
        r["norma"] = sem_uf(r["nome"]) if apelido else normalizar_clube(r["nome"], r["tipo"])
    grupos = _aplicar_manual(registros, list(manual))

    ordem = {fonte: i for i, fonte in enumerate(ORDEM_CLUBES)}
    fontes = {r["fonte"] for r in registros} - set(FONTES_COM_APELIDOS)
    for fonte in sorted(fontes, key=lambda f: ordem.get(f, 99)):
        pendentes = [r for r in registros if r["fonte"] == fonte and "metodo" not in r]
        pendentes.sort(key=lambda r: r["id"])
        livres = [g for g in grupos if fonte not in g.membros]

        # 1) ID do Transfermarkt informado pela própria fonte
        por_tm = {g.membros["transfermarkt"]["id"]: g for g in livres if "transfermarkt" in g.membros}
        for r in pendentes:
            grupo = por_tm.get(r["tm_id"])
            if grupo and fonte not in grupo.membros:
                grupo.entrar(r, "id_transfermarkt", 100.0)
        pendentes = [r for r in pendentes if "metodo" not in r]

        # 2) nome
        if fonte not in ANONIMAS:
            por_norma, lista = defaultdict(list), []
            for g in livres:
                if fonte in g.membros:
                    continue
                lista.append(g)
                for membro in g.membros.values():
                    por_norma[membro["norma"]].append(g)
            propostas = []
            for r in pendentes:
                candidatos = por_norma.get(r["norma"]) or lista
                notas = [(_score_clube(r, g), g) for g in candidatos if _compativel_clube(r, g)]
                notas = sorted(((s, g) for s, g in notas if s), key=lambda n: -n[0])
                if not notas:
                    continue
                empatados = {id(g): g for s, g in notas if s >= notas[0][0] - 1}
                if len(empatados) > 1:  # vale o grupo presente em mais fontes
                    maior = max(len(g.membros) for g in empatados.values())
                    empatados = {k: g for k, g in empatados.items() if len(g.membros) == maior}
                if len(empatados) == 1:
                    propostas.append((notas[0][0], r, next(iter(empatados.values()))))

            def parecido(registro, grupo):
                return max(
                    fuzz.ratio(normalizar(registro["nome"]), normalizar(m["nome"]))
                    for m in grupo.membros.values()
                )

            for score, r, grupo in _atribuir(propostas, parecido):
                grupo.entrar(r, "nome_igual" if score == 100 else "nome_parecido", score)

        for r in pendentes:
            if "metodo" not in r:
                grupo = Grupo()
                grupo.entrar(r, "ancora", 100.0)
                grupos.append(grupo)
    _juntar_apelidos(registros, grupos)
    return grupos


def _juntar_apelidos(registros: list[dict], grupos: list[Grupo]) -> None:
    """Cada grafia entra no grupo de mesmo nome normalizado (o presente em mais
    fontes, se houver mais de um) ou cria um grupo que as próximas podem usar."""
    por_norma = defaultdict(list)
    for grupo in grupos:
        for membro in grupo.todos():
            por_norma[membro["norma"]].append(grupo)
    pendentes = [r for r in registros if r["fonte"] in FONTES_COM_APELIDOS and "metodo" not in r]
    for r in sorted(pendentes, key=lambda r: (FONTES_COM_APELIDOS.index(r["fonte"]), r["id"])):
        candidatos = {id(g): g for g in por_norma[r["norma"]] if _compativel_clube(r, g)}
        if len(candidatos) > 1:
            maior = max(len(g.membros) for g in candidatos.values())
            candidatos = {k: g for k, g in candidatos.items() if len(g.membros) == maior}
        if len(candidatos) == 1:
            grupo = next(iter(candidatos.values()))
            grupo.entrar(r, "nome_igual", 100.0)
        else:
            grupo = Grupo()
            grupo.entrar(r, "ancora", 100.0)
            grupos.append(grupo)
        por_norma[r["norma"]].append(grupo)


# ---------------------------------------------------------------- jogadores


def _variantes(registro: dict) -> list[str]:
    return [v for v in dict.fromkeys(registro["nomes"]) if v]


def _score_com_nascimento(a: dict, b: dict) -> float:
    """A data já é uma evidência forte: basta um nome conter o outro."""
    return max((fuzz.token_set_ratio(x, y) for x in a["variantes"] for y in b["variantes"]), default=0)


def _score_sem_nascimento(a: dict, b: dict) -> float:
    melhor = 0.0
    for i, x in enumerate(a["variantes"]):
        for j, y in enumerate(b["variantes"]):
            if x == y:
                nota = 100.0 if i == 0 and j == 0 else 98.0
            else:
                nota = fuzz.token_sort_ratio(x, y)
                curto, longo = sorted((set(x.split()), set(y.split())), key=len)
                if len(curto) >= 2 and curto <= longo:  # "Yuri Alberto" x nome completo
                    nota = max(nota, 95.0)
            melhor = max(melhor, nota)
    return melhor


def cruzar_jogadores(registros: list[dict]) -> list[Grupo]:
    """`registros`: fonte, id, nomes (principal primeiro), nascimento, nacionalidade,
    clubes (conjunto de (id_analistajr do clube, ano)) e, se a súmula do mesmo jogo já
    indicou, tm_id (jogador do transfermarkt)."""
    for r in registros:
        r.pop("metodo", None)
        r["variantes"] = _variantes({"nomes": [normalizar(n) for n in r["nomes"] if n]})
        r["pais"] = normalizar_pais(r.get("nacionalidade"))
        r.setdefault("clubes", set())

    grupos: list[Grupo] = []
    por_data, por_clube = defaultdict(list), defaultdict(list)

    def indexar(grupo: Grupo, registro: dict) -> None:
        if registro.get("nascimento"):
            por_data[registro["nascimento"]].append(grupo)
        for chave in registro["clubes"]:
            por_clube[chave].append(grupo)

    def nascimento_de(grupo: Grupo):
        return next((m["nascimento"] for m in grupo.membros.values() if m.get("nascimento")), None)

    ordem = {fonte: i for i, fonte in enumerate(ORDEM_JOGADORES)}
    for fonte in sorted({r["fonte"] for r in registros}, key=lambda f: ordem.get(f, 99)):
        da_fonte = sorted((r for r in registros if r["fonte"] == fonte), key=lambda r: r["id"])
        metodos = {}
        propostas = []
        # Primeiro, quem a súmula do mesmo jogo já identificou no transfermarkt
        por_tm = {g.membros["transfermarkt"]["id"]: g for g in grupos if "transfermarkt" in g.membros}
        for r in da_fonte:
            grupo = por_tm.get(r.get("tm_id")) if fonte != "transfermarkt" else None
            if grupo and fonte not in grupo.membros:
                grupo.entrar(r, "escalacao", 100.0)
                indexar(grupo, r)
        for r in da_fonte if fonte not in ANONIMAS else []:
            if "metodo" in r:
                continue
            notas = {}
            nascimento = r.get("nascimento")
            if nascimento:
                for g in por_data.get(nascimento, []):
                    if fonte in g.membros:
                        continue
                    for membro in g.membros.values():
                        score = _score_com_nascimento(r, membro)
                        outra = r["pais"] and membro["pais"] and r["pais"] != membro["pais"]
                        limiar = LIMIAR_NACIONALIDADE_DIFERENTE if outra else LIMIAR_COM_NASCIMENTO
                        if score >= limiar:
                            # nome idêntico vence nome apenas contido
                            igual = r["variantes"][0] == membro["variantes"][0]
                            nota = (score + igual, "nascimento", g)
                            notas[id(g)] = max(notas.get(id(g), nota), nota, key=lambda n: n[0])
            if not notas:
                for chave in r["clubes"]:
                    for g in por_clube.get(chave, []):
                        if fonte in g.membros:
                            continue
                        data_do_grupo = nascimento_de(g)
                        if nascimento and data_do_grupo and nascimento != data_do_grupo:
                            continue  # homônimos: datas diferentes nunca se juntam
                        score = max(_score_sem_nascimento(r, m) for m in g.membros.values())
                        if score >= LIMIAR_SEM_NASCIMENTO:
                            notas[id(g)] = (score, "clube_temporada", g)
            if not notas:
                continue
            ordenadas = sorted(notas.values(), key=lambda n: -n[0])
            if len(ordenadas) > 1 and ordenadas[0][0] == ordenadas[1][0]:
                continue  # dois candidatos iguais: não arrisca
            score, metodo, grupo = ordenadas[0]
            metodos[r["id"]] = metodo
            propostas.append((score, r, grupo))

        for score, r, grupo in _atribuir(propostas, lambda registro, grupo: 0):
            grupo.entrar(r, metodos[r["id"]], min(float(score), 100.0))
            indexar(grupo, r)
        for r in da_fonte:
            if "metodo" not in r:
                grupo = Grupo()
                grupo.entrar(r, "ancora", 100.0)
                grupos.append(grupo)
                indexar(grupo, r)
    return grupos


# ---------------------------------------------------------------- leitura do warehouse

_SELECOES = r"(?i)world cup|\beuro\b|copa am[eé]rica|africa cup|nations league"


def _linhas(conexao, sql: str) -> list[dict]:
    cursor = conexao.execute(sql)
    nomes = [c[0] for c in cursor.description]
    return [dict(zip(nomes, linha)) for linha in cursor.fetchall()]


def registros_de_clubes(conexao) -> list[dict]:
    # Fontes que não dizem o tipo: quem joga torneio de seleções é seleção
    selecoes = {
        (f, i)
        for f, i in conexao.execute(
            """
            SELECT fonte, unnest([clube_casa_id, clube_fora_id]) FROM fato_partida
            WHERE fonte <> 'transfermarkt'
              AND (competicao_id IN ('WC', 'copa') OR regexp_matches(competicao, ?))
            """,
            [_SELECOES],
        ).fetchall()
    }
    brasileiros = set(
        conexao.execute(
            "SELECT fonte, unnest([clube_casa_id, clube_fora_id]) FROM fato_partida "
            "WHERE competicao_id = 'br.1'"
        ).fetchall()
    )
    tm = dict(
        conexao.execute(
            "SELECT clube_id, clube_id_transfermarkt FROM dim_clube_wikidata"
        ).fetchall()
    )
    return [
        {
            "fonte": c["fonte"],
            "id": c["clube_id"],
            "nome": c["nome"] or c["clube_id"],
            "pais": c["pais"] or ("Brazil" if (c["fonte"], c["clube_id"]) in brasileiros else None),
            "tipo": c["tipo"] or ("selecao" if (c["fonte"], c["clube_id"]) in selecoes else "clube"),
            "tm_id": tm.get(c["clube_id"]) if c["fonte"] == "wikidata" else None,
        }
        for c in _linhas(conexao, "SELECT fonte, clube_id, nome, pais, tipo FROM dim_clube")
    ]


def _participacoes(conexao, caminhos: Caminhos) -> list[tuple]:
    """(fonte, jogador_id, clube_id, ano) de quem defendeu um clube em um ano."""
    partes = [
        # Elencos: o ano vem do nome do arquivo (BSA_2026, 2026)
        """SELECT fonte, jogador_id, clube_id,
                  TRY_CAST(regexp_extract(parse_filename(filename, true), '(20\\d\\d)$', 1) AS BIGINT) AS ano
           FROM read_parquet({jogadores}, union_by_name=true, filename=true)
           WHERE fonte IN ('football_data', 'cartola')""",
        "SELECT fonte, jogador_id, clube_id, temporada AS ano FROM fato_scout_cartola",
        # StatsBomb e rastreamento: o ano é o das partidas
        """SELECT DISTINCT e.fonte, e.jogador_id, e.clube_id, year(p.data) AS ano
           FROM fato_evento e JOIN fato_partida p USING (fonte, partida_id)""",
        """SELECT DISTINCT t.fonte, t.jogador_id, t.clube_id, year(p.data) AS ano
           FROM fato_tracking_resumo t JOIN fato_partida p USING (fonte, partida_id)""",
        "SELECT DISTINCT fonte, jogador_id, clube_id, year(data) AS ano FROM fato_aparicao",
        # Clube atual do transfermarkt, no ano do retrato
        """SELECT j.fonte, j.jogador_id, j.clube_id, year(c.referencia) AS ano
           FROM dim_jogador_mercado j
           JOIN (SELECT max(referencia) AS referencia FROM coleta WHERE fonte = 'transfermarkt') c ON true
           WHERE j.ultima_temporada >= (SELECT max(ultima_temporada) FROM dim_jogador_mercado)""",
    ]
    escalacoes = caminhos.bronze / "transfermarkt" / "game_lineups"
    if any(escalacoes.glob("*.parquet")):
        partes.append(
            "SELECT DISTINCT 'transfermarkt', player_id, club_id, "
            "TRY_CAST(substr(date, 1, 4) AS BIGINT) "
            f"FROM read_parquet('{(escalacoes.resolve() / '*.parquet').as_posix()}')"
        )
    tem_jogadores = any(caminhos.bronze.glob("*/jogadores/*.parquet"))
    padrao = "'" + (caminhos.bronze.resolve() / "*" / "jogadores" / "*.parquet").as_posix().replace("'", "''") + "'"
    if tem_jogadores:
        partes[0] = partes[0].format(jogadores=padrao)
    else:
        partes.pop(0)
    # Só interessa o período que as outras fontes cobrem
    return conexao.execute(
        f"""
        WITH todas AS ({' UNION ALL '.join(partes)}),
        anos AS (SELECT DISTINCT ano FROM todas WHERE fonte <> 'transfermarkt')
        SELECT DISTINCT fonte, jogador_id, clube_id, ano FROM todas
        WHERE ano IN (SELECT ano FROM anos) AND clube_id IS NOT NULL
        """
    ).fetchall()


def registros_de_jogadores(conexao, caminhos: Caminhos, ids_de_clube: dict) -> list[dict]:
    clubes = defaultdict(set)
    for fonte, jogador, clube, ano in _participacoes(conexao, caminhos):
        canonico = ids_de_clube.get((fonte, clube))
        if canonico:
            clubes[(fonte, jogador)].add((canonico, ano))
    completos = dict(
        conexao.execute("SELECT jogador_id, nome_completo FROM dim_jogador_mercado").fetchall()
    )
    registros = []
    for j in _linhas(
        conexao,
        "SELECT fonte, jogador_id, nome, apelido, nacionalidade, data_nascimento FROM dim_jogador "
        # O Cartola lista os técnicos junto dos atletas
        "WHERE posicao IS DISTINCT FROM 'Técnico'",
    ):
        nomes = [j["nome"], j["apelido"]]
        if j["fonte"] == "transfermarkt":
            nomes = [j["nome"], completos.get(j["jogador_id"])]
        registros.append(
            {
                "fonte": j["fonte"],
                "id": j["jogador_id"],
                "nomes": nomes,
                "nascimento": (j["data_nascimento"] or "")[:10] or None,
                "nacionalidade": j["nacionalidade"],
                "clubes": clubes.get((j["fonte"], j["jogador_id"]), set()),
            }
        )
    return registros


# ---------------------------------------------------------------- gravação e relatório


def _gravar(caminhos: Caminhos, nome: str, linhas: list[dict]) -> None:
    caminhos.entidades.mkdir(parents=True, exist_ok=True)
    destino = caminhos.entidades / f"{nome}.parquet"
    temporario = destino.with_name(destino.name + ".tmp")
    pq.write_table(pa.Table.from_pylist(linhas, schema=warehouse.ENTIDADES[nome]), temporario)
    temporario.replace(destino)


def _tabelas(grupos: list[Grupo], entidade: str) -> tuple[list[dict], list[dict]]:
    prefixo = "C" if entidade == "clube" else "J"
    canonicos, mapa = [], []
    for grupo in grupos:
        ancora = next(m for m in grupo.todos() if m["metodo"] in ("ancora", "manual"))
        identificador = novo_id(prefixo, ancora["fonte"], ancora["id"])
        fontes = sorted(grupo.membros)
        comum = {
            "id_analistajr": identificador,
            "fontes": ",".join(fontes),
            "n_fontes": len(fontes),
        }
        if entidade == "clube":
            canonicos.append(
                comum
                | {"tipo": ancora["tipo"], "nome": grupo.primeiro("nome"), "pais": grupo.primeiro("pais")}
            )
        else:
            canonicos.append(
                comum
                | {
                    "nome": next(n for n in grupo.primeiro("nomes") if n),
                    "data_nascimento": grupo.primeiro("nascimento"),
                    "nacionalidade": grupo.primeiro("nacionalidade"),
                }
            )
        for m in grupo.todos():
            m["id_analistajr"] = identificador
            mapa.append(
                {
                    "fonte": m["fonte"],
                    f"{entidade}_id": m["id"],
                    "nome": m["nome"] if entidade == "clube" else next((n for n in m["nomes"] if n), None),
                    "id_analistajr": identificador,
                    "metodo": m["metodo"],
                    "score": float(m["score"]),
                }
            )
    return canonicos, mapa


def taxas(grupos: list[Grupo], filtro=lambda membro: True) -> list[dict]:
    """Por par de fontes: entidades em comum / tamanho da menor das duas."""
    por_fonte = defaultdict(set)
    for numero, grupo in enumerate(grupos):
        for membro in grupo.todos():
            fonte = membro["fonte"]
            if fonte not in ANONIMAS and filtro(membro):
                por_fonte[fonte].add(numero)
    linhas = []
    for a, b in combinations(sorted(por_fonte), 2):
        comum, menor = len(por_fonte[a] & por_fonte[b]), min(len(por_fonte[a]), len(por_fonte[b]))
        linhas.append(
            {
                "fonte_a": a,
                "fonte_b": b,
                "n_a": len(por_fonte[a]),
                "n_b": len(por_fonte[b]),
                "cruzados": comum,
                "taxa": comum / menor,
            }
        )
    return linhas


def _clubes_do_brasileirao(conexao) -> dict[str, set]:
    """IDs dos clubes do Brasileirão 2026 em cada fonte."""
    consultas = {
        "football_data": "SELECT unnest([clube_casa_id, clube_fora_id]) FROM fato_partida "
        "WHERE fonte = 'football_data' AND competicao_id = 'BSA' AND temporada = '2026'",
        "openfootball": "SELECT unnest([clube_casa_id, clube_fora_id]) FROM fato_partida "
        "WHERE fonte = 'openfootball' AND competicao_id = 'br.1' AND temporada = '2026'",
        "cartola": "SELECT DISTINCT clube_id FROM dim_jogador WHERE fonte = 'cartola' "
        "AND clube_id IN (SELECT clube_id FROM dim_clube WHERE fonte = 'cartola')",
        # A temporada 2025 do transfermarkt é o Brasileirão disputado em 2026
        "transfermarkt": "SELECT unnest([clube_casa_id, clube_fora_id]) FROM fato_partida "
        "WHERE fonte = 'transfermarkt' AND competicao_id = 'BRA1' AND year(data) = 2026",
    }
    clubes = {f: {l[0] for l in conexao.execute(s).fetchall() if l[0]} for f, s in consultas.items()}
    return {fonte: ids for fonte, ids in clubes.items() if ids}


def _pendentes(caminhos: Caminhos, nome: str, linhas: list[dict], colunas: list[str]) -> None:
    caminhos.mapeamentos.mkdir(parents=True, exist_ok=True)
    with (caminhos.mapeamentos / f"pendentes_{nome}.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as destino:
        escritor = csv.DictWriter(destino, fieldnames=colunas, extrasaction="ignore")
        escritor.writeheader()
        escritor.writerows(linhas)


def executar(caminhos: Caminhos | None = None) -> dict:
    """Roda o cruzamento, grava as tabelas e devolve os números do relatório."""
    caminhos = caminhos or caminhos_padrao()
    warehouse.construir(caminhos)
    with duckdb.connect(str(caminhos.banco), read_only=True) as conexao:
        clubes = cruzar_clubes(registros_de_clubes(conexao), ler_manual(caminhos))
        canonicos, mapa = _tabelas(clubes, "clube")
        ids = {(m["fonte"], m["clube_id"]): m["id_analistajr"] for m in mapa}
        registros = registros_de_jogadores(conexao, caminhos, ids)
        brasileirao = _clubes_do_brasileirao(conexao)

    # As súmulas precisam dos times já cruzados nas views
    _gravar(caminhos, "dim_clube_canonico", canonicos)
    _gravar(caminhos, "mapa_clube", mapa)
    warehouse.construir(caminhos)
    with duckdb.connect(str(caminhos.banco), read_only=True) as conexao:
        ligacoes = escalacoes.ligacoes(conexao, caminhos, normalizar)
    for registro in registros:
        registro["tm_id"] = ligacoes.get((registro["fonte"], registro["id"]))
    jogadores = cruzar_jogadores(registros)
    canonicos_j, mapa_j = _tabelas(jogadores, "jogador")
    _gravar(caminhos, "dim_jogador_canonico", canonicos_j)
    _gravar(caminhos, "mapa_jogador", mapa_j)

    sozinhos = [
        next(iter(g.membros.values()))
        for g in clubes
        if len(g.membros) == 1 and next(iter(g.membros)) not in ANONIMAS
    ]
    agrupados = [(g, m) for g in clubes for m in g.todos()]
    for registro in sozinhos:
        parecidos = (
            (fuzz.token_sort_ratio(registro["norma"], m["norma"]), m["nome"])
            for _, m in agrupados
            if m["fonte"] != registro["fonte"] and m["tipo"] == registro["tipo"]
        )
        score, nome = max(parecidos, default=(0, ""))
        registro["candidato_mais_parecido"], registro["score_candidato"] = nome, f"{score:.3f}"
    _pendentes(
        caminhos,
        "clubes",
        sorted(sozinhos, key=lambda r: (r["fonte"], r["nome"])),
        ["fonte", "id", "nome", "tipo", "pais", "candidato_mais_parecido", "score_candidato"],
    )
    # O transfermarkt é a base (dezenas de milhares de nomes): não entra na lista
    pendentes_j = [
        {**m, "nome": next((n for n in m["nomes"] if n), "")}
        for g in jogadores
        if len(g.membros) == 1
        for f, m in g.membros.items()
        if f not in ANONIMAS | {"transfermarkt"}
    ]
    _pendentes(
        caminhos,
        "jogadores",
        sorted(pendentes_j, key=lambda r: (r["fonte"], r["nome"])),
        ["fonte", "id", "nome", "nascimento", "nacionalidade"],
    )
    warehouse.construir(caminhos)

    br = {(fonte, i) for fonte, ids_ in brasileirao.items() for i in ids_}
    return {
        "clubes": taxas(clubes, lambda m: m["tipo"] == "clube"),
        "selecoes": taxas(clubes, lambda m: m["tipo"] == "selecao"),
        "brasileirao_2026": taxas(clubes, lambda m: (m["fonte"], m["id"]) in br),
        "jogadores": taxas(jogadores),
        "pendentes_clubes": len(sozinhos),
        "pendentes_jogadores": len(pendentes_j),
    }
