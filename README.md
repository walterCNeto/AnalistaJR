# AnalistaJR

Dados abertos de futebol (Brasil e mundo) para estudar tática, projeções e mercado.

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

# Recriar as tabelas (a coleta já faz isso sozinha)
python -m analistajr warehouse

# Abrir o app
streamlit run app/Home.py
```

Os downloads ficam guardados. Para baixar de novo, acrescente `--atualizar`.

Para abrir no celular, use o endereço "Network URL" que o Streamlit mostra, com o
celular na mesma rede Wi-Fi. Qualquer pessoa nessa rede consegue abrir o app.

## Onde ficam os dados

| Pasta / arquivo | O que tem |
|---|---|
| `data/raw/<fonte>/` | JSON exatamente como veio da fonte |
| `data/bronze/<fonte>/` | tabelas Parquet com as mesmas colunas para todas as fontes |
| `data/analistajr.duckdb` | as views abaixo |

| View | Cada linha é |
|---|---|
| `dim_clube` | um clube ou seleção, por fonte |
| `dim_jogador` | um jogador, por fonte |
| `fato_partida` | um jogo, por fonte |
| `fato_evento` | um lance (passe, chute, drible...), só StatsBomb |
| `fato_scout_cartola` | um atleta em uma rodada do Cartola |

**Atenção ao contar:** cada fonte tem seus próprios IDs e nomes, que ainda não são
cruzados. O mesmo jogo pode aparecer em mais de uma fonte, então filtre por `fonte`.

Nos placares, a prorrogação conta e a disputa de pênaltis fica em colunas separadas.

## Fontes, licenças e atribuição

| Fonte | O que entra | Licença / condições |
|---|---|---|
| [StatsBomb Open Data](https://github.com/statsbomb/open-data) | partidas, escalações e eventos de competições selecionadas | Gratuito para pesquisa e estudo, sob os termos do repositório (**atribuição obrigatória**, ver abaixo) |
| [football-data.org](https://www.football-data.org/) | jogos, clubes e elencos (BSA e WC) | Termos do serviço, com chave pessoal; plano gratuito limitado a 10 requisições por minuto |
| [Cartola FC](https://cartola.globo.com/) (`api.cartola.globo.com`) | atletas, preços e scouts por rodada | API aberta, mas sem documentação oficial nem licença de reuso: apenas estudo pessoal, sem republicar |
| [openfootball](https://github.com/openfootball) | calendários e placares | Domínio público (CC0) |

### Atribuição da StatsBomb (obrigatória)

> **Fonte dos dados: StatsBomb.**

Os termos dizem que, ao publicar ou compartilhar qualquer análise feita com esses
dados, é preciso citar a StatsBomb como fonte **e usar o logotipo** dela, disponível
no [Media Pack](https://statsbomb.com/media-pack/). O app mostra a citação em texto;
o logotipo ainda precisa ser incluído antes de publicar algo.

## O que NÃO é coberto

- **Tracking do Brasileirão** (posição dos jogadores a cada instante): não há fonte
  aberta. Por isso não há distância percorrida, velocidade nem mapa de calor de
  jogos brasileiros.
- **Eventos lance a lance do Brasileirão**: nenhuma das fontes desta fase entrega.
- **Empresários** fora do que existe no
  [transfermarkt-datasets](https://github.com/dcaribou/transfermarkt-datasets)
  (fase 3, ainda não implementada).
- Este projeto **não raspa o Transfermarkt** nem sites cujos termos proíbem isso.

## Testes

```powershell
pytest
```

Os testes usam respostas falsas e não acessam a internet.

Mais detalhes e próximas fases: [docs/FONTES.md](docs/FONTES.md).
