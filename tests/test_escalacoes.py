from analistajr.escalacoes import casar_sumula
from analistajr.entidades import sem_uf


def jogador(i, nome, camisa=None):
    return {"id": i, "nomes": [nome], "camisa": camisa}


def test_casa_nome_abreviado_e_usa_a_camisa():
    origem = [jogador("s1", "c elliott", 3), jogador("s2", "joao", 10)]
    destino = [jogador("t1", "callan elliot", 3), jogador("t2", "joao pedro", 10), jogador("t3", "joao paulo", 8)]
    assert casar_sumula(origem, destino) == {"s1": "t1", "s2": "t2"}


def test_empate_nao_casa():
    origem = [jogador("s1", "silva")]
    destino = [jogador("t1", "thiago silva"), jogador("t2", "david silva")]
    assert casar_sumula(origem, destino) == {}


def test_nome_de_clube_com_sigla_do_estado():
    assert sem_uf("Flamengo RJ") == sem_uf("CR Flamengo")
    assert sem_uf("América MG") != sem_uf("América RN")
