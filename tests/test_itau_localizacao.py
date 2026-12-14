from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from imoveis_radar.collectors.extrair_itau import (  # noqa: E402
    _tem_localizacao,
    localizacao_do_endereco,
    parse_endereco_detalhe,
)


def test_uf_e_cidade_saem_do_fim_do_endereco():
    assert localizacao_do_endereco(
        "ESTRADA BRASILIO DE LIMA, PARQUE BOTUJURU, 1760, SAO BERNARDO DO CAMPO - SP"
    ) == ("SAO BERNARDO DO CAMPO", "SP")


def test_cidade_com_hifen_nao_quebra():
    assert localizacao_do_endereco("AV. X, 10, SANTA BARBARA D-OESTE - SP") == (
        "SANTA BARBARA D-OESTE",
        "SP",
    )


def test_endereco_sem_uf_nao_inventa_nada():
    assert localizacao_do_endereco("RUA A, 1") is None
    assert localizacao_do_endereco("") is None


def test_endereco_derivado_fica_sem_cidade_e_uf():
    endereco = "RUA CAPITAO PEDROSO, RESTINGA, 656, PORTO ALEGRE - RS"
    cidade, uf = localizacao_do_endereco(endereco)
    assert parse_endereco_detalhe(endereco, cidade, uf) == "RUA CAPITAO PEDROSO, RESTINGA, 656"


def test_linha_com_detalhe_morto_e_descartada():
    assert not _tem_localizacao({"UF": "", "Cidade": "Sob consulta"})
    assert not _tem_localizacao({"UF": "RS", "Cidade": "Sob consulta"})
    assert not _tem_localizacao({"UF": "", "Cidade": "Porto Alegre"})
    assert _tem_localizacao({"UF": "RS", "Cidade": "Porto Alegre"})
