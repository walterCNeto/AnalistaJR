# AnalistaJR

Dados abertos de futebol (Brasil e mundo) para estudar tática, projeções e mercado.

## Dados de eventos x dados de rastreamento

- **Eventos** são o "lance a lance": cada passe, chute ou falta, com quem fez, onde e
  quando. São uns 3 mil registros por jogo. Dizem o que aconteceu **com a bola**, mas
  não onde estavam os outros 21 jogadores.
- **Rastreamento** (*tracking*) é a posição de **todos os jogadores várias vezes por
  segundo** (de 10 a 25). São mais de um milhão de posições por jogo. É dele que saem
  distância percorrida, velocidade, sprints, mapa de calor e formação média.

### Limitação do tracking de transmissão (SkillCorner e PFF)

Ele é extraído do vídeo da TV, e a câmera quase nunca mostra o campo inteiro. Quem
está fora do quadro tem a posição **extrapolada**, ou seja, chutada por um modelo; e
nos replays e paradas pode não haver dado nenhum. Por isso **distância, sprints e
velocidade têm viés** e não devem ser comparados com os de um GPS de clube. Na partida
da SkillCorner usada como exemplo, cerca de metade do tempo dos jogadores de linha é
estimada, e mais de 80% no caso dos goleiros. O app avisa isso e mostra o percentual
de cada jogador.

## Como instalar (Windows, Python 3.11)

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
copy .env.example .env   # só é preciso preencher para o football-data.org
```

## Como usar

```powershell
# Copa do Mundo 2022, jogada por jogada (cerca de 200 MB)
python -m analistajr coletar statsbomb --competicao 43 --temporada 106

# Cartola FC: atletas, preços e pontuação de cada rodada da temporada atual
python -m analistajr coletar cartola

# Resultados: Brasileirão (br.1), outras ligas (en.1, es.1...) ou a Copa (copa)
python -m analistajr coletar openfootball --competicao br.1 --temporada 2026
python -m analistajr coletar openfootball --competicao copa --temporada 2022

# Brasileirão Série A (BSA) e Copa (WC): precisa de FOOTBALL_DATA_KEY no .env
python -m analistajr coletar football-data --competicao BSA

# Rastreamento: SkillCorner (1ª partida, ~95 MB; --partida <id> ou --todas)
python -m analistajr coletar skillcorner --partida 1886347
python -m analistajr coletar metrica          # 3 jogos de amostra, ~220 MB
python -m analistajr coletar pff              # lê data/manual/pff/, não baixa nada

# Métricas físicas de uma partida (a coleta já calcula)
python -m analistajr fisico --partida 1886347

# Recriar as tabelas (a coleta já faz isso sozinha)
python -m analistajr warehouse

# Mercado: lê os CSV de data/manual/transfermarkt/ (não baixa nada)
python -m analistajr coletar transfermarkt
# Técnicos, árbitros e dirigentes
python -m analistajr coletar wikidata
# Cruzar clubes e jogadores entre as fontes (rode depois das coletas)
python -m analistajr entidades

# Projeções do Brasileirão (rode `entidades` depois de `coletar historico`)
python -m analistajr coletar historico      # Série A de 2003 a 2025
python -m analistajr entidades
python -m analistajr modelo treinar         # usado pela página Projeções
python -m analistajr modelo backtest        # relatório em reports/ (~10 min)
python -m analistajr modelo simular --rodada 19

# Gerar data/gold, a única pasta que o app lê (alguns minutos na primeira vez)
python -m analistajr publicar

# Abrir o app
streamlit run app/Home.py
```

Os downloads ficam guardados. Para baixar de novo, acrescente `--atualizar`.

Para abrir no celular, use o endereço "Network URL" que o Streamlit mostra, com o
celular na mesma rede Wi-Fi. Qualquer pessoa nessa rede consegue abrir o app.

## O app

| Página | O que mostra |
|---|---|
| Início | busca única (jogador, clube, seleção, técnico, árbitro) e destaques |
| Jogador | dados, valor de mercado, transferências, Cartola, lances e físico |
| Clube e Seleção | elenco, resultados, Elo, técnicos e dirigentes |
| Jogo | uma partida da Copa de 2022: escalações, passes, rede de passes, chutes e xG |
| Físico | rastreamento: métricas, mapa de calor, formação média |
| Mercado | jogadores, brasileiros e elencos mais valiosos |
| Pessoas | técnicos, árbitros e dirigentes |
| Projeções | quem ganha, tabela do futuro, se o modelo acerta |
| Sobre os dados | cobertura, datas de coleta, licenças e limitações |

O app lê **somente** `data/gold`. Ele funciona num clone limpo do repositório, sem as
outras pastas de dados, e não treina nenhum modelo: os parâmetros e a tabela simulada
a partir de cada rodada já vêm calculados.

## Publicar no Streamlit Cloud

> **Antes de publicar:** `data/gold` contém scouts do Cartola (somente para uso privado)
> e dados de outras fontes com condições próprias (ver a tabela de licenças). Um
> repositório público no GitHub já é uma publicação. Use repositório e app **privados**,
> ou revise os termos de cada fonte antes.

1. Envie o repositório para o GitHub (o `data/gold` vai junto).
2. Entre em [share.streamlit.io](https://share.streamlit.io) com a conta do GitHub.
3. Clique em **Create app** e escolha **Deploy a public app from GitHub** (ou a opção de
   repositório privado, autorizando o acesso).
4. Preencha: **Repository** = `seu-usuario/AnalistaJR`, **Branch** = `main`,
   **Main file path** = `app/Home.py`.
5. Em **Advanced settings**, escolha **Python 3.11**. Não há segredos a preencher.
6. Clique em **Deploy**. O Streamlit instala o `requirements.txt` da raiz e usa o tema de
   `.streamlit/config.toml`.
7. Para restringir quem vê: no app, **Settings → Sharing**, deixe só os e-mails convidados.

Depois disso, cada `git push` para `main` atualiza o app sozinho.

## Atualizar dados

```powershell
.venv\Scripts\Activate.ps1
# 1. coletar (só o que mudou; --atualizar baixa de novo)
python -m analistajr coletar cartola
python -m analistajr coletar football-data --atualizar
python -m analistajr coletar openfootball --competicao br.1 --temporada 2026 --atualizar
python -m analistajr coletar transfermarkt   # depois de trocar os CSV em data/manual/
python -m analistajr coletar wikidata
# 2. cruzar as fontes
python -m analistajr entidades
# 3. treinar (e, de vez em quando, refazer o backtest)
python -m analistajr modelo treinar
python -m analistajr modelo backtest
# 4. gerar a camada gold e conferir o tamanho
python -m analistajr publicar
pytest
# 5. enviar
git add data/gold
git commit -m "dados: atualiza a camada gold"
git push
```

`publicar` para com uma mensagem clara, sem tocar no `data/gold` atual, se o total
passar de 100 MB ou algum arquivo passar de 50 MB. O `data/gold/manifesto.json` guarda,
de cada arquivo, as fontes, a data de coleta, o número de linhas, o tamanho e o hash.

Cada atualização grava os arquivos de novo no histórico do git, que só cresce.

## Onde ficam os dados

| Pasta / arquivo | O que tem |
|---|---|
| `data/raw/<fonte>/` | JSON exatamente como veio da fonte |
| `data/bronze/<fonte>/` | tabelas Parquet com as mesmas colunas para todas as fontes |
| `data/analistajr.duckdb` | as views abaixo |
| `data/gold/` | o que o app lê; é a única pasta de dados que vai para o git (além das correções manuais) |

| View | Cada linha é |
|---|---|
| `dim_clube` | um clube ou seleção, por fonte |
| `dim_jogador` | um jogador, por fonte |
| `fato_partida` | um jogo, por fonte |
| `fato_evento` | um lance (passe, chute, drible...), só StatsBomb |
| `fato_scout_cartola` | um atleta em uma rodada do Cartola |
| `fato_tracking_resumo` | um jogador em uma partida, com as métricas físicas |
| `fato_mapa_calor` | uma célula do campo (grade 21 x 14) de um jogador em uma partida |
| `dim_jogador_mercado`, `dim_clube_mercado`, `dim_selecao`, `dim_competicao` | cadastros do transfermarkt-datasets |
| `fato_valor_mercado` | o valor de um jogador em uma data |
| `fato_transferencia`, `fato_aparicao` | uma transferência; um jogador em uma partida |
| `fato_tecnico`, `fato_dirigente`, `dim_arbitro` | pessoas, do Wikidata |
| `dim_clube_canonico`, `dim_jogador_canonico` | um clube ou jogador, juntando as fontes |
| `mapa_clube`, `mapa_jogador` | de (fonte, id) para `id_analistajr` |
| `coleta` (tabela) | data de coleta de cada dado |

As posições quadro a quadro não entram no DuckDB: ficam em
`data/bronze/<fonte>/tracking/partida_id=<id>/`.

## Como as métricas físicas são calculadas

Os limiares são constantes no início de `src/analistajr/fisico.py`.

| Métrica | Regra |
|---|---|
| Distância | soma dos deslocamentos, com a velocidade suavizada por média móvel de 0,7 s |
| Alta intensidade / sprint | distância percorrida acima de 19,8 km/h / 25,2 km/h |
| Número de sprints | vezes em que ficou 1 s ou mais acima de 25,2 km/h |
| Velocidade máxima | só onde a câmera viu o jogador (posição não extrapolada); acima de 36 km/h é marcada como **suspeita** |
| Velocidade P99 | velocidade superada em só 1% dos instantes vistos; menos sensível a picos falsos |
| % do tempo extrapolado | parte do tempo em que a posição foi calculada por um modelo, não observada |
| Picos impossíveis | acima de 12 m/s (43,2 km/h) são descartados |
| Buracos nos dados | até 3 min, a distância é preenchida em linha reta (um mínimo); acima de 1 s não contam para sprint nem velocidade |
| Minutos | tempo de jogo com acréscimos (por isso passa de 90) |

Todos os times aparecem atacando da esquerda para a direita, num campo de 105 x 68 m.

**Atenção ao contar:** o mesmo jogo pode aparecer em mais de uma fonte, então filtre
por `fonte`. Para juntar fontes, use `id_analistajr` (preenchido por `entidades`); ele
não cobre todos os jogadores, veja [docs/FONTES.md](docs/FONTES.md).

Nos placares, a prorrogação conta e a disputa de pênaltis fica em colunas separadas.

## Modelos de projeção

- **Elo**: nota por time, com vantagem de mando e peso maior para goleadas.
- **Dixon-Coles**: força de ataque e defesa por time; jogos antigos pesam menos.
- **Ensemble** (padrão): média das probabilidades de Elo e Dixon-Coles.
- **Simulação** (padrão: dinâmica): campeonatos sorteados a partir de qualquer rodada; o Elo
  de cada campeonato muda a cada jogo e os parâmetros vêm de 200 reajustes por bootstrap.
  O app usa 10.000 trajetórias; o backtest, 2.000 por cenário.

O backtest é fora do tempo: cada jogo é previsto só com o que veio antes. O relatório em
`reports/` traz métricas, intervalos de confiança das diferenças entre modelos, calibragem,
a validação da simulação (2018 a 2026) e a conferência com a tabela oficial. As diferenças
entre Elo, Dixon-Coles e ensemble são pequenas e não têm significância estatística.

Os padrões ficam em `src/analistajr/modelos/escolhas.py`. A validação da simulação grava
uma parcial por temporada em `data/modelos/parciais/`; se o backtest parar no meio, rode de
novo que ele retoma (`modelo backtest --temporada 2021` calcula só uma).

## Fontes, licenças e atribuição

| Fonte | O que entra | Licença / condições |
|---|---|---|
| [StatsBomb Open Data](https://github.com/statsbomb/open-data) | partidas, escalações e eventos de competições selecionadas | Gratuito para pesquisa e estudo, sob os termos do repositório (**atribuição obrigatória**, ver abaixo) |
| [football-data.org](https://www.football-data.org/) | jogos, clubes e elencos (BSA e WC) | Termos do serviço, com chave pessoal; plano gratuito limitado a 10 requisições por minuto |
| [Cartola FC](https://cartola.globo.com/) (`api.cartola.globo.com`) | atletas, preços e scouts por rodada | API aberta, mas sem documentação oficial nem licença de reuso: apenas estudo pessoal, sem republicar |
| [openfootball](https://github.com/openfootball) | calendários e placares | Domínio público (CC0) |
| [SkillCorner Open Data](https://github.com/SkillCorner/opendata) | tracking de transmissão da A-League 2024/25 | MIT; a SkillCorner pede crédito |
| [Metrica Sports](https://github.com/metrica-sports/sample-data) | 3 jogos anônimos de amostra | sem licença formal; pede uso responsável e citação da fonte |
| PFF FC | tracking da Copa 2022 (colocado à mão) | termos aceitos ao pedir o pacote; não redistribuir |
| [transfermarkt-datasets](https://github.com/dcaribou/transfermarkt-datasets) | jogadores, valores, transferências, partidas | CC0; derivado do Transfermarkt, rever os termos antes de republicar |
| [Wikidata](https://www.wikidata.org/) | técnicos, árbitros, presidentes | CC0 |

### Atribuição da StatsBomb (obrigatória)

> **Fonte dos dados: StatsBomb.**

Os termos dizem que, ao publicar ou compartilhar qualquer análise feita com esses
dados, é preciso citar a StatsBomb como fonte **e usar o logotipo** dela. O app mostra os
dois nas páginas com lances e em "Sobre os dados". O logotipo
(`app/assets/statsbomb.png`) é o que a própria StatsBomb distribui no repositório
[open-data](https://github.com/statsbomb/open-data/tree/master/img).

## O que NÃO é coberto

- **Tracking do Brasileirão** (posição dos jogadores a cada instante): não há fonte
  aberta. Por isso não há distância percorrida, velocidade nem mapa de calor de
  jogos brasileiros.
- **Eventos lance a lance do Brasileirão**: nenhuma das fontes desta fase entrega.
- **Empresários** fora do que existe no transfermarkt-datasets.
- **Valor de mercado da Série B**: o conjunto só cobre a Série A.
- Este projeto **não raspa o Transfermarkt** nem sites cujos termos proíbem isso.

## Testes

```powershell
pytest
```

Os testes usam respostas falsas e um `data/gold` inventado; não acessam a internet.

Mais detalhes e próximas fases: [docs/FONTES.md](docs/FONTES.md).
