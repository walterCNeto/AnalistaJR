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

## Fase 3 (implementada): mercado, pessoas e cruzamento

### transfermarkt-datasets (`transfermarkt.py`)

[dcaribou/transfermarkt-datasets](https://github.com/dcaribou/transfermarkt-datasets),
publicado como CC0. Os CSV vão à mão para `data/manual/transfermarkt/`; o coletor não
baixa nada e **não acessa o site do Transfermarkt**. O conjunto é derivado desse site:
revise os termos antes de republicar qualquer dado. Retrato usado: 05/09/2026.

Cobertura em `competitions.csv` (65 competições; a lista completa fica em
`data/bronze/transfermarkt/cobertura.json`):

- **O Brasileirão Série A (`BRA1`) está coberto.** A Série B não.
- Ligas nacionais (31): A1, ARG1, AUS1, BE1, BRA1, C1, DK1, ES1, FR1, GB1, GR1, IT1,
  JAP1, KR1, L1, MEX1, MLS1, NL1, NO1, PL1, PO1, RO1, RSK1, RU1, SA1, SC1, SE1, SER1,
  TR1, TS1, UKR1
- Seleções (5): AFAC, AFCN, COPA, EURO, FIWC
- Também copas nacionais, supercopas e competições europeias de clubes

Cuidados com esses dados:

- Os jogos do Brasileirão começam na temporada `2024`, e a numeração é a do
  transfermarkt: a temporada `2025` é o campeonato disputado em **2026**.
- O placar de jogo decidido nos pênaltis soma as cobranças (a final de 2022 aparece
  como 7 x 5). O coletor as desconta usando os eventos `Shootout`.
- Há transferências com data futura (fim de empréstimo, acertos anunciados).
- `game_events` e `game_lineups` estão no bronze, mas não no app.
- `national_teams.csv` não traz Cabo Verde, Costa do Marfim, Curaçao, Haiti nem RD Congo.

### Wikidata (`wikidata.py`)

SPARQL em `query.wikidata.org/sparql`, dados CC0, User-Agent identificado
(`AnalistaJR/<versão>`), 2 s entre consultas, cache de 7 dias. Identificadores
descobertos consultando o próprio Wikidata:

| ID | Significado | Uso |
|---|---|---|
| P286 | head coach | equipe → técnico |
| P6087 | coach of sports team | pessoa → equipe (inclui auxiliares) |
| P488 | chairperson | presidente do clube |
| P580 / P582 | start time / end time | período (qualificadores) |
| P2868, P3831 | papel da pessoa | marcar auxiliar ou interino |
| P118 | league or competition | clubes das Séries A e B (qualquer rank) |
| P1923 | participating team | times da Copa de 2026 |
| P1532 / P17 | country for sport / country | ligar o time da Copa à seleção |
| P106 / P39 | occupation / position held | árbitros |
| P27 / P569 | country of citizenship / date of birth | árbitros |
| P31 | instance of | filtrar pessoas e seleções |
| P7223 | Transfermarkt team ID | cruzamento exato de clubes |
| Q206813 / Q610175 | Série A / Série B | |
| Q5020214 | 2026 FIFA World Cup | |
| Q135408445 | men's national association football team | |
| Q859528 / Q20994440 | association football referee / FIFA referee | |
| Q155, Q5 | Brasil, ser humano | |

Limitações:

- O Wikidata não guarda a lista de clubes de cada temporada. Entram os clubes que
  **já tiveram** Série A ou B no campo de liga (57), mais o Mirassol, adicionado à mão.
- Muitos mandatos não têm data de fim; datas em que só se sabe o ano vêm como 1º de janeiro.
- **Presidentes são raríssimos**: só 5 clubes, a maioria sem período.
- Árbitros: os brasileiros com essa ocupação mais os marcados como FIFA.
- `clubes_brasil_tm` é uma tabela auxiliar (nome e ID) de todos os clubes brasileiros
  com P7223, usada para reconhecer transferências com clube brasileiro fora da Série A.

## Cruzamento de entidades (`entidades.py`)

`python -m analistajr entidades` cria `dim_clube_canonico`, `dim_jogador_canonico`,
`mapa_clube` e `mapa_jogador`, e as views passam a ter `id_analistajr` ao lado das
colunas originais. Rode de novo depois de cada coleta.

- **Clubes**, nesta ordem: correção manual (`data/mapeamentos/clubes_manual.csv`), ID
  do Transfermarkt informado pelo Wikidata, nome normalizado igual, nome parecido
  (rapidfuzz ≥ 90, só clubes). Países diferentes nunca se juntam.
- **Jogadores** com data de nascimento: mesma data e nome parecido. Sem data: nome
  muito parecido (≥ 92) e mesmo clube no mesmo ano. Empate não cruza.
- O que não cruzou fica em `data/mapeamentos/pendentes_*.csv` (fora do git).

Onde a taxa é baixa: a StatsBomb (Copa 2022) e a SkillCorner não informam data de
nascimento, e não há no transfermarkt-datasets escalação da Copa de 2022 nem da
A-League nesses nomes abreviados. Esses jogadores ficam sem cruzamento.

## Histórico do Brasileirão (fase 4)

| Temporadas | Fonte | Formato | Licença |
|---|---|---|---|
| 2003–2017 | [footballcsv/cache.wfb](https://github.com/footballcsv/cache.wfb) | CSV | CC0 (domínio público) |
| 2018–2025 | [openfootball/south-america](https://github.com/openfootball/south-america) | Football.TXT | CC0 (domínio público) |

Na base dos modelos, cada jogo aparece uma vez (temporada, mandante, visitante). Quando
duas fontes têm o mesmo jogo, vale a primeira de: football-data.org, transfermarkt,
openfootball, footballcsv.

## Próximas fases (não implementadas)

| Fase | Conteúdo | Conferir antes de começar |
|---|---|---|
| 4 | Súmulas da CBF | termos do site e formato dos PDFs |
