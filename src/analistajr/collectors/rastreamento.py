"""O que os três coletores de rastreamento têm em comum.

Cada um carrega os dados com o kloppy e converte para o mesmo formato:
metros, origem no canto inferior esquerdo, campo de 105 x 68.
"""

from datetime import date

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from kloppy.domain import Ground, VerticalOrientation

from analistajr import fisico
from analistajr.collectors.base import Collector, texto


def quadros_do_kloppy(dataset, estimados: set | None = None) -> pd.DataFrame:
    """Converte um TrackingDataset do kloppy para o formato único.

    Carregue o dataset nas coordenadas do próprio provedor, para que a conversão
    para metros seja uma regra de três simples (sem deformar o campo).
    `estimados` é um conjunto de (frame, jogador_id) com posição estimada.
    """
    sistema = dataset.metadata.coordinate_system
    campo_x = sistema.pitch_dimensions.x_dim
    campo_y = sistema.pitch_dimensions.y_dim
    de_cima_para_baixo = sistema.vertical_orientation == VerticalOrientation.TOP_TO_BOTTOM

    colunas = {nome: [] for nome in fisico.COLUNAS_QUADROS}
    for quadro in dataset.records:
        frame = int(quadro.frame_id)
        periodo = int(quadro.period.id)
        tempo = quadro.timestamp.total_seconds()
        for jogador, dados in quadro.players_data.items():
            ponto = dados.coordinates
            if ponto is None or ponto.x is None or ponto.y is None:
                continue
            x = (ponto.x - campo_x.min) / (campo_x.max - campo_x.min)
            y = (ponto.y - campo_y.min) / (campo_y.max - campo_y.min)
            if de_cima_para_baixo:
                y = 1 - y
            jogador_id = str(jogador.player_id)
            colunas["frame"].append(frame)
            colunas["periodo"].append(periodo)
            colunas["tempo_s"].append(tempo)
            colunas["jogador_id"].append(jogador_id)
            colunas["x"].append(x * fisico.COMPRIMENTO)
            colunas["y"].append(y * fisico.LARGURA)
            colunas["detectado"].append(
                None if estimados is None else (frame, jogador_id) not in estimados
            )
    return pd.DataFrame(colunas)


def elenco_do_kloppy(dataset) -> list[dict]:
    linhas = []
    for equipe in dataset.metadata.teams:
        for jogador in equipe.players:
            sigla = getattr(jogador.starting_position, "code", None)
            linhas.append(
                {
                    "jogador_id": str(jogador.player_id),
                    "jogador": jogador.name or f"Camisa {jogador.jersey_no}",
                    "clube_id": texto(equipe.team_id),
                    "clube": equipe.name,
                    "lado": "casa" if equipe.ground == Ground.HOME else "fora",
                    "camisa": jogador.jersey_no,
                    "posicao": None if sigla in (None, "UNK") else sigla,
                    "titular": jogador.starting,
                }
            )
    return linhas


class ColetorRastreamento(Collector):
    def gravar_partida(
        self,
        partida_id: str,
        quadros: pd.DataFrame,
        elenco: list[dict],
        *,
        competicao: str,
        temporada: str | None = None,
        data: date | None = None,
        gols: tuple = (None, None),
        estadio: str | None = None,
    ) -> dict[str, int]:
        """Grava o bronze da partida e já calcula as métricas físicas."""
        presentes = set(quadros["jogador_id"])
        elenco = [
            {"fonte": self.fonte, "partida_id": partida_id} | j
            for j in elenco
            if j["jogador_id"] in presentes
        ]
        # Quando a fonte não diz quem começou jogando, vale quem está no 1º quadro
        if all(j["titular"] is None for j in elenco):
            primeiro = quadros[quadros["periodo"] == quadros["periodo"].min()]
            iniciais = set(
                primeiro.loc[primeiro["tempo_s"] == primeiro["tempo_s"].min(), "jogador_id"]
            )
            for jogador in elenco:
                jogador["titular"] = jogador["jogador_id"] in iniciais

        clubes = {j["lado"]: (j["clube_id"], j["clube"]) for j in elenco}
        casa, fora = clubes.get("casa", (None, None)), clubes.get("fora", (None, None))
        self.salvar_bronze("escalacoes_tracking", elenco, partida_id)
        partida = {
            "fonte": self.fonte,
            "partida_id": partida_id,
            "competicao": competicao,
            "temporada": temporada,
            "data": data,
            "clube_casa_id": casa[0],
            "clube_casa": casa[1],
            "clube_fora_id": fora[0],
            "clube_fora": fora[1],
            "gols_casa": gols[0],
            "gols_fora": gols[1],
            "estadio": estadio,
            "situacao": "encerrada",
        }
        self.salvar_bronze("partidas", [partida], partida_id)
        self.salvar_bronze(
            "clubes",
            [{"fonte": self.fonte, "clube_id": i, "nome": n} for i, n in (casa, fora) if i],
            partida_id,
        )
        self.salvar_bronze(
            "jogadores",
            [
                {
                    "fonte": self.fonte,
                    "jogador_id": j["jogador_id"],
                    "nome": j["jogador"],
                    "apelido": j["jogador"],
                    "posicao": j["posicao"],
                    "clube_id": j["clube_id"],
                }
                for j in elenco
            ],
            partida_id,
        )

        destino = fisico.arquivo_quadros(self.caminhos, self.fonte, partida_id)
        destino.parent.mkdir(parents=True, exist_ok=True)
        temporario = destino.with_name(destino.name + ".tmp")
        pq.write_table(pa.Table.from_pandas(quadros, preserve_index=False), temporario)
        temporario.replace(destino)

        resumo, _ = fisico.processar_partida(partida_id, self.caminhos, self.fonte)
        return {"partidas": 1, "jogadores": len(resumo), "posições (jogador x instante)": len(quadros)}


def somar(total: dict, parcial: dict) -> None:
    for chave, valor in parcial.items():
        total[chave] = total.get(chave, 0) + valor
