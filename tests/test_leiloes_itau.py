from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from imoveis_radar.collectors import leiloes_itau as li  # noqa: E402

BIASI_HTML = """
<html><head>
<meta property="og:title" content="Terreno em Adolfo Xavier - Eunápolis/BA" />
<meta property="og:description" content="Terreno em Adolfo Xavier - Eunápolis/BA. Rua São Jorge II, Adolfo Xavier, Eunápolis/BA. Lance mínimo R$ 401.200,00." />
<meta property="og:image" content="https://cdn-biasi.blueintra.com/images/lot/13/80/500/1380097.png" />
<title>Terreno em Adolfo Xavier - Eunápolis/BA | Lote 01 | Biasi Leilões</title>
</head><body> Código do Imóvel 722094 - Itaú Administradora de Consórcios LTDA. Lance Inicial - R$ 401.200,00 </body></html>
"""

FRAZAO_HTML = """
<html><head>
<meta property="og:title" content="Apartamento no Setor Oeste, Goiânia GO" />
<meta property="og:image" content="https://cdn.frazaoleiloes.com.br/images/lot/21/10/500/211000.jpg" />
<title>Leilão de Apartamento no Setor Oeste, Goiânia GO</title>
</head><body>
1º leilão: 23 de novembro de 2026, às 16h30 - Lance Mínimo - R$ 888.103,34
2º leilão: 07 de dezembro de 2026, às 16h30 - Lance Mínimo - R$ 4.404.994,25
CÓDIGO INTERNO DO IMÓVEL:&nbsp;723445 (nº do RGI)
</body></html>
"""

MEGA_URL = "https://www.megaleiloes.com.br/imoveis/casas/sc/cacador/casa-162-m2-santa-catarina-cacador-sc-x132004"
MEGA_HTML = """
<html><head><title>Casa 162 m² - Santa Catarina - Caçador - SC | Mega Leilões</title>
<meta property="og:image" content="https://cdn1.megaleiloes.com.br/batches/132004/x_670x380.jpg" />
</head><body>
Lance mínimo R$ 258.300,00 – Código do imóvel 924861
Lance Inicial R$ 419.300,00 – Código do imóvel 924840
</body></html>
"""


def test_biasi_extrai_codigo_preco_e_local():
    lote = li._lote_biasi(BIASI_HTML, "https://www.biasileiloes.com.br/lotes/37357/x")
    assert lote.codigo == "722094"
    assert lote.preco == "R$ 401.200,00"
    assert lote.cidade == "Eunápolis"
    assert lote.uf == "BA"
    assert lote.bairro == "Adolfo Xavier"
    assert lote.tipo == "Terreno"
    assert lote.endereco == "Rua São Jorge II, Adolfo Xavier"
    assert lote.leiloeiro == "Biasi Leilões"


def test_frazao_escolhe_o_leilao_futuro():
    lote = li._lote_frazao(FRAZAO_HTML, "https://www.frazaoleiloes.com.br/lote/44092-x")
    assert lote.codigo == "723445"
    # o1º já passou (23/11); o preço usado é o do2º (07/12)
    assert lote.preco == "R$ 4.404.994,25"
    assert lote.cidade == "Goiânia"
    assert lote.uf == "GO"
    assert lote.tipo == "Apartamento"


def test_frazao_sem_codigo_retorna_none():
    assert li._lote_frazao("<html><body>sem codigo</body></html>", "https://x/lote/1-a") is None


def test_mega_url_da_categoria_uf_e_cidade():
    lote = li._lote_mega(MEGA_HTML, MEGA_URL)
    assert lote.codigo == "924861"          # pega o do item principal, não o relacionado
    assert lote.preco == "R$ 258.300,00"
    assert lote.tipo == "casa"
    assert lote.cidade == "Cacador"
    assert lote.uf == "SC"


def test_endereco_do_biasi_perde_o_sufixo_de_cidade():
    assert li._limpa_endereco("Rua A, Centro, Eunápolis/BA", "Eunápolis", "BA") == "Rua A, Centro"
    assert li._limpa_endereco("Rua A, Centro", "Eunápolis", "BA") == "Rua A, Centro"


def _row(codigo, preco="0,00"):
    return {
        "Nº do imóvel": codigo, "UF": "RJ", "Cidade": "Rio de Janeiro",
        "Bairro": "", "Endereço": "Rua X", "Preço": preco, "Valor de avaliação": "",
        "Desconto": "", "Financiamento": "", "Descrição": "Casa em Rio de Janeiro/RJ.",
        "Modalidade de venda": "Leilão", "Link de acesso": f"https://www.itau.com.br/imoveis-itau/detalhes?id={codigo}",
        "Imagem": "",
    }


def test_mesclar_preenche_preco_e_adiciona_novos(monkeypatch):
    lotes = {
        "722094": li.Lote(codigo="722094", preco="R$ 401.200,00", cidade="Eunápolis", uf="BA",
                          tipo="Terreno", descricao="Terreno em Eunápolis/BA.", url="https://biasi/lotes/37357", leiloeiro="Biasi Leilões"),
        "924861": li.Lote(codigo="924861", preco="R$ 258.300,00", cidade="Cacador", uf="SC",
                          tipo="Casa", descricao="Casa 162 m² - Caçador - SC", url="https://mega/imoveis/x", leiloeiro="Mega Leilões"),
    }
    monkeypatch.setattr(li, "coletar_leiloes", lambda max_lotes=0: lotes)
    monkeypatch.setenv("ITAU_LEILOES", "1")

    rows = [_row("722094"), _row("999999", preco="10.000,00")]
    saida = li.mesclar_leiloes(rows)

    assert len(saida) == 3                      #2 do Itaú +1 novo
    preenchido = next(r for r in saida if r["Nº do imóvel"] == "722094")
    assert preenchido["Preço"] == "401.200,00"
    intacto = next(r for r in saida if r["Nº do imóvel"] == "999999")
    assert intacto["Preço"] == "10.000,00"      # preço existente não é sobrescrito
    novo = next(r for r in saida if r["Nº do imóvel"] == "924861")
    assert novo["Preço"] == "258.300,00"
    assert novo["Link de acesso"] == "https://mega/imoveis/x"
    assert novo["Descrição"].startswith("Casa em Cacador/SC")


def test_mesclar_desativado_por_variavel(monkeypatch):
    chamado = []
    monkeypatch.setattr(li, "coletar_leiloes", lambda max_lotes=0: chamado.append(1) or {})
    monkeypatch.setenv("ITAU_LEILOES", "0")
    rows = [_row("1")]
    assert li.mesclar_leiloes(rows) == rows
    assert chamado == []


def test_mesclar_sem_lotes_mantem_lista(monkeypatch):
    monkeypatch.setattr(li, "coletar_leiloes", lambda max_lotes=0: {})
    monkeypatch.setenv("ITAU_LEILOES", "1")
    rows = [_row("1")]
    assert li.mesclar_leiloes(rows) == rows


MEGA_RELACIONADOS_HTML = """
<html><head><title>Casa Duplex em Condomínio 87 m² - Interlagos - São Paulo - SP | Mega Leilões</title>
<meta property="og:image" content="https://cdn1.megaleiloes.com.br/batches/131999/x.jpg" />
</head><body>
Lance Inicial R$ 649.700,00 – Código do imóvel 924727 O VALOR DO LANCE mínimo
estipulado para cada imóvel. LOTE 47 – SÃO PAULO/SP – VILA ANDRADE
Lance mínimo R$ 207.600,00 – Código do imóvel 924156 LOTE 47 – SÃO PAULO/SP
Lance mínimo R$ 1.084.000,00 – Código do imóvel 924423 LOTE 48 – RIO DE JANEIRO/RJ
</body></html>
"""

FRAZAO_OUTRO_ROTULO_HTML = """
<html><head><meta property="og:title" content="Casa em Uberlândia MG" /></head>
<body>Código do imóvel 923189 - Proprietário: Itaú Administradora. Lance Mínimo - R$ 151.400,00</body></html>
"""


def test_mega_pega_o_codigo_do_item_principal_e_nao_o_de_destaque():
    """A página lista outros lotes com 'Lance mínimo'; pegar esse pega o código errado."""
    url = "https://www.megaleiloes.com.br/imoveis/casas/sp/sao-paulo/casa-duplex-x131999"
    lote = li._lote_mega(MEGA_RELACIONADOS_HTML, url)
    assert lote.codigo == "924727"          # primeiro código = item principal
    assert lote.preco == "R$ 649.700,00"    # preço da mesma linha
    assert lote.cidade == "Sao Paulo"
    assert lote.uf == "SP"


def test_frazao_aceita_o_segundo_rotulo_de_codigo():
    lote = li._lote_frazao(FRAZAO_OUTRO_ROTULO_HTML, "https://x/lote/1-casa")
    assert lote.codigo == "923189"
    assert lote.preco == "R$ 151.400,00"


def test_mesclar_descarta_imovel_sem_uf(monkeypatch):
    """Linha sem UF reprovaria a validação e derrubaria a fonte inteira."""
    lotes = {
        "999999": li.Lote(codigo="999999", preco="R$ 10.000,00", cidade="", uf="",
                          tipo="Casa", descricao="Casa sem localizacao", url="https://x/lote/1"),
    }
    monkeypatch.setattr(li, "coletar_leiloes", lambda max_lotes=0: lotes)
    monkeypatch.setenv("ITAU_LEILOES", "1")
    saida = li.mesclar_leiloes([_row("1")])
    assert len(saida) == 1                      # o inválido não entra
    assert saida[0]["Nº do imóvel"] == "1"


def test_mesclar_completa_uf_a_partir_do_texto_do_lote(monkeypatch):
    lotes = {
        "999999": li.Lote(codigo="999999", preco="R$ 10.000,00", cidade="", uf="",
                          tipo="Casa", descricao="Casa no bairro Centro, GOIANIA/GO. Terreno de...", url="https://x/lote/2"),
    }
    monkeypatch.setattr(li, "coletar_leiloes", lambda max_lotes=0: lotes)
    monkeypatch.setenv("ITAU_LEILOES", "1")
    saida = li.mesclar_leiloes([_row("1")])
    novo = next(r for r in saida if r["Nº do imóvel"] == "999999")
    assert novo["UF"] == "GO"
    assert novo["Cidade"] == "GOIANIA"
