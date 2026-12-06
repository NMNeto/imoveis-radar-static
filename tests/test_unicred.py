from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from imoveis_radar.collectors.extrair_unicred import (  # noqa: E402
    linha_de_imovel,
    parse_detalhe,
    parse_eventos,
    parse_lotes,
    preco_br,
    salvar,
    tipo_da_categoria,
)
from imoveis_radar.csv_sources import validate_source_csv  # noqa: E402

EVENTOS_HTML = """
<div class="card-evento card-anuncio">
  <a href="/evento/detalhes/221226unicred">
    <img class="card-img-top" src="https://armazupleilaovipprd.blob.core.windows.net/uploads/capa.png">
    <div class="situacao">Aberto para lances</div>
    <h1 class="anc-title">LEILÃO DE IMÓVEIS UNICRED - ÓTIMAS OPORTUNIDADES!</h1>
    <span class="anc-date">22/12/2026</span>
    <span class="anc-hour">11:00</span>
    <span class="anc-lote">91 Lotes</span>
    <span class="anc-cod">Cód. 221226UNICRED</span>
    <span class="anc-left-txt"><p>Extrajudicial</p></span>
  </a>
</div>
"""

LOTES_HTML = """
<div class="card-anuncio">
  <a href="/evento/anuncio/predio-com-38389-m-rio-branco-25436">
    <img class="card-img-top" src="https://armazupleilaovipprd.blob.core.windows.net/uploads/foto.png">
    <div class="situacao">Aberto para lances</div>
    <div class="anc-ocup">Desocupado</div>
    <span class="anc-local"><i></i><b>Local:</b> PORTO ALEGRE - RS</span>
    <span class="anc-type">Prédio</span>
    <h1 class="anc-title">Prédio com 383,89 m² - Rio Branco</h1>
    <span class="anc-lel">Leilão Único:</span>
    <span class="valor-atual">R$ 1.213.856,95</span>
    <span class="anc-date">22/12/2026</span>
    <span class="anc-hour">11:00</span>
    <span class="anc-lote">Lote 1</span>
    <span class="anc-left-txt"><p>Extrajudicial</p></span>
  </a>
</div>
"""

DETALHE_HTML = """
<html><body>
  <h5>LOTE 1:</h5>
  <p>Prédio com 383,89 m² - Rio Branco</p>
  <div>Status: <span>Aberto para lances</span></div>
  <div>Tipo de Leilão: <span>Extrajudicial</span></div>
  <div>Código: <span>1071687</span></div>
  <div>Incremento: <span>R$ 50.000,00</span></div>
  <div class="an-desc">
    <span class="an-descitm">Data</span>
    <span class="an-descitm-fll">22/12/2026 11:00</span>
    <span class="an-descitm">Lote</span>
    <span class="an-descitm-fll">1</span>
    <span class="an-descitm">Categoria</span>
    <span class="an-descitm-fll">Prédio</span>
    <span class="an-descitm">Situação</span>
    <span class="an-descitm-fll">Desocupado</span>
  </div>
  <a class="an-document" href="https://armazupleilaovipprd.blob.core.windows.net/uploads/edital.pdf">Edital</a>
  <a class="an-document" href="https://armazupleilaovipprd.blob.core.windows.net/uploads/matricula.pdf">Matrícula</a>
  <span class="an-end"><span>Endereço:</span> RUA MARIANTE, 493, RIO BRANCO</span>
  <span class="an-cty">
    <span>Cidade:</span> PORTO ALEGRE
    <span>Estado:</span> RS
    <span>CEP: </span><span class="cep"> 90430181</span>
  </span>
  <span class="an-lei"><span>Leiloeiro:</span> VICENTE PAULO - JUCEMA N° 12/96</span>
  <span class="an-obs"><p>Prédio com área construída de 383,89m².
  Matrícula 34.107 - RI da 1ª Zona de Porto Alegre - RS.
  Condições de Pagamento: Financiamento bancário.
  Lance Inicial: R$ 1.213.856,95</p></span>
  <img src="https://armazupleilaovipprd.blob.core.windows.net/uploads/foto.png">
  <a class="an-map" href="https://www.google.com/maps/place/x/@-30.0321697,-51.2069869,654m/data=!3m2"></a>
</body></html>
"""

EVENTO = {
    "titulo": "LEILÃO DE IMÓVEIS UNICRED - ÓTIMAS OPORTUNIDADES!",
    "codigo": "Cód. 221226UNICRED",
    "url": "https://www.leilaovip.com.br/evento/detalhes/221226unicred",
    "data": "22/12/2026",
    "hora": "11:00",
}


def test_parse_eventos_encontra_o_link_do_leilao():
    eventos = parse_eventos(EVENTOS_HTML)
    assert len(eventos) == 1
    evento = eventos[0]
    assert evento["codigo"] == "Cód. 221226UNICRED"
    assert evento["url"].endswith("/evento/detalhes/221226unicred")
    assert evento["lotes_txt"] == "91 Lotes"
    assert evento["data"] == "22/12/2026"


def test_parse_lotes_resume_os_cards():
    lotes = parse_lotes(LOTES_HTML)
    assert len(lotes) == 1
    lote = lotes[0]
    assert lote["local"] == "PORTO ALEGRE - RS"
    assert lote["categoria"] == "Prédio"
    assert lote["valor"] == "R$ 1.213.856,95"
    assert lote["url"].endswith("/evento/anuncio/predio-com-38389-m-rio-branco-25436")


def test_parse_detalhe_extrai_campos_do_lote():
    detalhe = parse_detalhe(DETALHE_HTML, EVENTO["url"])
    assert detalhe["codigo"] == "1071687"
    assert detalhe["lote"] == "1"
    assert detalhe["categoria"] == "Prédio"
    assert detalhe["situacao"] == "Desocupado"
    assert detalhe["tipo_leilao"] == "Extrajudicial"
    assert detalhe["lance_inicial"] == "1.213.856,95"
    assert detalhe["endereco"] == "RUA MARIANTE, 493, RIO BRANCO"
    assert detalhe["cidade"] == "PORTO ALEGRE"
    assert detalhe["estado"] == "RS"
    assert detalhe["cep"] == "90430181"
    assert detalhe["bairro"] == "Rio Branco"
    assert detalhe["area_m2"] == 383.89
    assert detalhe["matricula"].endswith("matricula.pdf")
    assert detalhe["lat"] == -30.0321697
    assert detalhe["lng"] == -51.2069869


def test_linha_de_imovel_monta_o_csv_do_pipeline():
    detalhe = parse_detalhe(DETALHE_HTML, EVENTO["url"])
    linha = linha_de_imovel(detalhe, parse_lotes(LOTES_HTML)[0], EVENTO)
    assert linha["Nº do imóvel"] == "1071687"
    assert linha["UF"] == "RS"
    assert linha["Cidade"] == "PORTO ALEGRE"
    assert linha["Bairro"] == "Rio Branco"
    assert linha["Preço"] == "1.213.856,95"
    assert linha["Tipo"] == "predio"
    assert linha["Modalidade de venda"] == "Leilão"
    assert linha["Financiamento"] == "Sim"
    assert linha["Imagem"].endswith("foto.png")
    assert "221226UNICRED" in linha["Descrição"]
    assert linha["Data do leilão"] == "22/12/2026 11:00"


def test_linha_descarta_lote_sem_uf_ou_cidade():
    detalhe = parse_detalhe(DETALHE_HTML, EVENTO["url"])
    detalhe["estado"] = ""
    assert linha_de_imovel(detalhe, None, EVENTO) == {}


def test_placeholder_de_sem_imagem_nao_vai_para_o_csv():
    detalhe = parse_detalhe(DETALHE_HTML, EVENTO["url"])
    detalhe["imagem"] = ""
    resumo = {"imagem": "https://www.leilaovip.com.br/arquivos/produto-sem-imagem.png"}
    linha = linha_de_imovel(detalhe, resumo, EVENTO)
    assert linha["Imagem"] == ""


def test_preco_e_tipo():
    assert preco_br("R$ 1.213.856,95") == "1.213.856,95"
    assert preco_br("1234567") == "1234567,00"
    assert preco_br("") == "0,00"
    assert tipo_da_categoria("Sala Comercial") == "sala"
    assert tipo_da_categoria("Prédio Comercial") == "predio"
    assert tipo_da_categoria("Imóvel Rural") == "rural"
    assert tipo_da_categoria("Categoria Nova") == ""


def test_salvar_gera_csv_valido_para_o_pipeline(tmp_path):
    detalhe = parse_detalhe(DETALHE_HTML, EVENTO["url"])
    linha = linha_de_imovel(detalhe, parse_lotes(LOTES_HTML)[0], EVENTO)
    destino = tmp_path / "imoveis_unicred_geral.csv"
    salvar([linha], str(destino))
    info = validate_source_csv(destino, "unicred", min_rows=1)
    assert info.rows == 1


def test_fonte_unicred_registrada_no_pipeline():
    from imoveis_radar.config import (
        DEFAULT_MIN_ROWS,
        SOURCE_COLLECTORS,
        SOURCE_FILES,
        SOURCE_NAMES,
        SOURCE_ORDER,
    )

    assert SOURCE_NAMES["unicred"] == "Unicred"
    assert SOURCE_FILES["unicred"] == "imoveis_unicred_geral.csv"
    assert SOURCE_COLLECTORS["unicred"] == "extrair_unicred.py"
    assert "unicred" in DEFAULT_MIN_ROWS
    assert SOURCE_ORDER[-1] == "unicred"
