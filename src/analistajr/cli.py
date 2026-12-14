"""Linha de comando: python -m analistajr coletar <fonte> | warehouse."""

import argparse
import sys

from analistajr import warehouse
from analistajr.collectors import (
    CartolaCollector,
    ErroColeta,
    FootballDataCollector,
    OpenFootballCollector,
    StatsBombCollector,
)
from analistajr.collectors.football_data import COMPETICOES

FONTES = ("statsbomb", "football-data", "cartola", "openfootball")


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


def main(argv: list[str] | None = None) -> int:
    args = criar_parser().parse_args(argv)
    try:
        if args.comando == "coletar":
            print(f"Coletando de {args.fonte}...")
            for tabela, quantidade in executar_coleta(args).items():
                print(f"  {tabela}: {quantidade} linhas")
        print("Tabelas no DuckDB:")
        for view, quantidade in warehouse.construir().items():
            print(f"  {view}: {quantidade} linhas")
    except ErroColeta as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 1
    return 0
