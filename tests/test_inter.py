from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from imoveis_radar.collectors.extrair_inter import (  # noqa: E402
    parse_card,
    preco_de_texto,
    tipo_de_texto,
    url_completa,
)

CARD = (
    "Mercado Balcão Cód. do Produto 67 Apartamento 1 Vaga 64m² | DESOCUPADO | "
    "Maria Da Graça, Rio De Janeiro/RJ - Entrada 30% + 240x | Aceita FGTS "
    "Rio De Janeiro - RJ 64.37m² Registrar Proposta Vinculativa R$ 365.000,00"
)
HREF = "/oferta/apartamento-1-vaga-64m-desocupado-maria-da-graca-rio-de-janeiro-rj-4500652"


def test_parse_card_extra_campos():
    linha = parse_card(CARD, HREF)
    assert linha["Nº do imóvel"] == "67"
    assert linha["UF"] == "RJ"
    assert linha["Cidade"] == "Rio De Janeiro"
    assert linha["Bairro"] == "Maria Da Graça"
    assert linha["Preço"] == "365.000,00"
    assert linha["Valor de avaliação"] == ""
    assert linha["Modalidade de venda"] == "Mercado Balcão"
    assert linha["Tipo"] == "apartamento"
    assert linha["Link de acesso"].startswith("https://inter.superbid.net/oferta/")
    assert "Cód. do Produto 67" in linha["Descrição"]


def test_parse_card_guarda_a_foto_do_cdn():
    foto = "https://ms.sbwebservices.net/photos/686dd724-ae13-4f7b-8c91-37e4eab4186c.jpg"
    linha = parse_card(CARD, HREF, foto)
    assert linha["Imagem"] == foto
    assert parse_card(CARD, HREF)["Imagem"] == ""


def test_parse_card_sem_local_cai_no_cidade_uf():
    texto = "Reservado Cód. do Produto 9 Terreno Com 100m² - Camaçari - BA R$ 99.000,00"
    linha = parse_card(texto, "/oferta/terreno-x")
    assert linha["Cidade"] == "Camaçari"
    assert linha["UF"] == "BA"
    assert linha["Preço"] == "99.000,00"
    assert linha["Modalidade de venda"] == "Reservado"


def test_parse_card_sem_codigo_retorna_none():
    assert parse_card("Mercado Balcão sem codigo nenhum", "/oferta/x") is None


def test_tipo_conhece_o_vocabulario_e_ignora_o_resto():
    assert tipo_de_texto("Apartamento 1 Vaga 64m²") == "apartamento"
    assert tipo_de_texto("Casa Em Condomínio 101m²") == "casa"
    assert tipo_de_texto("Cobertura 80m²") == "cobertura"
    assert tipo_de_texto("Sala Comercial Com 63,9 M²") == "sala"
    assert tipo_de_texto("Apto De 253m²") == "apartamento"
    assert tipo_de_texto("Fazenda 90ha") == "rural"
    # genéricos não viram opção de filtro
    assert tipo_de_texto("Imóvel Com 125 M²") == ""
    assert tipo_de_texto("Área De 420m² - Parada Inglesa") == ""
    assert tipo_de_texto("") == ""


def test_preco_usa_o_ultimo_valor_do_card():
    assert preco_de_texto("... R$ 365.000,00") == "365.000,00"
    assert preco_de_texto("de 30% e saldo R$ 1.590.000,00") == "1.590.000,00"
    assert preco_de_texto("sem preco") == "0,00"


def test_url_completa_aceita_relativa_e_absoluta():
    assert url_completa("/oferta/x").startswith("https://inter.superbid.net/oferta/x")
    assert url_completa("https://outro.site/x") == "https://outro.site/x"
    assert url_completa("") == ""
