"""Configuração: chaves (lidas do .env) e pastas de dados."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[2]
load_dotenv(RAIZ / ".env")


@dataclass(frozen=True)
class Caminhos:
    dados: Path

    @property
    def raw(self) -> Path:
        return self.dados / "raw"

    @property
    def bronze(self) -> Path:
        return self.dados / "bronze"

    @property
    def manual(self) -> Path:
        """Arquivos que o usuário baixa à mão (ex.: PFF)."""
        return self.dados / "manual"

    @property
    def entidades(self) -> Path:
        """Resultado do cruzamento de entidades (recriado por `entidades`)."""
        return self.dados / "entidades"

    @property
    def mapeamentos(self) -> Path:
        """Correções manuais (no git) e listas de pendências."""
        return self.dados / "mapeamentos"

    @property
    def modelos(self) -> Path:
        """Modelos treinados e números do backtest (recriados por `modelo`)."""
        return self.dados / "modelos"

    @property
    def gold(self) -> Path:
        """Só o que o app consome (recriado por `publicar`; vai para o git)."""
        return self.dados / "gold"

    @property
    def relatorios(self) -> Path:
        """Relatórios em texto, ao lado da pasta de dados (vão para o git)."""
        return self.dados.parent / "reports"

    @property
    def banco(self) -> Path:
        return self.dados / "analistajr.duckdb"


def caminhos_padrao() -> Caminhos:
    return Caminhos(RAIZ / "data")


def chave_football_data() -> str | None:
    return os.getenv("FOOTBALL_DATA_KEY") or None
