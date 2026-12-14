"""Backtest fora do tempo, métricas, calibragem e relatório.

Para cada temporada de teste T, tudo (parâmetros e forças) sai de jogos
anteriores. Dentro de T o teste anda rodada a rodada: cada jogo é previsto só
com o que tinha acontecido antes do começo da rodada dele.
"""

import hashlib
import json
from datetime import date
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from analistajr.config import Caminhos, caminhos_padrao
from analistajr.graficos import formatar, grafico_de_calibragem
from analistajr.modelos import base, comparacao, elo, escolhas, poisson, simulacao

MODELOS = {
    "dixon_coles": "Dixon-Coles (mando único)",
    "dixon_coles_clube": "Dixon-Coles (mando por clube)",
    "elo": "Elo",
    "ensemble": "Ensemble (Elo + Dixon-Coles)",
    "frequencias": "Frequências históricas",
    "mandante": "Mandante sempre vence",
}
BASELINES = ("frequencias", "mandante")
TEMPORADAS_DE_TESTE = 3
# "Mandante sempre vence" dá probabilidade zero a empates e derrotas: a log loss
# seria infinita, então ele só é comparado por Brier e RPS
SEM_LOG_LOSS = ("mandante",)
TEMPORADAS_DA_SIMULACAO = range(2018, 2027)
# Por cenário no backtest; o app e `modelo simular` usam simulacao.SIMULACOES
TRAJETORIAS_DO_BACKTEST = 2000
EVENTOS = {"titulo": "Título", "g6": "G6", "rebaixamento": "Rebaixamento"}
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


def prever_dixon_coles(
    jogos: pd.DataFrame, temporada: int, meia_vida: float, penalidade_mando: float | None = None
) -> np.ndarray:
    """Probabilidades dos jogos da temporada, refazendo o modelo a cada corte."""
    corte = base.cortes(jogos)
    treinador = poisson.Treinador(jogos, meia_vida, penalidade_mando=penalidade_mando)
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

    def __init__(self, jogos: pd.DataFrame, meias_vidas=poisson.MEIAS_VIDAS,
                 penalidades_mando=poisson.PENALIDADES_MANDO):
        self.jogos, self.meias_vidas = jogos, meias_vidas
        self.penalidades_mando = penalidades_mando
        self._feitas: dict = {}

    def dixon_coles(self, temporada: int, meia_vida: float, penalidade_mando: float | None = None):
        chave = (temporada, meia_vida, penalidade_mando)
        if chave not in self._feitas:
            self._feitas[chave] = prever_dixon_coles(
                self.jogos, temporada, meia_vida, penalidade_mando
            )
        return self._feitas[chave]

    def _validar(self, temporada: int, opcoes, prever) -> tuple:
        """Escolhe pela log loss na temporada anterior à informada."""
        alvo = self.jogos[self.jogos["temporada"] == temporada - 1]
        usar = _avaliaveis(alvo).to_numpy()
        perdas = {
            o: log_loss(prever(temporada - 1, o)[usar], resultados(alvo[usar])) for o in opcoes
        }
        return min(perdas, key=perdas.get), perdas

    def meia_vida(self, temporada: int) -> tuple[float, dict]:
        return self._validar(temporada, self.meias_vidas, self.dixon_coles)

    def penalidade_mando(self, temporada: int, meia_vida: float) -> tuple[float, dict]:
        return self._validar(
            temporada, self.penalidades_mando, lambda t, p: self.dixon_coles(t, meia_vida, p)
        )


def _escolher_elo(jogos: pd.DataFrame, temporada: int) -> dict:
    """K, mando e logístico escolhidos só com as temporadas anteriores."""
    passado = jogos[jogos["temporada"] < temporada].reset_index(drop=True)
    return elo.escolher_parametros(passado, resultados(passado), _avaliaveis(passado).to_numpy())


def backtest_temporada(previsor: Previsor, temporada: int) -> tuple[dict, dict]:
    """(parâmetros escolhidos, probabilidades por modelo e os resultados) de uma temporada."""
    jogos = previsor.jogos
    meia_vida, _ = previsor.meia_vida(temporada)
    penalidade, _ = previsor.penalidade_mando(temporada, meia_vida)
    ate_agora = jogos[jogos["temporada"] <= temporada]
    treino = ((ate_agora["temporada"] < temporada) & _avaliaveis(ate_agora)).to_numpy()
    y = resultados(ate_agora)
    escolha = _escolher_elo(ate_agora, temporada)

    teste = (ate_agora["temporada"] == temporada).to_numpy()
    corte = base.cortes(ate_agora)
    diferencas = elo.percorrer(ate_agora, escolha["k"], escolha["mando"], corte)[0]
    frequencias = np.bincount(y[treino], minlength=3) / treino.sum()
    alvo = ate_agora[teste]
    usar = _avaliaveis(alvo).to_numpy()
    previsoes = {
        "dixon_coles": previsor.dixon_coles(temporada, meia_vida),
        "dixon_coles_clube": previsor.dixon_coles(temporada, meia_vida, penalidade),
        "elo": elo.probabilidades(escolha["logistico"], diferencas[teste]),
        "frequencias": np.tile(frequencias, (teste.sum(), 1)),
        "mandante": np.tile([1.0, 0.0, 0.0], (teste.sum(), 1)),
    }
    previsoes = {m: p[usar] for m, p in previsoes.items()}
    previsoes["resultado"] = resultados(alvo[usar])
    parametros = {
        "meia_vida": meia_vida,
        "penalidade_mando": penalidade,
        "k": escolha["k"],
        "mando": escolha["mando"],
        "frequencias": frequencias.tolist(),
    }
    return parametros, previsoes


def comparar_modelos(previsoes: dict, y: np.ndarray, pares: list[tuple[str, str]]) -> list[dict]:
    """Bootstrap pareado e Diebold-Mariano da diferença entre cada par (a - b)."""
    saida = []
    for a, b in pares:
        for metrica, perda in (("log_loss", comparacao.perda_log), ("rps", comparacao.perda_rps)):
            da, db = perda(previsoes[a], y), perda(previsoes[b], y)
            saida.append(
                {"a": a, "b": b, "metrica": metrica}
                | comparacao.bootstrap_pareado(da, db)
                | comparacao.diebold_mariano(da, db)
            )
    return saida


def brier_da_simulacao(previsao: pd.DataFrame, real: pd.DataFrame) -> dict:
    """Erro ao quadrado médio, entre os times, das chances de título, G6 e queda."""
    posicao = real.set_index("time")["posicao"].loc[previsao["time"]].to_numpy()
    aconteceu = {
        "titulo": posicao == 1,
        "g6": posicao <= simulacao.G6,
        "rebaixamento": posicao > len(posicao) - simulacao.REBAIXADOS,
    }
    return {e: float(((previsao[e].to_numpy() - v) ** 2).mean()) for e, v in aconteceu.items()}


def simulacao_da_temporada(
    previsor: Previsor, temporada: int, ajustes: dict, por_clube: bool,
    rodadas=RODADAS_DA_SIMULACAO, n: int = TRAJETORIAS_DO_BACKTEST,
    amostras: int = poisson.AMOSTRAS_BOOTSTRAP, parciais: Path | None = None, avisar=print,
) -> pd.DataFrame:
    """Uma linha por time, rodada de partida e versão, com o resultado real ao lado.

    Com `parciais`, grava um Parquet por temporada e reaproveita o que já existe
    (o nome do arquivo muda se os dados ou a configuração mudarem).
    """
    jogos = previsor.jogos
    do_ano = ajustes.get(str(temporada), {})
    arquivo = None
    if parciais:
        ate = jogos[jogos["temporada"] <= temporada]
        marca = json.dumps(
            [len(ate), float(ate["gols_casa"].sum()), float(ate["gols_fora"].sum()), sorted(do_ano.items()),
             list(rodadas), n, amostras, por_clube, list(previsor.meias_vidas),
             list(previsor.penalidades_mando)]
        )
        resumo = hashlib.sha1(marca.encode()).hexdigest()[:10]
        arquivo = parciais / f"simulacao_{temporada}_{resumo}.parquet"
        if arquivo.exists():
            avisar(f"  simulação de {temporada}: já calculada")
            return pd.read_parquet(arquivo)

    avisar(f"  simulação de {temporada}...")
    meia_vida, _ = previsor.meia_vida(temporada)
    penalidade = previsor.penalidade_mando(temporada, meia_vida)[0] if por_clube else None
    escolha = _escolher_elo(jogos, temporada)
    real = simulacao.tabela_final(jogos, temporada, do_ano).set_index("time")
    ultima = jogos.loc[jogos["temporada"] == temporada, "rodada"].max()
    partes = []
    for rodada in [r for r in rodadas if r <= ultima]:
        ponto = simulacao.Ponto(jogos, temporada, rodada, meia_vida, penalidade, do_ano)
        versoes = {
            "estatica": ponto.estatica(n),
            "dinamica": ponto.dinamica(escolha["k"], escolha["mando"], n, amostras),
        }
        for versao, previsao in versoes.items():
            previsao["temporada"], previsao["rodada"] = int(temporada), int(rodada)
            previsao["versao"] = versao
            previsao["posicao_real"] = real.loc[previsao["time"], "posicao"].to_numpy()
            previsao["pontos_reais"] = real.loc[previsao["time"], "pontos"].to_numpy()
            partes.append(previsao)
    tabela = pd.concat(partes, ignore_index=True)
    if arquivo:
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        temporario = arquivo.with_suffix(".tmp")
        tabela.to_parquet(temporario, index=False)
        temporario.replace(arquivo)
    return tabela


def _real_de(previsao: pd.DataFrame) -> pd.DataFrame:
    real = previsao[["time", "nome", "posicao_real", "pontos_reais"]]
    real = real.rename(columns={"posicao_real": "posicao", "pontos_reais": "pontos"})
    return real.sort_values("posicao").reset_index(drop=True)


def validar_simulacao(previsor: Previsor, temporadas, ajustes: dict, por_clube: bool,
                      **opcoes) -> dict:
    """Simula cada temporada a partir de várias rodadas, nas duas versões."""
    linhas, detalhes = [], []
    for temporada in temporadas:
        tabela = simulacao_da_temporada(previsor, temporada, ajustes, por_clube, **opcoes)
        for (rodada, versao), previsao in tabela.groupby(["rodada", "versao"], sort=False):
            previsao = previsao.reset_index(drop=True)
            real = _real_de(previsao)
            linhas.append(
                {"temporada": int(temporada), "rodada": int(rodada), "versao": versao}
                | brier_da_simulacao(previsao, real)
            )
            detalhes.append((temporada, int(rodada), versao, previsao, real))
    tabela = pd.DataFrame(linhas)
    colunas = list(EVENTOS)
    por_rodada = tabela.groupby(["rodada", "versao"])[colunas].mean().reset_index()
    geral = tabela.groupby("versao")[colunas].mean().reset_index()
    geral.insert(0, "rodada", "todas")
    resumo = pd.concat([por_rodada.astype({"rodada": str}), geral], ignore_index=True)
    resumo["media"] = resumo[colunas].mean(axis=1)
    return {"linhas": linhas, "resumo": resumo.to_dict("records"), "detalhes": detalhes}


def resumo_de_um_ponto(rodada: int, previsao: pd.DataFrame, real: pd.DataFrame) -> dict:
    """Campeão e rebaixados previstos x reais."""
    campeao = real.iloc[0]
    rebaixados = real[real["posicao"] > len(real) - simulacao.REBAIXADOS]
    favorito = previsao.loc[previsao["titulo"].idxmax()]
    caem = previsao.nlargest(simulacao.REBAIXADOS, "rebaixamento")
    por_time = previsao.set_index("time")
    erro = (por_time["pontos_esperados"] - real.set_index("time")["pontos"]).abs()
    return {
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


def executar(jogos: pd.DataFrame, temporadas: list[int] | None = None,
             meias_vidas=poisson.MEIAS_VIDAS, penalidades_mando=poisson.PENALIDADES_MANDO,
             temporadas_simulacao=None, n_simulacoes: int = TRAJETORIAS_DO_BACKTEST,
             parciais: Path | None = None,
             amostras: int = poisson.AMOSTRAS_BOOTSTRAP, conferencia: dict | None = None,
             avisar=print) -> dict:
    completas = base.temporadas_completas(jogos)
    temporadas = temporadas or completas[-TEMPORADAS_DE_TESTE:]
    if temporadas_simulacao is None:
        temporadas_simulacao = [t for t in completas if t in TEMPORADAS_DA_SIMULACAO]
    conferencia = conferencia or {
        "ajustes": {}, "divergencias": [], "conferidas": [], "sem_tabela": [],
        "nao_identificados": [],
    }
    previsor = Previsor(jogos, meias_vidas, penalidades_mando)

    parametros, por_temporada = {}, {}
    for temporada in temporadas:
        avisar(f"  backtest {temporada}...")
        parametros[temporada], por_temporada[temporada] = backtest_temporada(previsor, temporada)

    y = np.concatenate([por_temporada[t]["resultado"] for t in temporadas])
    previsoes = {
        m: np.vstack([por_temporada[t][m] for t in temporadas])
        for m in ("dixon_coles", "dixon_coles_clube", "elo", "frequencias", "mandante")
    }
    # Mando único ou por clube: fica o de menor log loss
    por_clube = log_loss(previsoes["dixon_coles_clube"], y) < log_loss(previsoes["dixon_coles"], y)
    dc = "dixon_coles_clube" if por_clube else "dixon_coles"
    previsoes["ensemble"] = (previsoes["elo"] + previsoes[dc]) / 2

    anos = np.concatenate([[t] * len(por_temporada[t]["resultado"]) for t in temporadas])
    linhas, calibragens = [], {}
    for modelo in MODELOS:
        p = previsoes[modelo]
        for temporada in [*temporadas, "todas"]:
            quais = np.ones(len(y), bool) if temporada == "todas" else anos == temporada
            m = metricas(p[quais], y[quais])
            if modelo in SEM_LOG_LOSS:
                m["log_loss"] = None
            linhas.append({"modelo": modelo, "temporada": str(temporada)} | m)
        if modelo != "mandante":
            calibragens[modelo] = calibragem(p, y).to_dict("records")

    total = {m["modelo"]: m["log_loss"] for m in linhas if m["temporada"] == "todas"}
    individual = min(("elo", dc), key=total.get)
    outra = "dixon_coles" if por_clube else "dixon_coles_clube"
    avisar("  comparações pareadas...")
    comparacoes = comparar_modelos(
        previsoes, y, [("elo", dc), ("ensemble", individual), (dc, outra)]
    )

    validacao_sim = validar_simulacao(
        previsor, temporadas_simulacao, conferencia["ajustes"], por_clube,
        n=n_simulacoes, amostras=amostras, parciais=parciais, avisar=avisar,
    )
    gerais = {r["versao"]: r["media"] for r in validacao_sim["resumo"] if r["rodada"] == "todas"}
    melhor_simulacao = min(gerais, key=gerais.get)
    ultima = max(temporadas_simulacao)
    detalhes = validacao_sim.pop("detalhes")
    real = next(d[4] for d in detalhes if d[0] == ultima)
    caem = real[real["posicao"] > len(real) - simulacao.REBAIXADOS]

    return {
        "gerado_em": date.today().isoformat(),
        "trajetorias": n_simulacoes,
        "amostras_bootstrap": amostras,
        "temporadas": temporadas,
        "parametros": {str(t): p for t, p in parametros.items()},
        "metricas": linhas,
        "calibragem": calibragens,
        "comparacoes": comparacoes,
        "escolhas": {
            "mando_por_clube": bool(por_clube),
            "modelo_padrao": min(("elo", dc, "ensemble"), key=total.get).replace("_clube", ""),
            "simulacao_padrao": melhor_simulacao,
            "dixon_coles": dc,
            "melhor_individual": individual,
        },
        "oficial": {k: v for k, v in conferencia.items() if k != "ajustes"},
        "temporadas_simulacao": [int(t) for t in temporadas_simulacao],
        "validacao_simulacao": validacao_sim,
        "simulacao": {
            "temporada": int(ultima),
            "versao": melhor_simulacao,
            "campeao_real": real.iloc[0]["nome"],
            "rebaixados_reais": caem["nome"].tolist(),
            "rodadas": [
                resumo_de_um_ponto(d[1], d[3], d[4])
                for d in detalhes
                if d[0] == ultima and d[2] == melhor_simulacao
            ],
        },
    }


def veredito(resultado: dict) -> dict:
    """Quais modelos vencem os baselines em log loss no total?"""
    total = {
        m["modelo"]: m["log_loss"]
        for m in resultado["metricas"]
        if m["temporada"] == "todas" and m["log_loss"] is not None
    }
    corte = min(total[b] for b in BASELINES if b in total)
    vencedores = [m for m, v in total.items() if m not in BASELINES and v < corte]
    return {"vencem_os_baselines": vencedores, "melhor": min(total, key=total.get)}


def _n(valor) -> str:
    return "—" if valor is None else formatar(float(valor))


def _d(valor: float) -> str:
    """Diferenças pequenas: sinal e 4 casas (com 3, quase todas virariam zero)."""
    return f"{valor:+.4f}".replace(".", ",")


def _tabela_md(cabecalho: list[str], linhas: list[list[str]]) -> str:
    marcas = ["---"] + ["---:"] * (len(cabecalho) - 1)
    return "\n".join(f"| {' | '.join(linha)} |" for linha in [cabecalho, marcas, *linhas])


def _secao_comparacoes(resultado: dict) -> list[str]:
    linhas = [
        [
            f"{MODELOS[c['a']]} − {MODELOS[c['b']]}",
            "Log loss" if c["metrica"] == "log_loss" else "RPS",
            _d(c["diferenca"]),
            f"{_d(c['ic_inferior'])} a {_d(c['ic_superior'])}",
            _n(c["estatistica"]),
            _n(c["p_valor"]),
        ]
        for c in resultado["comparacoes"]
    ]
    return [
        "## Comparação pareada (mesmos jogos)",
        f"Negativo = o primeiro errou menos. Bootstrap por jogo com {comparacao.REAMOSTRAGENS} "
        f"reamostragens (semente {comparacao.SEMENTE}); DM = Diebold-Mariano com correção de "
        "Harvey-Leybourne-Newbold. Diferenças com 4 casas.",
        _tabela_md(["Comparação", "Métrica", "Diferença", "IC 95%", "DM", "p"], linhas),
        "“Melhor individual” e a versão do Dixon-Coles usada no ensemble foram definidos pela "
        "própria log loss de teste, o que favorece um pouco quem foi escolhido.",
    ]


def _secao_mando(resultado: dict) -> list[str]:
    total = {m["modelo"]: m for m in resultado["metricas"] if m["temporada"] == "todas"}
    linhas = []
    for modelo in ("dixon_coles", "dixon_coles_clube"):
        faixa = next(
            (f for f in resultado["calibragem"][modelo] if abs(f["de"] - 0.5) < 1e-9), None
        )
        linha = [MODELOS[modelo], _n(total[modelo]["log_loss"]), _n(total[modelo]["rps"])]
        if faixa:
            linha += [
                str(faixa["n"]), _n(faixa["previsto"]), _n(faixa["observado"]),
                f"{_n(faixa['ic_inferior'])} a {_n(faixa['ic_superior'])}",
            ]
        else:
            linha += ["0", "—", "—", "—"]
        linhas.append(linha)
    penalidades = ", ".join(
        f"{t}: {p['penalidade_mando']:g}" for t, p in resultado["parametros"].items()
    )
    return [
        "## Mando único × mando por clube",
        _tabela_md(
            ["Versão", "Log loss", "RPS", "n (0,500–0,600)", "Previsto", "Observado", "IC 95%"],
            linhas,
        ),
        f"Penalização L2 do desvio de cada clube, escolhida na temporada anterior: {penalidades}. "
        f"**Menor log loss: {MODELOS[resultado['escolhas']['dixon_coles']]}.**",
    ]


def _secao_oficial(oficial: dict) -> list[str]:
    partes = [
        "## Tabela oficial × soma dos resultados",
        "Conferidas (football-data.org): "
        + (", ".join(map(str, oficial["conferidas"])) or "nenhuma")
        + ". Sem tabela oficial disponível no plano gratuito: "
        + (", ".join(map(str, oficial["sem_tabela"])) or "nenhuma")
        + " (nelas vale a soma dos resultados).",
    ]
    if oficial["nao_identificados"]:
        partes.append("Times não identificados: " + "; ".join(oficial["nao_identificados"]) + ".")
    if not oficial["divergencias"]:
        return partes + ["**Nenhuma divergência** nas temporadas conferidas."]
    return partes + [
        _tabela_md(
            ["Temporada", "Time", "Pontos oficiais", "Calculados", "Jogos oficiais",
             "Jogos calculados", "Aplicada"],
            [
                [str(d["temporada"]), d["time"], str(d["pontos_oficiais"]),
                 str(d["pontos_calculados"]), str(d["jogos_oficiais"]), str(d["jogos_calculados"]),
                 "sim" if d["aplicada"] else "não"]
                for d in oficial["divergencias"]
            ],
        )
    ]


def _secao_simulacao(resultado: dict) -> list[str]:
    anos = resultado["temporadas_simulacao"]
    nomes = {"estatica": "Estática", "dinamica": "Dinâmica com incerteza"}
    s = resultado["simulacao"]
    partes = [
        "## Simulação: estática × dinâmica",
        f"Temporadas {min(anos)} a {max(anos)} ({len(anos)}), **{resultado['trajetorias']} trajetórias "
        f"por cenário** neste backtest (o app e `modelo simular` usam {simulacao.SIMULACOES}), "
        f"semente {simulacao.SEMENTE}. Brier médio entre os times (menor é melhor). A dinâmica "
        "atualiza o Elo a cada jogo simulado; a mudança da diferença de Elo desde o ponto de "
        "partida ajusta os gols esperados do Dixon-Coles (inclinação medida nesse ponto), e cada "
        f"trajetória usa um de {resultado['amostras_bootstrap']} reajustes por bootstrap dos jogos. "
        "O Dixon-Coles não é reajustado dentro da trajetória (seriam milhões de reajustes) e o "
        "Elo em si não é reamostrado.",
        _tabela_md(
            ["A partir da rodada", "Versão", "Título", "G6", "Rebaixamento", "Média"],
            [
                [str(r["rodada"]), nomes[r["versao"]], *[_n(r[e]) for e in EVENTOS], _n(r["media"])]
                for r in resultado["validacao_simulacao"]["resumo"]
            ],
        ),
        f"**Menor média geral: {nomes[resultado['escolhas']['simulacao_padrao']].lower()}.** "
        f"São só {len(anos)} temporadas: diferenças pequenas podem ser acaso.",
        f"## Temporada {s['temporada']} (simulação {nomes[s['versao']].lower()})",
        f"Campeão real: **{s['campeao_real']}**. Rebaixados reais: "
        f"**{', '.join(s['rebaixados_reais'])}**.",
        _tabela_md(
            ["A partir da rodada", "Campeão previsto (chance)", "Chance do campeão real",
             "Rebaixados acertados", "Erro médio de pontos"],
            [
                [str(r["rodada"]), f"{r['campeao_previsto']} ({_n(r['chance_do_previsto'])})",
                 _n(r["chance_do_campeao_real"]),
                 f"{r['rebaixados_acertados']} de {simulacao.REBAIXADOS}",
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
    return partes


def relatorio(resultado: dict, resumo_fontes: pd.DataFrame, imagem: str) -> str:
    temporadas = ", ".join(map(str, resultado["temporadas"]))
    v = veredito(resultado)
    partes = [
        f"# Backtest dos modelos ({resultado['gerado_em']})",
        f"Brasileirão Série A, temporadas de teste: {temporadas}. Cada jogo é previsto só com o "
        "que tinha acontecido antes da rodada dele.",
        "**Vencem o baseline de frequências em log loss:** "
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
        "“Mandante sempre vence” não tem log loss: ele dá chance zero a empate e derrota, e um "
        "único desses jogos torna a log loss infinita (qualquer valor posto no lugar do zero "
        "seria arbitrário e mandaria no número). Ele é comparado por Brier e RPS.",
    ]
    partes += _secao_comparacoes(resultado)
    partes += _secao_mando(resultado)
    partes += [
        "## Parâmetros escolhidos (só com dados anteriores a cada temporada)",
        _tabela_md(
            ["Temporada", "Meia-vida (dias)", "K do Elo", "Mando do Elo", "Freq. casa",
             "Freq. empate", "Freq. fora"],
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
    partes += _secao_simulacao(resultado)
    partes += _secao_oficial(resultado["oficial"])

    em_uso = {
        "mando_por_clube": escolhas.MANDO_POR_CLUBE,
        "modelo_padrao": escolhas.MODELO_PADRAO,
        "simulacao_padrao": escolhas.SIMULACAO_PADRAO,
    }
    diferentes = [k for k, valor in em_uso.items() if resultado["escolhas"][k] != valor]
    aviso = (
        f" **Atenção: este backtest sugere outro valor para {', '.join(diferentes)}.**"
        if diferentes
        else " São os que este backtest indica."
    )
    fontes = [c for c in resumo_fontes.columns if c != "jogos" and not c.endswith("_usados")]
    partes += [
        "## Padrões em uso no app e na linha de comando",
        f"Dixon-Coles com mando {'por clube' if escolhas.MANDO_POR_CLUBE else 'único'}; "
        f"vitória/empate/derrota: {escolhas.MODELO_PADRAO}; simulação "
        f"{'dinâmica' if escolhas.SIMULACAO_PADRAO == 'dinamica' else 'estática'}." + aviso,
        "## Base de partidas",
        "Para cada fonte: jogos com placar que ela traz / quantos foram usados dela "
        "(as demais cópias são descartadas).",
        _tabela_md(
            ["Temporada", "Jogos", *fontes],
            [
                [str(t), str(linha["jogos"])]
                + [f"{linha[c]} / {linha[c + '_usados']}" for c in fontes]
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
