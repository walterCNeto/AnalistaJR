"""Treina com tudo o que já foi jogado e guarda o resultado para o app e o CLI."""

import json
from datetime import date

import numpy as np
import pandas as pd

from analistajr.collectors.base import ErroColeta
from analistajr.config import Caminhos, caminhos_padrao
from analistajr.modelos import base, elo, escolhas, poisson, simulacao, validacao


def parametros_da_temporada(previsor, temporada: int) -> tuple[float, float | None]:
    """(meia-vida, penalização do mando por clube) validadas no ano anterior."""
    meia_vida = previsor.meia_vida(temporada)[0]
    if not escolhas.MANDO_POR_CLUBE:
        return meia_vida, None
    return meia_vida, previsor.penalidade_mando(temporada, meia_vida)[0]


def treinar(jogos: pd.DataFrame, meias_vidas=poisson.MEIAS_VIDAS) -> tuple[dict, pd.DataFrame]:
    """(resumo do modelo, histórico do Elo)."""
    temporada = int(jogos["temporada"].max())
    completas = base.temporadas_completas(jogos)
    previsor = validacao.Previsor(jogos, meias_vidas)
    # Para prever daqui em diante, valida no último ano completo; para simular a
    # temporada atual "voltando no tempo", só no ano anterior a ela
    meia_vida, penalidade = parametros_da_temporada(previsor, completas[-1] + 1)
    meia_vida_simulacao, penalidade_simulacao = parametros_da_temporada(previsor, temporada)
    escolha_simulacao = validacao._escolher_elo(jogos, temporada)

    escolha = validacao._escolher_elo(jogos, temporada + 1)
    _, motor, historico = elo.percorrer(jogos, escolha["k"], escolha["mando"])

    ultimo = jogos.loc[jogos["gols_casa"].notna(), "data"].max()
    treinador = poisson.Treinador(jogos, meia_vida, penalidade_mando=penalidade)
    modelo = treinador.modelo(ultimo + pd.Timedelta(days=1), temporada)
    atuais = jogos[jogos["temporada"] == temporada]
    nomes = dict(zip(jogos["casa"], jogos["casa_nome"]))
    resumo = {
        "treinado_em": date.today().isoformat(),
        "temporada": temporada,
        "ultimo_jogo": ultimo.date().isoformat(),
        "jogos": int(jogos["gols_casa"].notna().sum()),
        "meia_vida": meia_vida,
        "meia_vida_simulacao": meia_vida_simulacao,
        "penalidade_mando_simulacao": penalidade_simulacao,
        "elo_simulacao": {"k": escolha_simulacao["k"], "mando": escolha_simulacao["mando"]},
        "elo": {"k": escolha["k"], "mando": escolha["mando"], "logistico": escolha["logistico"]},
        "dixon_coles": {"base": modelo.base, "mando": modelo.mando, "rho": modelo.rho},
        "times": {
            t: {
                "nome": nomes.get(t, t),
                "ataque": modelo.forcas(t)[0],
                "defesa": modelo.forcas(t)[1],
                "desvio_mando": modelo.mando_de(t) - modelo.mando,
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
        desvio_mando=np.array([resumo["times"][t].get("desvio_mando", 0.0) for t in times]),
    )


def probabilidades_padrao(resumo: dict, casa: str, fora: str) -> dict:
    """Vitória, empate e derrota pelos três modelos; a chave "padrao" diz qual vale."""
    dc = poisson.resultado_da_matriz(modelo_de_placares(resumo).matriz(casa, fora))
    diferenca = resumo["times"][casa]["elo"] + resumo["elo"]["mando"] - resumo["times"][fora]["elo"]
    do_elo = elo.probabilidades(resumo["elo"]["logistico"], np.array([diferenca]))[0]
    saida = {"dixon_coles": dc, "elo": do_elo, "ensemble": (dc + do_elo) / 2}
    saida["padrao"] = saida[escolhas.MODELO_PADRAO]
    return saida


def simular_tabela(jogos: pd.DataFrame, resumo: dict, temporada: int, rodada: int,
                   ajustes: dict | None = None) -> pd.DataFrame:
    """Simulação padrão de uma temporada, a partir de uma rodada."""
    ponto = simulacao.Ponto(
        jogos, temporada, rodada, resumo["meia_vida_simulacao"],
        resumo.get("penalidade_mando_simulacao"), ajustes,
    )
    if escolhas.SIMULACAO_PADRAO == "dinamica":
        return ponto.dinamica(resumo["elo_simulacao"]["k"], resumo["elo_simulacao"]["mando"])
    return ponto.estatica()
