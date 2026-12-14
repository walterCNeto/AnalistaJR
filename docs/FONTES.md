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

## Próximas fases (não implementadas)

| Fase | Conteúdo | Conferir antes de começar |
|---|---|---|
| 2 | `kloppy` com PFF (Copa 2022), SkillCorner e Metrica: distância, velocidade e mapa de calor | licença e forma de acesso de cada conjunto |
| 3 | `transfermarkt-datasets`: valor de mercado e empresários | o conjunto é derivado do Transfermarkt; revisar licença e termos |
| 4 | Wikidata (SPARQL): técnicos, árbitros e dirigentes | dados CC0; identificar o User-Agent |
| 5 | Súmulas da CBF | termos do site e formato dos PDFs |
| 6 | Modelos de projeção | depende de cruzar IDs entre as fontes |
