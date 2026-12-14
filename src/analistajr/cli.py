"""Linha de comando: python -m analistajr coletar <fonte> | fisico | modelo | entidades | warehouse | publicar."""

import argparse
import sys

from analistajr import entidades, fisico, publicar, warehouse
from analistajr.collectors import (
    CartolaCollector,
    ErroColeta,
    FootballDataCollector,
    OpenFootballCollector,
    StatsBombCollector,
)
from analistajr.collectors.football_data import COMPETICOES
from analistajr.collectors.historico import FootballCsvCollector, OpenFootballTxtCollector
from analistajr.collectors.metrica import MetricaCollector
from analistajr.collectors.pff import PFFCollector
from analistajr.collectors.skillcorner import SkillCornerCollector
from analistajr.collectors.transfermarkt import TransfermarktCollector
from analistajr.collectors.wikidata import WikidataCollector
from analistajr.config import caminhos_padrao
from analistajr.graficos import formatar
from analistajr.modelos import base, escolhas, oficial, simulacao, treino, validacao

FONTES = (
    "statsbomb",
    "football-data",
    "cartola",
    "openfootball",
    "historico",
    *fisico.FONTES_TRACKING,
    "transfermarkt",
    "wikidata",
)


def criar_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="analistajr", description="Dados de futebol do AnalistaJR.")
    comandos = parser.add_subparsers(dest="comando", required=True)

    coletar = comandos.add_parser("coletar", help="baixa dados de uma fonte")
    coletar.add_argument("fonte", choices=FONTES)
    coletar.add_argument(
        "--competicao",
        help="statsbomb: número (43 = Copa); football-data: BSA ou WC; openfootball: br.1, en.1, copa",
    )
    coletar.add_argument(
        "--temporada",
        help="statsbomb: número da temporada (106 = Copa 2022); demais: ano, ex. 2026",
    )
    coletar.add_argument("--rodada", type=int, help="cartola: só esta rodada")
    coletar.add_argument("--atualizar", action="store_true", help="ignora o cache e baixa de novo")

    coletar.add_argument("--partida", help="skillcorner, metrica (jogo1..3) e pff: só esta partida")
    coletar.add_argument("--todas", action="store_true", help="skillcorner: todas as partidas (~2 GB)")

    metricas = comandos.add_parser("fisico", help="métricas físicas de uma partida")
    metricas.add_argument("--partida", required=True)
    metricas.add_argument("--fonte", choices=fisico.FONTES_TRACKING)

    modelo = comandos.add_parser("modelo", help="modelos de projeção do Brasileirão")
    modelo.add_argument("acao", choices=("treinar", "backtest", "simular"))
    modelo.add_argument("--rodada", type=int, help="simular: ponto de partida (0 = antes da 1ª)")
    modelo.add_argument(
        "--temporada", type=int,
        help="simular: padrão é a mais recente; backtest: só calcula e grava a simulação dela",
    )

    comandos.add_parser("publicar", help="gera data/gold, a única pasta que o app lê")
    comandos.add_parser("entidades", help="cruza clubes e jogadores entre as fontes")
    comandos.add_parser("warehouse", help="recria as tabelas no DuckDB")
    return parser


def _numero(valor: str | None, nome: str) -> int | None:
    if valor is None:
        return None
    if not valor.isdigit():
        raise ErroColeta(f"{nome} deve ser um número, não '{valor}'.")
    return int(valor)


def executar_coleta(args: argparse.Namespace) -> dict[str, int]:
    opcoes = {"atualizar": args.atualizar}
    if args.fonte == "historico":
        antigas = FootballCsvCollector(**opcoes).coletar()
        recentes = OpenFootballTxtCollector(**opcoes).coletar()
        return {f"{t} (footballcsv)": n for t, n in antigas.items()} | {
            f"{t} (openfootball)": n for t, n in recentes.items()
        }
    if args.fonte == "transfermarkt":
        return TransfermarktCollector(**opcoes).coletar()
    if args.fonte == "wikidata":
        return WikidataCollector(**opcoes).coletar()
    if args.fonte == "skillcorner":
        return SkillCornerCollector(**opcoes).coletar(args.partida, args.todas)
    if args.fonte == "metrica":
        return MetricaCollector(**opcoes).coletar(args.partida)
    if args.fonte == "pff":
        return PFFCollector(**opcoes).coletar(args.partida)
    if args.fonte == "statsbomb":
        competicao = _numero(args.competicao, "--competicao")
        temporada = _numero(args.temporada, "--temporada")
        if competicao is None or temporada is None:
            raise ErroColeta("Para a StatsBomb, use --competicao e --temporada (Copa 2022: 43 e 106).")
        return StatsBombCollector(**opcoes).coletar(competicao, temporada)
    if args.fonte == "football-data":
        competicoes = (args.competicao.upper(),) if args.competicao else COMPETICOES
        if not set(competicoes) <= set(COMPETICOES):
            raise ErroColeta("No football-data, --competicao deve ser BSA ou WC.")
        temporada = _numero(args.temporada, "--temporada")
        return FootballDataCollector(**opcoes).coletar(competicoes, temporada)
    if args.fonte == "cartola":
        temporada = _numero(args.temporada, "--temporada")
        return CartolaCollector(**opcoes).coletar(temporada, args.rodada)
    return OpenFootballCollector(**opcoes).coletar(args.competicao or "br.1", args.temporada)


def imprimir_fisico(resumo: list[dict]) -> None:
    colunas = (
        ("minutos", "min"),
        ("distancia_km", "dist km"),
        ("distancia_alta_km", ">19,8 km"),
        ("distancia_sprint_km", ">25,2 km"),
        ("sprints", "sprints"),
        ("vel_max_kmh", "máx km/h"),
        ("vel_p99_kmh", "P99 km/h"),
        ("pct_estimado", "% extrap."),
    )
    print(f"{'jogador':<24}{'time':<26}" + "".join(f"{rotulo:>10}" for _, rotulo in colunas))
    for linha in resumo:
        valores = "".join(f"{formatar(linha[c]):>10}" for c, _ in colunas)
        alerta = "  velocidade máxima suspeita" if linha["vel_suspeita"] else ""
        print(f"{linha['jogador'][:23]:<24}{str(linha['clube'])[:25]:<26}{valores}{alerta}")


def imprimir_entidades(relatorio: dict) -> None:
    titulos = {
        "brasileirao_2026": "Clubes do Brasileirão 2026",
        "clubes": "Clubes (todos)",
        "selecoes": "Seleções",
        "jogadores": "Jogadores",
    }
    for chave, titulo in titulos.items():
        print(f"\n{titulo}: taxa = em comum / menor das duas fontes")
        print(f"  {'par de fontes':<34}{'n A':>8}{'n B':>8}{'comum':>8}{'taxa':>8}")
        for linha in relatorio[chave]:
            par = f"{linha['fonte_a']} x {linha['fonte_b']}"
            print(
                f"  {par:<34}{linha['n_a']:>8}{linha['n_b']:>8}{linha['cruzados']:>8}"
                f"{formatar(float(linha['taxa'])):>8}"
            )
    print(
        f"\nNão cruzados: {relatorio['pendentes_clubes']} clubes/seleções e "
        f"{relatorio['pendentes_jogadores']} jogadores (sem contar o transfermarkt). "
        "Listas em data/mapeamentos/pendentes_*.csv."
    )


def imprimir_base(resumo) -> None:
    print("Jogos com placar por temporada (fonte: traz/usados):")
    fontes = [c for c in resumo.columns if c != "jogos" and not c.endswith("_usados")]
    for temporada, linha in resumo.iterrows():
        partes = [f"{f} {linha[f]}/{linha[f + '_usados']}" for f in fontes if linha[f]]
        print(f"  {temporada}: {linha['jogos']} jogos  ({', '.join(partes)})")


def imprimir_simulacao(tabela) -> None:
    colunas = (("titulo", "título"), ("g4", "G4"), ("g6", "G6"), ("sul_americana", "7º-12º"),
               ("rebaixamento", "cai"), ("pontos_esperados", "pts esp."))
    print(f"{'time':<22}{'pts':>5}{'J':>4}" + "".join(f"{r:>10}" for _, r in colunas))
    for linha in tabela.to_dict("records"):
        print(f"{str(linha['nome'])[:21]:<22}{linha['pontos']:>5}{linha['jogos']:>4}"
              + "".join(f"{formatar(float(linha[c])):>10}" for c, _ in colunas))


def imprimir_publicacao(manifesto: dict) -> None:
    for arquivo in manifesto["arquivos"]:
        print(f"  {arquivo['arquivo']:<26}{arquivo['linhas']:>10} linhas"
              f"{arquivo['bytes'] / publicar.MB:>10.3f} MB")
    print(f"Total: {manifesto['total_bytes'] / publicar.MB:.3f} MB "
          f"(limite {publicar.LIMITE_TOTAL / publicar.MB:.3f} MB)")


def executar_modelo(args: argparse.Namespace) -> None:
    if args.acao == "simular" and args.rodada is None:
        raise ErroColeta("Para simular, informe --rodada N (0 = antes da primeira rodada).")
    jogos, linhas = base.carregar()
    if args.acao == "treinar":
        resumo, historico = treino.treinar(jogos)
        treino.salvar(resumo, historico)
        print(f"Modelo treinado com {resumo['jogos']} jogos até {resumo['ultimo_jogo']}.")
        print(f"  Dixon-Coles: meia-vida de {resumo['meia_vida']} dias; "
              f"mando {formatar(resumo['dixon_coles']['mando'])}; "
              f"rho {formatar(resumo['dixon_coles']['rho'])}")
        print(f"  Elo: K = {resumo['elo']['k']}, mando = {resumo['elo']['mando']}")
    elif args.acao == "backtest" and args.temporada:
        conferencia = oficial.conferir(jogos)
        validacao.simulacao_da_temporada(
            validacao.Previsor(jogos), args.temporada, conferencia["ajustes"],
            escolhas.MANDO_POR_CLUBE, parciais=caminhos_padrao().modelos / "parciais",
        )
    elif args.acao == "backtest":
        fontes = base.resumo_por_fonte(jogos, linhas)
        imprimir_base(fontes)
        resultado = validacao.executar(
            jogos, conferencia=oficial.conferir(jogos),
            parciais=caminhos_padrao().modelos / "parciais",
        )
        destino = validacao.salvar(resultado, fontes)
        for m in resultado["metricas"]:
            if m["temporada"] == "todas":
                perda = "—" if m["log_loss"] is None else formatar(m["log_loss"])
                print(f"  {validacao.MODELOS[m['modelo']]:<32} log loss {perda}  "
                      f"Brier {formatar(m['brier'])}  RPS {formatar(m['rps'])}")
        print(f"Relatório: {destino}")
    else:
        temporada = args.temporada or int(jogos["temporada"].max())
        meia_vida, penalidade = treino.parametros_da_temporada(validacao.Previsor(jogos), temporada)
        escolha = validacao._escolher_elo(jogos, temporada)
        resumo = {
            "meia_vida_simulacao": meia_vida,
            "penalidade_mando_simulacao": penalidade,
            "elo_simulacao": {"k": escolha["k"], "mando": escolha["mando"]},
        }
        print(f"Temporada {temporada}, vista depois da rodada {args.rodada} "
              f"({simulacao.SIMULACOES} simulações, versão {escolhas.SIMULACAO_PADRAO}):")
        imprimir_simulacao(
            treino.simular_tabela(
                jogos, resumo, temporada, args.rodada, oficial.ajustes_salvos(temporada)
            )
        )


def main(argv: list[str] | None = None) -> int:
    # Saída redirecionada no Windows não tem todas as letras dos nomes de jogadores
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    args = criar_parser().parse_args(argv)
    try:
        if args.comando == "coletar":
            print(f"Coletando de {args.fonte}...")
            for tabela, quantidade in executar_coleta(args).items():
                print(f"  {tabela}: {quantidade} linhas")
        elif args.comando == "fisico":
            imprimir_fisico(fisico.processar_partida(args.partida, fonte=args.fonte)[0])
        elif args.comando == "modelo":
            executar_modelo(args)
            return 0
        elif args.comando == "publicar":
            imprimir_publicacao(publicar.publicar())
            return 0
        elif args.comando == "entidades":
            imprimir_entidades(entidades.executar())
            return 0
        print("Tabelas no DuckDB:")
        for view, quantidade in warehouse.construir().items():
            print(f"  {view}: {quantidade} linhas")
    except ErroColeta as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 1
    return 0
