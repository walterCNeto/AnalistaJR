"""Backtest fora do tempo, métricas, calibragem e relatório.

Para cada temporada de teste T, tudo (parâmetros e forças) sai de jogos
anteriores. Dentro de T o teste anda rodada a rodada: cada jogo é previsto só
com o que tinha acontecido antes do começo da rodada dele.
"""

import json
from datetime import date

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from analistajr.config import Caminhos, caminhos_padrao
from analistajr.graficos import formatar, grafico_de_calibragem
from analistajr.modelos import base, elo, poisson, simulacao

MODELOS = {
    "dixon_coles": "Dixon-Coles",
    "elo": "Elo",
    "frequencias": "Frequências históricas",
    "mandante": "Mandante sempre vence",
}
BASELINES = ("frequencias", "mandante")
TEMPORADAS_DE_TESTE = 3
# "Mandante sempre vence" daria probabilidade zero a empates e derrotas, e a log
# loss seria infinita: cada um desses resultados recebe 0,001
CHANCE_MINIMA = 0.001
RODADAS_DA_SIMULACAO = (10, 19, 29)
FAIXAS = 10


def resultados(jogos: pd.DataFrame) -> np.ndarray:
    """0 = vitória do mandante, 1 = empate, 2 = vitória do visitante."""
    saldo = (jogos["gols_casa"] - jogos["gols_fora"]).to_numpy(float)
    return np.where(saldo > 0, 0, np.where(saldo == 0, 1, 2))


def _observado(y: np.ndarray) -> np.ndarray:
    return np.eye(3)[y]


def log_loss(p: np.ndarray, y: np.ndarray) -> float:
    """Média de -ln(chance dada ao que aconteceu). Menor é melhor."""
    return float(-np.log(np.clip(p[np.arange(len(y)), y], 1e-15, 1)).mean())


def brier(p: np.ndarray, y: np.ndarray) -> float:
    """Média da soma dos erros ao quadrado nos três resultados (0 a 2)."""
    return float(((p - _observado(y)) ** 2).sum(axis=1).mean())


def rps(p: np.ndarray, y: np.ndarray) -> float:
    """Ranked probability score: leva em conta que empate fica entre vitória e derrota."""
    acumulado = np.cumsum(p - _observado(y), axis=1)[:, :2]
    return float((acumulado**2).sum(axis=1).mean() / 2)


def metricas(p: np.ndarray, y: np.ndarray) -> dict:
    return {
        "jogos": len(y),
        "log_loss": log_loss(p, y),
        "brier": brier(p, y),
        "rps": rps(p, y),
        "acerto": float((p.argmax(axis=1) == y).mean()),
    }


def intervalo_de_wilson(acertos: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Intervalo de 95% para uma proporção."""
    if not total:
        return 0.0, 1.0
    f = acertos / total
    meio = f + z * z / (2 * total)
    meia_largura = z * np.sqrt(f * (1 - f) / total + z * z / (4 * total * total))
    divisor = 1 + z * z / total
    return float(max(0.0, (meio - meia_largura) / divisor)), float(min(1.0, (meio + meia_largura) / divisor))


def calibragem(p: np.ndarray, y: np.ndarray, faixas: int = FAIXAS) -> pd.DataFrame:
    """Junta os três resultados de todos os jogos e compara o previsto com o que houve."""
    previsto, houve = p.ravel(), _observado(y).ravel()
    indice = np.minimum((previsto * faixas).astype(int), faixas - 1)
    linhas = []
    for faixa in range(faixas):
        dentro = indice == faixa
        total = int(dentro.sum())
        if not total:
            continue
        acertos = int(houve[dentro].sum())
        inferior, superior = intervalo_de_wilson(acertos, total)
        linhas.append(
            {
                "de": faixa / faixas,
                "ate": (faixa + 1) / faixas,
                "n": total,
                "previsto": float(previsto[dentro].mean()),
                "observado": acertos / total,
                "ic_inferior": inferior,
                "ic_superior": superior,
            }
        )
    return pd.DataFrame(linhas)


def prever_dixon_coles(jogos: pd.DataFrame, temporada: int, meia_vida: float) -> np.ndarray:
    """Probabilidades dos jogos da temporada, refazendo o modelo a cada corte."""
    corte = base.cortes(jogos)
    treinador = poisson.Treinador(jogos, meia_vida)
    alvo = jogos[jogos["temporada"] == temporada]
    saida = pd.DataFrame(index=alvo.index, columns=range(3), dtype=float)
    for quando, grupo in alvo.groupby(corte[alvo.index]):
        modelo = treinador.modelo(quando, temporada)
        for j in grupo.itertuples():
            saida.loc[j.Index] = poisson.resultado_da_matriz(modelo.matriz(j.casa, j.fora))
    return saida.to_numpy(float)


def _avaliaveis(jogos: pd.DataFrame) -> pd.Series:
    return jogos["gols_casa"].notna() & (jogos["situacao"] != base.FORA_DE_CAMPO)


class Previsor:
    """Guarda o que já foi calculado: a validação de um ano é o teste do anterior."""

    def __init__(self, jogos: pd.DataFrame, meias_vidas=poisson.MEIAS_VIDAS):
        self.jogos, self.meias_vidas = jogos, meias_vidas
        self._feitas: dict = {}

    def dixon_coles(self, temporada: int, meia_vida: float) -> np.ndarray:
        chave = (temporada, meia_vida)
        if chave not in self._feitas:
            self._feitas[chave] = prever_dixon_coles(self.jogos, temporada, meia_vida)
        return self._feitas[chave]

    def meia_vida(self, temporada: int) -> tuple[float, dict]:
        """Escolhida pela log loss na temporada anterior à informada (validação)."""
        validacao = temporada - 1
        alvo = self.jogos[self.jogos["temporada"] == validacao]
        usar = _avaliaveis(alvo).to_numpy()
        perdas = {
            mv: log_loss(self.dixon_coles(validacao, mv)[usar], resultados(alvo[usar]))
            for mv in self.meias_vidas
        }
        return min(perdas, key=perdas.get), perdas


def backtest_temporada(previsor: Previsor, temporada: int) -> tuple[dict, pd.DataFrame]:
    """(parâmetros escolhidos, previsões dos quatro modelos) para uma temporada."""
    jogos = previsor.jogos
    meia_vida, _ = previsor.meia_vida(temporada)
    ate_agora = jogos[jogos["temporada"] <= temporada]
    treino = ((ate_agora["temporada"] < temporada) & _avaliaveis(ate_agora)).to_numpy()
    y = resultados(ate_agora)

    escolha = _escolher_elo(ate_agora, temporada)

    teste = (ate_agora["temporada"] == temporada).to_numpy()
    diferencas = elo.percorrer(ate_agora, escolha["k"], escolha["mando"], base.cortes(ate_agora))[0]
    frequencias = np.bincount(y[treino], minlength=3) / treino.sum()
    previsoes = {
        "dixon_coles": previsor.dixon_coles(temporada, meia_vida),
        "elo": elo.probabilidades(escolha["logistico"], diferencas[teste]),
        "frequencias": np.tile(frequencias, (teste.sum(), 1)),
        "mandante": np.tile([1 - 2 * CHANCE_MINIMA, CHANCE_MINIMA, CHANCE_MINIMA], (teste.sum(), 1)),
    }
    alvo = ate_agora[teste]
    usar = _avaliaveis(alvo).to_numpy()
    tabelas = []
    for nome, p in previsoes.items():
        tabela = pd.DataFrame(p[usar], columns=["p_casa", "p_empate", "p_fora"])
        tabela["modelo"], tabela["temporada"] = nome, temporada
        tabela["resultado"] = resultados(alvo[usar])
        tabelas.append(tabela)
    parametros = {
        "meia_vida": meia_vida,
        "k": escolha["k"],
        "mando": escolha["mando"],
        "frequencias": frequencias.tolist(),
    }
    return parametros, pd.concat(tabelas, ignore_index=True)


def _escolher_elo(jogos: pd.DataFrame, temporada: int) -> dict:
    """K, mando e logístico escolhidos só com as temporadas anteriores."""
    passado = jogos[jogos["temporada"] < temporada].reset_index(drop=True)
    return elo.escolher_parametros(passado, resultados(passado), _avaliaveis(passado).to_numpy())


def backtest_simulacao(previsor: Previsor, temporada: int, rodadas=RODADAS_DA_SIMULACAO,
                       n: int = simulacao.SIMULACOES) -> dict:
    jogos = previsor.jogos
    meia_vida, _ = previsor.meia_vida(temporada)
    real = simulacao.tabela_final(jogos, temporada)
    rebaixados = real[real["posicao"] > len(real) - simulacao.REBAIXADOS]
    campeao = real.iloc[0]
    saida = {
        "temporada": temporada,
        "meia_vida": meia_vida,
        "campeao_real": campeao["nome"],
        "rebaixados_reais": rebaixados["nome"].tolist(),
        "rodadas": [],
    }
    ultima = jogos.loc[jogos["temporada"] == temporada, "rodada"].max()
    for rodada in [r for r in rodadas if r <= ultima]:
        previsao = simulacao.simular_temporada(jogos, temporada, rodada, meia_vida, n)
        favorito = previsao.loc[previsao["titulo"].idxmax()]
        caem = previsao.nlargest(simulacao.REBAIXADOS, "rebaixamento")
        por_time = previsao.set_index("time")
        erro = (por_time["pontos_esperados"] - real.set_index("time")["pontos"]).abs()
        saida["rodadas"].append(
            {
                "rodada": rodada,
                "campeao_previsto": favorito["nome"],
                "chance_do_previsto": float(favorito["titulo"]),
                "chance_do_campeao_real": float(por_time.at[campeao["time"], "titulo"]),
                "rebaixados_previstos": [[r.nome, float(r.rebaixamento)] for r in caem.itertuples()],
                "chance_dos_rebaixados_reais": [
                    [r.nome, float(por_time.at[r.time, "rebaixamento"])] for r in rebaixados.itertuples()
                ],
                "rebaixados_acertados": int(caem["time"].isin(rebaixados["time"]).sum()),
                "erro_medio_de_pontos": float(erro.mean()),
            }
        )
    return saida


def executar(jogos: pd.DataFrame, temporadas: list[int] | None = None,
             meias_vidas=poisson.MEIAS_VIDAS, n_simulacoes: int = simulacao.SIMULACOES,
             avisar=print) -> dict:
    temporadas = temporadas or base.temporadas_completas(jogos)[-TEMPORADAS_DE_TESTE:]
    previsor = Previsor(jogos, meias_vidas)
    parametros, previsoes = {}, []
    for temporada in temporadas:
        avisar(f"  backtest {temporada}...")
        parametros[temporada], tabela = backtest_temporada(previsor, temporada)
        previsoes.append(tabela)
    previsoes = pd.concat(previsoes, ignore_index=True)

    colunas = ["p_casa", "p_empate", "p_fora"]
    linhas, calibragens = [], {}
    for modelo, grupo in previsoes.groupby("modelo", sort=False):
        for temporada, parte in [*grupo.groupby("temporada"), ("todas", grupo)]:
            linhas.append(
                {"modelo": modelo, "temporada": str(temporada)}
                | metricas(parte[colunas].to_numpy(), parte["resultado"].to_numpy())
            )
        if modelo != "mandante":
            calibragens[modelo] = calibragem(
                grupo[colunas].to_numpy(), grupo["resultado"].to_numpy()
            ).to_dict("records")

    avisar(f"  simulação da temporada {temporadas[-1]}...")
    return {
        "gerado_em": date.today().isoformat(),
        "temporadas": temporadas,
        "parametros": {str(t): p for t, p in parametros.items()},
        "metricas": linhas,
        "calibragem": calibragens,
        "simulacao": backtest_simulacao(previsor, temporadas[-1], n=n_simulacoes),
    }


def veredito(resultado: dict) -> dict:
    """Algum dos dois modelos vence os dois baselines em log loss no total?"""
    total = {m["modelo"]: m["log_loss"] for m in resultado["metricas"] if m["temporada"] == "todas"}
    corte = min(total[b] for b in BASELINES)
    vencedores = [m for m in ("dixon_coles", "elo") if total[m] < corte]
    return {"vencem_os_baselines": vencedores, "melhor": min(total, key=total.get)}


def _n(valor) -> str:
    return formatar(float(valor))


def _tabela_md(cabecalho: list[str], linhas: list[list[str]]) -> str:
    marcas = ["---"] + ["---:"] * (len(cabecalho) - 1)
    return "\n".join(f"| {' | '.join(linha)} |" for linha in [cabecalho, marcas, *linhas])


def relatorio(resultado: dict, resumo_fontes: pd.DataFrame, imagem: str) -> str:
    temporadas = ", ".join(map(str, resultado["temporadas"]))
    v = veredito(resultado)
    partes = [
        f"# Backtest dos modelos ({resultado['gerado_em']})",
        f"Brasileirão Série A, temporadas de teste: {temporadas}. Cada jogo é previsto só com o "
        "que tinha acontecido antes da rodada dele.",
        "**Vencem os dois baselines em log loss:** "
        + (", ".join(MODELOS[m] for m in v["vencem_os_baselines"]) or "nenhum modelo")
        + f". Menor log loss no total: {MODELOS[v['melhor']]}.",
        "## Métricas (menor é melhor, exceto acerto)",
        _tabela_md(
            ["Modelo", "Temporada", "Jogos", "Log loss", "Brier", "RPS", "Acerto"],
            [
                [MODELOS[m["modelo"]], m["temporada"], str(m["jogos"]), _n(m["log_loss"]),
                 _n(m["brier"]), _n(m["rps"]), _n(m["acerto"])]
                for m in resultado["metricas"]
            ],
        ),
        "“Mandante sempre vence” recebe 0,001 para empate e para derrota; sem isso a log loss "
        "seria infinita.",
        "## Parâmetros escolhidos (só com dados anteriores a cada temporada)",
        _tabela_md(
            ["Temporada", "Meia-vida (dias)", "K do Elo", "Mando do Elo", "Freq. casa", "Freq. empate", "Freq. fora"],
            [
                [t, str(p["meia_vida"]), str(p["k"]), str(p["mando"]), *map(_n, p["frequencias"])]
                for t, p in resultado["parametros"].items()
            ],
        ),
        "## Calibragem (os três resultados de todos os jogos de teste)",
        f"![Calibragem]({imagem})",
    ]
    for modelo, linhas in resultado["calibragem"].items():
        partes += [
            f"### {MODELOS[modelo]}",
            _tabela_md(
                ["Faixa", "n", "Previsto", "Observado", "IC 95%"],
                [
                    [f"{_n(f['de'])} a {_n(f['ate'])}", str(f["n"]), _n(f["previsto"]),
                     _n(f["observado"]), f"{_n(f['ic_inferior'])} a {_n(f['ic_superior'])}"]
                    for f in linhas
                ],
            ),
        ]
    s = resultado["simulacao"]
    partes += [
        f"## Simulação da temporada {s['temporada']}",
        f"Dixon-Coles com meia-vida de {s['meia_vida']} dias, {simulacao.SIMULACOES} simulações, "
        f"semente {simulacao.SEMENTE}. Campeão real: **{s['campeao_real']}**. Rebaixados reais: "
        f"**{', '.join(s['rebaixados_reais'])}**.",
        _tabela_md(
            ["A partir da rodada", "Campeão previsto (chance)", "Chance do campeão real",
             "Rebaixados acertados", "Erro médio de pontos"],
            [
                [str(r["rodada"]), f"{r['campeao_previsto']} ({_n(r['chance_do_previsto'])})",
                 _n(r["chance_do_campeao_real"]), f"{r['rebaixados_acertados']} de {simulacao.REBAIXADOS}",
                 _n(r["erro_medio_de_pontos"])]
                for r in s["rodadas"]
            ],
        ),
    ]
    for r in s["rodadas"]:
        previstos = ", ".join(f"{n} ({_n(p)})" for n, p in r["rebaixados_previstos"])
        reais = ", ".join(f"{n} ({_n(p)})" for n, p in r["chance_dos_rebaixados_reais"])
        partes.append(
            f"- **Rodada {r['rodada']}** — previstos para cair: {previstos}. "
            f"Chance que os rebaixados reais tinham: {reais}."
        )
    partes += [
        "Na simulação a força dos times fica parada até o fim do campeonato, então as chances "
        "das rodadas iniciais tendem a ser mais seguras do que deveriam. Três pontos de partida "
        "de uma única temporada não bastam para medir a calibragem da simulação.",
        "## Base de partidas",
        "Para cada fonte: jogos com placar que ela traz / quantos foram usados dela "
        "(as demais cópias são descartadas).",
        _tabela_md(
            ["Temporada", "Jogos", *[c for c in resumo_fontes.columns if c != "jogos" and not c.endswith("_usados")]],
            [
                [str(t), str(linha["jogos"])]
                + [f"{linha[c]} / {linha[c + '_usados']}" for c in resumo_fontes.columns
                   if c != "jogos" and not c.endswith("_usados")]
                for t, linha in resumo_fontes.iterrows()
            ],
        ),
    ]
    return "\n\n".join(partes) + "\n"


def salvar(resultado: dict, resumo_fontes: pd.DataFrame, caminhos: Caminhos | None = None):
    """Grava o relatório em reports/ e os números para o app em data/modelos/."""
    caminhos = caminhos or caminhos_padrao()
    caminhos.relatorios.mkdir(parents=True, exist_ok=True)
    caminhos.modelos.mkdir(parents=True, exist_ok=True)
    imagem = f"calibragem_{resultado['gerado_em']}.png"
    figura = grafico_de_calibragem(
        {MODELOS[m]: pd.DataFrame(l) for m, l in resultado["calibragem"].items()}
    )
    figura.savefig(caminhos.relatorios / imagem, dpi=110, bbox_inches="tight")
    plt.close(figura)
    destino = caminhos.relatorios / f"backtest_{resultado['gerado_em']}.md"
    destino.write_text(relatorio(resultado, resumo_fontes, imagem), encoding="utf-8")
    (caminhos.modelos / "backtest.json").write_text(
        json.dumps(resultado, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return destino
