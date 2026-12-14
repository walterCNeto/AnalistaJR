"""Base de partidas do Brasileirão Série A para os modelos.

Junta as fontes e deixa uma linha por jogo. Cada par mandante x visitante
acontece uma única vez por temporada, então a chave é (temporada, id do
mandante, id do visitante): mais firme do que a data, que muda de fonte para
fonte em jogos adiados. Os placares são de tempo normal (liga não tem pênaltis).
"""

import duckdb
import pandas as pd

from analistajr.collectors.base import ErroColeta
from analistajr.config import Caminhos, caminhos_padrao

# Quando duas fontes têm o mesmo jogo, vale a primeira desta lista
PRIORIDADE = ("football_data", "transfermarkt", "openfootball", "footballcsv")
# Jogos a até tantos dias da mediana da rodada são o "bloco principal" dela
JANELA_RODADA_DIAS = 4
FORA_DE_CAMPO = "decidida fora de campo"

_SQL = """
    SELECT fonte,
           -- o transfermarkt chama de 2025 o campeonato disputado em 2026
           TRY_CAST(temporada AS INTEGER) + CASE WHEN fonte = 'transfermarkt' THEN 1 ELSE 0 END
               AS temporada,
           data,
           TRY_CAST(regexp_extract(rodada, '(\\d+)', 1) AS INTEGER) AS rodada,
           id_analistajr_casa AS casa, id_analistajr_fora AS fora,
           gols_casa, gols_fora, situacao
    FROM fato_partida
    WHERE (fonte = 'football_data' AND competicao_id = 'BSA')
       OR (fonte = 'transfermarkt' AND competicao_id = 'BRA1')
       OR (fonte IN ('openfootball', 'footballcsv') AND competicao_id = 'br.1')
"""


def juntar(linhas: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por jogo, com o primeiro valor preenchido na ordem das fontes."""
    linhas = linhas.dropna(subset=["temporada", "casa", "fora", "data"]).copy()
    linhas["ordem"] = linhas["fonte"].map({f: i for i, f in enumerate(PRIORIDADE)})
    chave = ["temporada", "casa", "fora"]
    linhas = linhas.sort_values(chave + ["ordem"])
    grupos = linhas.groupby(chave, sort=False)
    jogos = grupos[["data", "rodada"]].first()
    jogos["fonte"] = grupos["fonte"].first()
    jogos["situacao"] = grupos["situacao"].first()
    # Placar e data vêm da mesma fonte: a primeira que tiver o resultado
    com_placar = linhas.dropna(subset=["gols_casa", "gols_fora"]).groupby(chave, sort=False)
    placar = com_placar[["gols_casa", "gols_fora", "data", "fonte", "situacao"]].first()
    jogos = jogos.join(placar.add_suffix("_placar").rename(columns=lambda c: c.replace("gols_casa_placar", "gols_casa").replace("gols_fora_placar", "gols_fora")))
    for coluna in ("data", "fonte", "situacao"):
        jogos[coluna] = jogos[f"{coluna}_placar"].fillna(jogos[coluna])
    jogos = jogos.drop(columns=[c for c in jogos.columns if c.endswith("_placar")]).reset_index()
    jogos["data"] = pd.to_datetime(jogos["data"])
    jogos["temporada"] = jogos["temporada"].astype(int)
    for coluna in ("gols_casa", "gols_fora"):
        jogos[coluna] = jogos[coluna].astype(float)
    return jogos.sort_values(["data", "casa"]).reset_index(drop=True)


def cortes(jogos: pd.DataFrame) -> pd.Series:
    """Até quando se pode olhar para prever cada jogo (datas anteriores ao corte).

    É o primeiro dia da rodada; jogo adiado ou antecipado usa a própria data.
    """
    mediana = jogos.groupby(["temporada", "rodada"], dropna=False)["data"].transform("median")
    no_bloco = (jogos["data"] - mediana).abs() <= pd.Timedelta(days=JANELA_RODADA_DIAS)
    inicio = (
        jogos["data"].where(no_bloco).groupby([jogos["temporada"], jogos["rodada"]]).transform("min")
    )
    return inicio.where(no_bloco, jogos["data"]).fillna(jogos["data"])


def fim_da_rodada(jogos: pd.DataFrame, temporada: int, rodada: int) -> pd.Timestamp:
    """Último dia do bloco principal da rodada (rodada 0 = antes do campeonato)."""
    da_temporada = jogos[jogos["temporada"] == temporada]
    if rodada <= 0:
        return da_temporada["data"].min() - pd.Timedelta(days=1)
    datas = da_temporada.loc[da_temporada["rodada"] == rodada, "data"]
    if datas.empty:
        raise ErroColeta(f"A temporada {temporada} não tem a rodada {rodada}.")
    janela = pd.Timedelta(days=JANELA_RODADA_DIAS)
    bloco = datas[(datas - datas.median()).abs() <= janela]
    if bloco.empty:
        # Rodada partida em dois blocos: a mediana cai no vão. Vale o bloco da
        # data central que existe de fato (a primeira das duas)
        central = datas.sort_values().iloc[(len(datas) - 1) // 2]
        bloco = datas[(datas - central).abs() <= janela]
    return bloco.max()


def temporadas_completas(jogos: pd.DataFrame) -> list[int]:
    """Temporadas com (quase) todos os jogos disputados."""
    disputados = jogos["gols_casa"].notna().groupby(jogos["temporada"]).mean()
    return [int(t) for t in disputados.index[disputados >= 0.99]]


def carregar(caminhos: Caminhos | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(jogos sem repetição, linhas originais por fonte) a partir do warehouse."""
    caminhos = caminhos or caminhos_padrao()
    if not caminhos.banco.exists():
        raise ErroColeta("Não há banco de dados. Colete os dados antes (veja o README).")
    with duckdb.connect(str(caminhos.banco), read_only=True) as conexao:
        linhas = conexao.execute(_SQL).df()
        nomes = dict(conexao.execute("SELECT id_analistajr, nome FROM dim_clube_canonico").fetchall())
    jogos = juntar(linhas)
    if jogos.empty:
        raise ErroColeta(
            "Não há jogos do Brasileirão cruzados. Rode: python -m analistajr coletar historico "
            "e depois python -m analistajr entidades"
        )
    jogos["casa_nome"], jogos["fora_nome"] = jogos["casa"].map(nomes), jogos["fora"].map(nomes)
    return jogos, linhas


def resumo_por_fonte(jogos: pd.DataFrame, linhas: pd.DataFrame) -> pd.DataFrame:
    """Por temporada: jogos, quantos cada fonte trouxe e quantos foram usados dela."""
    traz = linhas.dropna(subset=["gols_casa"]).groupby(["temporada", "fonte"]).size().unstack(fill_value=0)
    usa = jogos.dropna(subset=["gols_casa"]).groupby(["temporada", "fonte"]).size().unstack(fill_value=0)
    saida = pd.DataFrame({"jogos": jogos.dropna(subset=["gols_casa"]).groupby("temporada").size()})
    for fonte in PRIORIDADE:
        if fonte in traz:
            saida[fonte] = traz[fonte]
            saida[f"{fonte}_usados"] = usa.get(fonte, 0)
    return saida.fillna(0).astype(int)
