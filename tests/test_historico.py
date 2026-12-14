from analistajr.collectors.historico import ler_csv, ler_txt


def test_csv_marca_jogo_decidido_fora_de_campo_e_cancelado():
    jogos = ler_csv(
        "Round,Date,Team 1,FT,HT,Team 2,Comments\n"
        "1,Sun Apr 24 2005,Brasiliense DF,0-1 (*),,Vasco da Gama RJ,awd.\n"
        "38,Sun Dec 11 2016,Chapecoense,(*),,Atlético Mineiro,cancelled\n"
    )
    assert [j["situacao"] for j in jogos] == ["decidida fora de campo", "cancelada"]
    assert jogos[0]["gols_fora"] == 1 and jogos[1]["gols_casa"] is None


def test_txt_herda_data_e_vira_o_ano():
    jogos = ler_txt(
        "= Série A\n▪ Matchday 27\n  Sun Dec 27\n    16:00  Bahia  v EC Vitória  2-1 (1-0)\n"
        "           Santos FC v Ceará SC\n  Tue Jan 26 2021\n    Goiás EC v Sport Recife  0-0\n",
        2020,
    )
    assert [str(j["data"]) for j in jogos] == ["2020-12-27", "2020-12-27", "2021-01-26"]
    assert jogos[1]["casa"] == "Santos FC" and jogos[1]["gols_casa"] is None
    assert jogos[0]["rodada"] == "27"
