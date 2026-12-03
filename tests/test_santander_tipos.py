from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from imoveis_radar.collectors import santander_tipos as st  # noqa: E402
from imoveis_radar.tipo import tipo_da_pagina  # noqa: E402

PAGINA = """
<html><body>
<div class="imovel-header__top"><h1 class="details-page__title">Sala Comercial</h1></div>
<div class="property-card__content"><h1 class="property-card__title">Apartamento</h1></div>
</body></html>
"""


def test_le_so_o_titulo_da_pagina_de_detalhe_e_nao_os_cards():
    assert st.titulo_do_html(PAGINA) == "Sala Comercial"
    assert tipo_da_pagina(st.titulo_do_html(PAGINA)) == "sala comercial"


def test_pagina_sem_titulo_devolve_none():
    assert st.titulo_do_html("<html><body><h1>Acesso negado</h1></body></html>") is None
    assert st.titulo_do_html("") is None


def test_id_do_link():
    assert st.id_do_link("https://www.santanderimoveis.com.br/details/8808") == "8808"
    assert st.id_do_link("https://outro.site/x") == ""


def test_pendentes_pula_quem_ja_tem_titulo():
    todos = {"1": "u1", "2": "u2", "3": "u3"}
    lidos = {"1": {"titulo": "Casa"}, "2": {"titulo": None}}
    fila = dict(st.pendentes(todos, lidos, 10))
    assert set(fila) == {"2", "3"}


def test_salvar_e_carregar_roundtrip(tmp_path):
    caminho = tmp_path / "tipos.json"
    st.salvar(caminho, {"8808": {"titulo": "Apartamento"}})
    assert json.loads(caminho.read_text(encoding="utf-8"))["8808"]["titulo"] == "Apartamento"
    assert st.carregar(caminho)["8808"]["titulo"] == "Apartamento"
    assert st.carregar(tmp_path / "nao-existe.json") == {}
