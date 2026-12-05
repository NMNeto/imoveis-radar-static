from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from imoveis_radar.collectors.extrair_bradesco import (  # noqa: E402
    cidade_do_item,
    endereco_do_name,
    formato_data,
    linha_de_item,
    preco_br,
    preco_do_item,
    tipo_da_categoria,
)

ITEM = {
    "guid": "416c87e6-1854-42cf-834f-736dbb053781",
    "name": "Apartamento - Florianópolis/SC - Rua Tenente Silveira 210, Centro",
    "category": "Apartamento",
    "city": "Florianópolis",
    "state": "SC",
    "neighborhood": "Centro",
    "price": "996500",
    "min_auction_value_1": "996500",
    "min_auction_value_2": "547035",
    "final_auction_value": "None",
    "description": "Área Privativa: 99,60m². Matrícula: 7.557.",
    "date_auction_1": "2026-12-08T09:00:00.000Z",
    "date_auction_2": "2026-12-10T09:00:00.000Z",
    "auctioneer": {"name": "Pestana Leilões"},
    "realstate_auction_type": "alienacao-fiduciaria",
    "slug": "apartamento-florianopolissc-rua-tenente-silveira-210-centro-6_1",
    "images": ["https://images.vitrinebradesco.com.br/x/1.jpg"],
}


def test_preco_formata_em_reais():
    assert preco_br("996500") == "996.500,00"
    assert preco_br(None) == "0,00"
    assert preco_br("None") == "0,00"
    assert preco_br("") == "0,00"


def test_preco_caia_nos_campos_de_lance():
    sem_price = dict(ITEM, price="None", final_auction_value="None")
    assert preco_do_item(sem_price) == "996.500,00"  # min_auction_value_1
    so_final = dict(ITEM, price="None", min_auction_value_1="None", final_auction_value="490684")
    assert preco_do_item(so_final) == "490.684,00"
    nada = dict(ITEM, price=None, min_auction_value_1=None, final_auction_value=None)
    assert preco_do_item(nada) == "0,00"
    assert preco_do_item(ITEM) == "996.500,00"


def test_cidade_vem_do_campo_ou_da_descricao():
    assert cidade_do_item(ITEM) == "Florianópolis"
    sem_cidade = dict(ITEM, city="", description="Planaltina-GO. Bairro Setor Norte. Rua 06.")
    assert cidade_do_item(sem_cidade) == "Planaltina"
    assert cidade_do_item(dict(ITEM, city="", description="sem padrao aqui")) == ""


def test_endereco_sai_do_name_de_tres_partes():
    assert endereco_do_name(ITEM["name"]) == "Rua Tenente Silveira 210, Centro"
    assert endereco_do_name("Casa - Goiânia/GO") == ""
    assert endereco_do_name("") == ""


def test_tipo_da_categoria():
    assert tipo_da_categoria("Apartamento") == "apartamento"
    assert tipo_da_categoria("Imóvel Comercial") == "comercial"
    assert tipo_da_categoria("Sala/Escritório") == "sala"
    assert tipo_da_categoria("Sítio") == "rural"
    assert tipo_da_categoria("Outros") == ""
    assert tipo_da_categoria("") == ""


def test_formato_data():
    assert formato_data("2026-12-08T09:00:00.000Z") == "08/12/2026"
    assert formato_data("None") == ""
    assert formato_data("") == ""


def test_linha_de_item_completa():
    linha = linha_de_item(ITEM)
    assert linha["Nº do imóvel"] == ITEM["guid"]
    assert linha["UF"] == "SC"
    assert linha["Cidade"] == "Florianópolis"
    assert linha["Bairro"] == "Centro"
    assert linha["Endereço"] == "Rua Tenente Silveira 210, Centro"
    assert linha["Preço"] == "996.500,00"
    assert linha["Valor de avaliação"] == ""
    assert linha["Modalidade de venda"] == "Leilão"
    assert linha["Tipo"] == "apartamento"
    assert linha["Link de acesso"].startswith("https://vitrinebradesco.com.br/auctions/")
    assert linha["Imagem"].endswith("1.jpg")
    assert "Data do leilão: 08/12/2026" in linha["Descrição"]
    assert "Segundo leilão: 10/12/2026" in linha["Descrição"]
    assert "Leiloeiro: Pestana Leilões" in linha["Descrição"]
    assert "alienacao fiduciaria" in linha["Descrição"]


def test_linha_sem_guid_e_vazia():
    assert linha_de_item({"name": "x"}) == {}
