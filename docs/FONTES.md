# Fontes de dados

## Fase 1 (implementada)

| Fonte | Coletor | Endereço | Chave | Cobertura | Limitações |
|---|---|---|---|---|---|
| StatsBomb Open Data | `statsbomb.py` | raw.githubusercontent.com/statsbomb/open-data | não | competições e temporadas listadas em `data/competitions.json` | só uma seleção de torneios |
| football-data.org v4 | `football_data.py` | api.football-data.org/v4 | `FOOTBALL_DATA_KEY` | BSA e WC: jogos, clubes, elencos | temporadas antigas dependem do plano; sem eventos |
| Cartola FC | `cartola.py` | api.cartola.globo.com | não | Série A, temporada atual | API não documentada, pode mudar sem aviso; temporadas passadas não são servidas |
| openfootball | `openfootball.py` | football.json e worldcup.json | não | várias ligas e Copas | mantido por voluntários: em 13/12/2026, o Brasileirão 2026 tinha 103 dos 380 jogos sem placar |

Observações:

- O StatsBomb é baixado direto do repositório (e não pela biblioteca `statsbombpy`)
  para guardar o JSON original e aplicar cache, novas tentativas e limite de ritmo.
- O scout do mercado do Cartola é acumulado; `fato_scout_cartola` usa só o endpoint
  `atletas/pontuados/<rodada>`.
- Os termos de uso do Cartola/Globo **não foram revisados**. Fazer isso antes de
  publicar ou redistribuir qualquer dado.
- As datas do football-data.org são convertidas para o horário de Brasília.

## Fase 2 (implementada): rastreamento

Eventos registram os lances com a bola; rastreamento registra a posição de todos os
jogadores várias vezes por segundo. A explicação completa está no
[README](../README.md#dados-de-eventos-x-dados-de-rastreamento).

| Fonte | Coletor | Tipo | Quadros/s (usados) | Observações |
|---|---|---|---|---|
| SkillCorner Open Data | `skillcorner.py` | transmissão | 10 (10) | tracking via Git LFS; eventos dinâmicos guardados em Parquet, ainda sem view |
| Metrica Sports sample data | `metrica.py` | anônimo, completo | 25 (12,5) | jogos 1 e 2 em CSV, jogo 3 em EPTS |
| PFF FC, Copa 2022 | `pff.py` | transmissão | 29,97 (~10) | manual; **testado só com um pacote sintético** |

- **Transmissão tem viés**: jogadores fora da câmera são extrapolados, então
  distância, sprints e velocidade não equivalem a medições de GPS.
- **PFF**: peça o pacote no site da PFF FC e descompacte em `data/manual/pff/`, com
  os arquivos de tracking (`<jogo>.jsonl.bz2`) e as pastas de metadados e escalações
  (nomes contendo `meta` e `roster`, com um `<jogo>.json` por jogo).
- **Metrica CSV**: o kloppy 3.19 inverte o eixo y desses arquivos; o coletor desfaz,
  seguindo a documentação da Metrica (origem no canto superior esquerdo).

## Próximas fases (não implementadas)

| Fase | Conteúdo | Conferir antes de começar |
|---|---|---|
| 3 | `transfermarkt-datasets`: valor de mercado e empresários | o conjunto é derivado do Transfermarkt; revisar licença e termos |
| 4 | Wikidata (SPARQL): técnicos, árbitros e dirigentes | dados CC0; identificar o User-Agent |
| 5 | Súmulas da CBF | termos do site e formato dos PDFs |
| 6 | Modelos de projeção | depende de cruzar IDs entre as fontes |
