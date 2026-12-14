"""Todas as páginas, sobre um gold sintético (sem bronze, sem warehouse, sem rede)."""

from pathlib import Path

import pytest
from fixtures import gold_sintetico as sintetico
from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app"
PAGINAS = sorted(p.name for p in (APP / "pages").glob("*.py"))


@pytest.fixture
def gold(tmp_path, monkeypatch):
    pasta = sintetico.criar(tmp_path / "gold")
    monkeypatch.setenv("ANALISTAJR_GOLD", str(pasta))
    return pasta


def abrir(pagina: str | None = None) -> AppTest:
    at = AppTest.from_file(str(APP / "Home.py"), default_timeout=60).run()
    if pagina:
        at.switch_page(f"pages/{pagina}").run()
    return at


def sem_erros(at: AppTest) -> AppTest:
    assert not at.exception, [e.value for e in at.exception]
    return at


def textos(at: AppTest) -> str:
    elementos = [*at.markdown, *at.caption, *at.header, *at.subheader]
    return "\n".join(str(e.value) for e in elementos)


def test_sao_oito_paginas():
    assert len(PAGINAS) == 8


@pytest.mark.parametrize("pagina", [None, *PAGINAS])
def test_pagina_renderiza(gold, pagina):
    at = sem_erros(abrir(pagina))
    assert at.title
    # Mostrar todas as colunas também não pode quebrar
    for botao in at.toggle:
        botao.set_value(True)
    sem_erros(at.run())


@pytest.mark.parametrize("pagina", [None, *PAGINAS])
def test_pagina_renderiza_sem_dados(tmp_path, monkeypatch, pagina):
    monkeypatch.setenv("ANALISTAJR_GOLD", str(sintetico.criar(tmp_path / "vazio", vazio=True)))
    sem_erros(abrir(pagina))


def test_sem_gold_explica_o_que_fazer(tmp_path, monkeypatch):
    monkeypatch.setenv("ANALISTAJR_GOLD", str(tmp_path / "nada"))
    at = sem_erros(abrir())
    assert "publicar" in at.code[0].value


@pytest.mark.parametrize(
    "termo, titulo, cabecalho",
    [
        ("joão", "Jogador", "João Teste"),
        ("azul", "Clube e Seleção", "Azul"),
        ("brazil", "Clube e Seleção", "Brasil"),
        ("tecnico", "Pessoas", "Mestre Técnico"),
        ("juiz", "Pessoas", "Juiz Teste"),
        ("presidente", "Pessoas", "Dona Presidente"),
    ],
)
def test_busca_leva_a_ficha(gold, termo, titulo, cabecalho):
    at = abrir()
    at.text_input[0].input(termo).run()
    next(b for b in at.button if b.key.startswith("ir_")).click().run()
    sem_erros(at)
    assert titulo in at.title[0].value
    assert cabecalho in [h.value for h in at.header]


def test_ficha_do_jogador_mostra_fontes_e_blocos_vazios(gold):
    at = sem_erros(abrir("1_Jogador.py"))
    assert "Agência X" in textos(at)
    assert any("suspeita" in w.value for w in at.warning)
    # O colega não tem mercado, Cartola, lances nem físico
    next(s for s in at.selectbox if s.label == "Jogador").set_value(sintetico.COLEGA).run()
    sem_erros(at)
    assert [c.value for c in at.caption].count("Sem dados nesta fonte.") == 5
