"""Treina com tudo o que já foi jogado e guarda o resultado para o app e o CLI."""

import json
from datetime import date

import pandas as pd

from analistajr.collectors.base import ErroColeta
from analistajr.config import Caminhos, caminhos_padrao
from analistajr.modelos import base, elo, poisson, validacao


def treinar(jogos: pd.DataFrame, meias_vidas=poisson.MEIAS_VIDAS) -> tuple[dict, pd.DataFrame]:
    """(resumo do modelo, histórico do Elo)."""
    temporada = int(jogos["temporada"].max())
    completas = base.temporadas_completas(jogos)
    previsor = validacao.Previsor(jogos, meias_vidas)
    # Para prever daqui em diante, valida no último ano completo; para simular a
    # temporada atual "voltando no tempo", só no ano anterior a ela
    meia_vida = previsor.meia_vida(completas[-1] + 1)[0]
    meia_vida_simulacao = previsor.meia_vida(temporada)[0]

    escolha = validacao._escolher_elo(jogos, temporada + 1)
    _, motor, historico = elo.percorrer(jogos, escolha["k"], escolha["mando"])

    ultimo = jogos.loc[jogos["gols_casa"].notna(), "data"].max()
    modelo = poisson.Treinador(jogos, meia_vida).modelo(ultimo + pd.Timedelta(days=1), temporada)
    atuais = jogos[jogos["temporada"] == temporada]
    nomes = dict(zip(jogos["casa"], jogos["casa_nome"]))
    resumo = {
        "treinado_em": date.today().isoformat(),
        "temporada": temporada,
        "ultimo_jogo": ultimo.date().isoformat(),
        "jogos": int(jogos["gols_casa"].notna().sum()),
        "meia_vida": meia_vida,
        "meia_vida_simulacao": meia_vida_simulacao,
        "elo": {"k": escolha["k"], "mando": escolha["mando"], "logistico": escolha["logistico"]},
        "dixon_coles": {"base": modelo.base, "mando": modelo.mando, "rho": modelo.rho},
        "times": {
            t: {
                "nome": nomes.get(t, t),
                "ataque": modelo.forcas(t)[0],
                "defesa": modelo.forcas(t)[1],
                "elo": motor.nota(t),
            }
            for t in sorted(set(atuais["casa"]) | set(atuais["fora"]))
        },
    }
    historico["nome"] = historico["time"].map(nomes)
    return resumo, historico


def salvar(resumo: dict, historico: pd.DataFrame, caminhos: Caminhos | None = None) -> None:
    caminhos = caminhos or caminhos_padrao()
    caminhos.modelos.mkdir(parents=True, exist_ok=True)
    (caminhos.modelos / "modelo.json").write_text(
        json.dumps(resumo, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    historico.to_parquet(caminhos.modelos / "elo_historico.parquet", index=False)


def carregar(caminhos: Caminhos | None = None) -> dict:
    caminhos = caminhos or caminhos_padrao()
    arquivo = caminhos.modelos / "modelo.json"
    if not arquivo.exists():
        raise ErroColeta("O modelo ainda não foi treinado. Rode: python -m analistajr modelo treinar")
    return json.loads(arquivo.read_text(encoding="utf-8"))


def modelo_de_placares(resumo: dict) -> poisson.Modelo:
    """Reconstrói o Dixon-Coles guardado."""
    times = list(resumo["times"])
    dc = resumo["dixon_coles"]
    return poisson.Modelo(
        times, dc["base"], dc["mando"], dc["rho"],
        [resumo["times"][t]["ataque"] for t in times],
        [resumo["times"][t]["defesa"] for t in times],
    )
