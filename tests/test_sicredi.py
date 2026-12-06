from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from imoveis_radar.collectors.extrair_sicredi import (  # noqa: E402
    COLUNAS,
    bairro_do_endereco,
    cidade_uf,
    linha_do_lote,
    link_do_lote,
    preco_br,
    salvar,
    sem_acento,
    tipo_da_descricao,
    tipo_do_card,
)
from imoveis_radar.csv_sources import read_source_rows, validate_source_csv  # noqa: E402


def test_cidade_uf_do_formato_padrao():
    assert cidade_uf("Terreno - Osório - RS", "") == ("Osório", "RS")
    assert cidade_uf("Casa - Santo Antônio da Patrulha - RS", "") == (
        "Santo Antônio da Patrulha",
        "RS",
    )


def test_cidade_uf_cai_no_endereco_quando_descricao_nao_tem_uf():
    endereco = "Torres/RS. Bairro Praia Grande (in loco). Rua Firmino Torelli, 171."
    assert cidade_uf("Torres RS - Apartamento e Box", endereco) == ("Torres", "RS")


def test_bairro_do_endereco():
    assert (
        bairro_do_endereco("Osório/RS. Bairro Aguapés. Rodovia 101, KM 71, sn.")
        == "Aguapés"
    )
    assert bairro_do_endereco("Três Coroas/RS. Loteamento Cidade Verde. Rua C, sn.") == ""


def test_tipo_do_card_tem_prioridade():
    card = {
        "bens": [
            {
                "caracteristicas": [
                    {"nome": "Tipo", "valor": "Casa"},
                    {"nome": "Área", "valor": "100m²"},
                ]
            }
        ]
    }
    assert tipo_do_card(card) == "Casa"
    assert tipo_do_card({}) == ""


def test_tipo_da_descricao_com_acento():
    assert tipo_da_descricao("Prédio - Parobé - RS") == "Predio"
    assert tipo_da_descricao("Terreno - Osório - RS") == "Terreno"
    assert tipo_da_descricao("Torres RS - Apartamento e Box") == ""


def test_preco_e_link_do_lote():
    assert preco_br(242000) == "242.000,00"
    assert preco_br(None) == ""
    lote = {"leilao": 6402, "id": 445783}
    assert (
        link_do_lote(lote)
        == "https://www.pestanaleiloes.com.br/agenda-de-leiloes/6402/445783"
    )


def test_sem_acento_para_comparar_sicredi():
    assert "sicredi" in sem_acento("Sicredi Educação").lower()
    assert sem_acento("Sicredi Região dos Vales RS") == "Sicredi Regiao dos Vales RS"


def test_linha_do_lote_no_formato_do_pipeline():
    grupo = {"id": 503, "nome": "Sicredi Caminho das Águas"}
    lote = {
        "id": 445783,
        "leilao": 6402,
        "numero": "164",
        "status": "Disponível",
        "descricao": "Terreno - Osório - RS",
        "lanceInicial": 244000,
        "bens": [
            {
                "descricao": "Terreno urbano",
                "origem": "Retomado",
                "observacao": "Desocupado.",
                "subTipoBem": {"nome": "Terreno Urbano"},
                "caracteristicas": [
                    {"idTipoAtributo": 1, "valor": "Osório/RS. Bairro Aguapés. Rua X, 10."}
                ],
                "imagemPrincipal": {"media": "20768619.jpg"},
            }
        ],
    }
    card = {
        "numero": "164",
        "footer": {"nome": "Leilão - Sicredi Central Sul/Sudeste", "date": "2026-12-07T10:00:00Z"},
    }

    linha = linha_do_lote(445783, lote, card, grupo)

    assert linha["Nº do imóvel"] == "445783"
    assert linha["UF"] == "RS"
    assert linha["Cidade"] == "Osório"
    assert linha["Bairro"] == "Aguapés"
    assert linha["Preço"] == "244.000,00"
    assert linha["Modalidade de venda"] == "Leilão"
    assert linha["Empresa Vendedora"] == "Sicredi Caminho das Águas"
    assert linha["Imagem"] == (
        "https://ged.pestanaleiloes.com.br/ged/20768619.jpg"
    )


def test_csv_gerado_e_aceito_pelo_pipeline(tmp_path):
    grupo = {"id": 503, "nome": "Sicredi Caminho das Águas"}
    lote = {
        "id": 445783,
        "leilao": 6402,
        "descricao": "Terreno - Osório - RS",
        "lanceInicial": 244000,
        "bens": [
            {
                "caracteristicas": [
                    {"idTipoAtributo": 1, "valor": "Osório/RS. Bairro Aguapés."}
                ]
            }
        ],
    }
    linha = linha_do_lote(445783, lote, {}, grupo)
    destino = tmp_path / "imoveis_sicredi_geral.csv"

    salvar([linha], str(destino))

    with open(destino, encoding="utf-8-sig", newline="") as handle:
        header = next(csv.reader(handle, delimiter=";"))
    assert header == COLUNAS
    assert read_source_rows(destino)[0][0] == "445783"
    validado = validate_source_csv(destino, "sicredi", min_rows=1)
    assert validado.rows == 1


def test_fonte_sicredi_registrada_no_pipeline():
    from imoveis_radar.config import (
        DEFAULT_MIN_ROWS,
        SOURCE_COLLECTORS,
        SOURCE_FILES,
        SOURCE_NAMES,
        SOURCE_ORDER,
    )

    assert SOURCE_NAMES["sicredi"] == "Sicredi"
    assert SOURCE_FILES["sicredi"] == "imoveis_sicredi_geral.csv"
    assert SOURCE_COLLECTORS["sicredi"] == "extrair_sicredi.py"
    assert "sicredi" in DEFAULT_MIN_ROWS
    assert SOURCE_ORDER.index("sicredi") < SOURCE_ORDER.index("unicred")
