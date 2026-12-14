"""Linha de comando: python -m analistajr coletar <fonte> | fisico | entidades | warehouse."""

import argparse
import sys

from analistajr import entidades, fisico, warehouse
from analistajr.collectors import (
    CartolaCollector,
    ErroColeta,
    FootballDataCollector,
    OpenFootballCollector,
    StatsBombCollector,
)
from analistajr.collectors.football_data import COMPETICOES
from analistajr.collectors.metrica import MetricaCollector
from analistajr.collectors.pff import PFFCollector
from analistajr.collectors.skillcorner import SkillCornerCollector
from analistajr.collectors.transfermarkt import TransfermarktCollector
from analistajr.collectors.wikidata import WikidataCollector
from analistajr.graficos import formatar

FONTES = (
    "statsbomb",
    "football-data",
    "cartola",
    "openfootball",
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
