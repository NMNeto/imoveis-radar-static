from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from imoveis_radar.tipo import tipo_bb, tipo_da_pagina, tipo_do_imovel  # noqa: E402


def test_caixa_e_itau_usam_a_primeira_palavra():
    assert tipo_do_imovel({"fonte": "caixa", "descricao": "Apartamento, 40.00 de área total"}) == "apartamento"
    assert tipo_do_imovel({"fonte": "caixa", "descricao": "Terreno, 0.00 de área"}) == "terreno"
    assert tipo_do_imovel({"fonte": "itau", "descricao": "Casa em Sao Jose do Rio Preto/SP."}) == "casa"


def test_bb_acha_o_tipo_depois_do_id():
    assert tipo_bb("ID74179 FRANCA (SP) Descrição legal: Imóvel Urbano: Prédio Comercial, situado") == "predio"
    assert tipo_bb("ID94842 JUAZEIRINHO (PB) Imóvel Urbano, Casa residencial, situado na Rua") == "casa"
    assert tipo_bb("Apartamento com 43,72 m² de área privativa, situado na Rua") == "apartamento"


def test_bb_assim_descrito_e_residencia():
    assert tipo_bb("ASSIM DESCRITO: Apartamento nº 302, com área privativa de 40,28m²") == "apartamento"
    assert tipo_bb("ASSIM DESCRITO: Casa nº 84, com área de construção de 61,75m²") == "casa"
    assert tipo_bb("Imóvel Urbano: Residência com área construída de 60,00m², dentro de um terreno") == "casa"
    assert tipo_bb("CIDADE OCIDENTAL (GO) Descrição legal: IMÓVEL URBANO: Um apartamento com 50,30m²") == "apartamento"


def test_bb_nao_chuta_quando_nao_ha_tipo():
    assert tipo_bb("Nº DO BEM: 526267801 PATOS (PB) Descrição: IMÓVEL DE MATRÍCULA 54814") is None
    assert tipo_bb("") is None


def test_santander_so_com_o_titulo_da_pagina():
    assert tipo_do_imovel({"fonte": "santander", "descricao": "a. OCUPADO"}) is None
    assert tipo_do_imovel({"fonte": "santander", "descricao": "a. OCUPADO"}, "Apartamento") == "apartamento"


def test_titulo_do_santander():
    assert tipo_da_pagina("Apartamento") == "apartamento"
    assert tipo_da_pagina("Sala Comercial") == "sala"
    assert tipo_da_pagina("") is None
    assert tipo_da_pagina(None) is None


def test_tipo_do_imovel_prefere_titulo_da_pagina_do_santander():
    assert tipo_do_imovel({"fonte": "santander", "descricao": "a. OCUPADO"}, "Sala Comercial") == "sala"
    assert tipo_do_imovel({"fonte": "caixa", "descricao": "Casa, 50 m2"}) == "casa"


def test_carrega_so_titulos_validos(tmp_path):
    import json
    from imoveis_radar.config import Paths
    from imoveis_radar.tipo import carregar_titulos_santander

    raw = tmp_path / "data" / "raw" / "santander"
    raw.mkdir(parents=True)
    (raw / "tipos_santander.json").write_text(
        json.dumps({"1": {"titulo": "Apartamento"}, "2": {"titulo": None}}), encoding="utf-8"
    )
    paths = Paths(root=tmp_path, data=tmp_path / "data", public=tmp_path / "public")
    assert carregar_titulos_santander(paths) == {"1": "Apartamento"}


def test_genericos_da_caixa_nao_viram_tipo():
    assert tipo_do_imovel({"fonte": "caixa", "descricao": "Imóvel, 30 m2"}) is None
    assert tipo_do_imovel({"fonte": "caixa", "descricao": "Outros, 10 m2"}) is None
    assert tipo_do_imovel({"fonte": "caixa", "descricao": "Comercial, 60 m2"}) is None
