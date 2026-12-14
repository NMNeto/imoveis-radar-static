from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from imoveis_radar.collectors import extrair_inter  # noqa: E402
from imoveis_radar.collectors.extrair_inter import (  # noqa: E402
    endereco_da_oferta,
    enriquecer_com_api,
    oferta_id,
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


def _oferta_com_endereco(endereco: str) -> dict:
    return {
        "id": 4500652,
        "product": {
            "template": {
                "groups": [
                    {"properties": [{"title": "Endereço", "value": endereco}]}
                ]
            },
            "location": {"city": "Rio de Janeiro - RJ"},
        },
    }


def test_oferta_id_extrai_o_numero_do_link():
    assert oferta_id("https://inter.superbid.net/oferta/apartamento-x-4500652") == "4500652"
    assert oferta_id("https://inter.superbid.net/oferta/apartamento-x-4500652/") == "4500652"
    assert oferta_id("sem id") == ""


def test_endereco_da_oferta_separa_rua_bairro_cidade_uf_e_cep():
    oferta = _oferta_com_endereco(
        "Avenida Dom Hélder Câmara,3443,APTO 1308 BL 03 - Maria da Graça, "
        "RIO DE JANEIRO/RJ - CEP: 21050-455"
    )
    endereco = endereco_da_oferta(oferta)
    assert endereco["Endereço"] == "Avenida Dom Hélder Câmara,3443,APTO 1308 BL 03"
    assert endereco["Bairro"] == "Maria da Graça"
    assert endereco["Cidade"] == "RIO DE JANEIRO"
    assert endereco["UF"] == "RJ"
    assert endereco["CEP"] == "21050-455"


def test_endereco_da_oferta_usa_a_descricao_quando_o_template_nao_tem():
    oferta = {
        "id": 5037404,
        "product": {
            "template": {"groups": []},
            "detailedDescription": (
                "Endereço Completo Rua Copacabana,414,QUADRA 7, LOTE 13 - "
                "Vila Garcia, GOIATUBA/GO - CEP: 75600-000 Características do Imóvel: "
                "Descrição: CASA de 150.0 m2"
            ),
            "location": {"city": "Goiatuba - GO"},
        },
    }
    endereco = endereco_da_oferta(oferta)
    assert endereco["Endereço"] == "Rua Copacabana,414,QUADRA 7, LOTE 13"
    assert endereco["Bairro"] == "Vila Garcia"
    assert endereco["Cidade"] == "GOIATUBA"
    assert endereco["UF"] == "GO"
    assert endereco["CEP"] == "75600-000"


def test_endereco_da_oferta_sem_endereco_retorna_vazio():
    assert endereco_da_oferta({}) == {}
    assert endereco_da_oferta({"product": {"template": {"groups": []}}}) == {}


def test_enriquecer_com_api_preenche_o_endereco_dos_cards(monkeypatch):
    oferta = _oferta_com_endereco(
        "RUA EXEMPLO,10 - CENTRO, RIO DE JANEIRO/RJ - CEP: 20000-000"
    )
    monkeypatch.setattr(extrair_inter, "_buscar_ofertas", lambda ids: {"4500652": oferta})
    linhas = [
        {
            "Nº do imóvel": "67",
            "UF": "RJ",
            "Cidade": "Rio De Janeiro",
            "Bairro": "Maria Da Graça",
            "Endereço": "",
            "Link de acesso": "https://inter.superbid.net/oferta/apartamento-x-4500652",
        }
    ]
    atualizadas = enriquecer_com_api(linhas)
    assert atualizadas[0]["Endereço"] == "RUA EXEMPLO,10"
    assert atualizadas[0]["Bairro"] == "CENTRO"
    assert atualizadas[0]["Cidade"] == "RIO DE JANEIRO"
    assert atualizadas[0]["UF"] == "RJ"


def test_user_agent_usa_a_versao_real_do_chromium():
    assert "Chrome/159.0.0.0" in extrair_inter._user_agent("159.0.8154.6")
    assert "HeadlessChrome" not in extrair_inter._user_agent("159.0.8154.6")


def test_headless_depende_do_display(monkeypatch):
    monkeypatch.delenv("IMOVEIS_INTER_HEADLESS", raising=False)
    monkeypatch.setenv("DISPLAY", ":0")
    assert extrair_inter._headless() is False
    monkeypatch.delenv("DISPLAY", raising=False)
    assert extrair_inter._headless() is True
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setenv("IMOVEIS_INTER_HEADLESS", "1")
    assert extrair_inter._headless() is True
