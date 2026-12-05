"""Leilões do Itaú publicados nos sites dos leiloeiros (Biasi, Frazão, Mega).

O Itaú publica "Valor: Sob consulta"; os leiloeiros publicam o **lance mínimo**
e, no lote, o **código do imóvel do Itaú** ("Código do Imóvel722094"), o que
permite cruzar por código:

* código já está na lista do Itaú → preenche o preço (que vem0,00);
* código só existe no leiloeiro → vira um imóvel novo, com link para o lote
  (o detalhe do Itaú responde "Não foi possível detalhar o ativo").

Cada site tem um formato próprio; as funções ``_lote_*`` concentram as
diferenças e devolvem um :class:`Lote`.
"""
from __future__ import annotations

import html as html_mod
import logging
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
TIMEOUT = 40
MESES = {
    "janeiro": 1, "fevereiro": 2, "março": 3, "marco": 3, "abril": 4,
    "maio": 5, "junho": 6, "julho": 7, "agosto": 8, "setembro": 9,
    "outubro": 10, "novembro": 11, "dezembro": 12,
}


@dataclass
class Lote:
    codigo: str
    preco: str = ""
    cidade: str = ""
    uf: str = ""
    bairro: str = ""
    tipo: str = ""
    endereco: str = ""
    descricao: str = ""
    imagem: str = ""
    url: str = ""
    leiloeiro: str = ""


def get(url: str, tentativas: int = 2, timeout: int = TIMEOUT) -> str:
    ultimo = None
    for tentativa in range(1, tentativas + 1):
        try:
            requisicao = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(requisicao, timeout=timeout) as resposta:
                return resposta.read().decode("utf-8", "ignore")
        except (urllib.error.URLError, urllib.error.HTTPError, OSError) as exc:
            ultimo = exc
            if tentativa < tentativas:
                time.sleep(1.5 * tentativa)
    raise RuntimeError(f"leilões Itaú: falha ao baixar {url}: {ultimo}")


def limpar(texto) -> str:
    return re.sub(r"\s+", " ", html_mod.unescape(str(texto or ""))).strip()


def texto_da_pagina(html: str) -> str:
    """Texto visível aproximado (tags removidas), já desescapado."""
    return limpar(re.sub(r"<[^>]+>", " ", html))


def meta(html: str, prop: str) -> str:
    padrao = rf'<meta[^>]+(?:property|name)="{prop}"[^>]+content="([^"]*)"'
    m = re.search(padrao, html, re.I) or re.search(
        rf'<meta[^>]+content="([^"]*)"[^>]+(?:property|name)="{prop}"', html, re.I
    )
    return limpar(m.group(1)) if m else ""


def titulo(html: str) -> str:
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    return limpar(m.group(1)) if m else ""


def primeiro(padrao: str, texto: str, grupo: int = 1) -> str:
    m = re.search(padrao, texto, re.I)
    return limpar(m.group(grupo)) if m else ""


def preco_br(valor: str) -> str:
    """Normaliza o valor para ``R$ X``; devolve vazio quando não é preço de verdade.

    O Frazão publica ``Lance inicial: R$ 0,01`` em lote sustado — isso é "sem
    lance mínimo publicado", não um preço de um centavo.
    """
    texto = limpar(valor)
    if not texto or texto.lower() == "none":
        return ""
    bruto = texto.replace("R$", "").strip()
    try:
        numero = float(bruto.replace(".", "").replace(",", "."))
    except ValueError:
        return f"R$ {bruto}" if bruto else ""
    if numero < 1:
        return ""
    return f"R$ {bruto}"


def _data_br(texto: str) -> date | None:
    """``7 de dezembro de2026`` → date(2026,12,7)."""
    m = re.search(r"(\d{1,2})\s+de\s+([a-zçã]+)\s+de\s+(\d{4})", texto, re.I)
    if not m:
        return None
    mes = MESES.get(m.group(2).lower().replace("ç", "c"))
    if not mes:
        return None
    try:
        return date(int(m.group(3)), mes, int(m.group(1)))
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Biasi
# ---------------------------------------------------------------------------

def _lista_biasi() -> list[str]:
    urls: list[str] = []
    for start in (0, 48, 96):
        html = get(
            "https://www.biasileiloes.com.br/Sale/LotListSearch"
            f"?start={start}&limit=48&slug=itau&buscaImovel=false"
            "&estado=&bairro=&cidade=&segmento=&uf=&cid="
        )
        urls.extend(re.findall(r'href="(/lotes/\d+/[^"]+)"', html))
        time.sleep(0.4)
    return _unicos("https://www.biasileiloes.com.br" + u for u in urls)


def _lote_biasi(html: str, url: str) -> Lote | None:
    texto = texto_da_pagina(html)
    codigo = primeiro(r"C[óo]digo\s+do\s+im[óo]vel\s*:?\s*(\d{5,9})", texto)
    if not codigo:
        return None
    preco = primeiro(r"Lance\s+Inicial\s*[-–]\s*R\$\s*([\d.,]+)", texto) or primeiro(
        r"Lance\s+m[íi]nimo\s*[-–]?\s*R\$\s*([\d.,]+)", texto
    )
    og_titulo = meta(html, "og:title") or titulo(html).split("|")[0]
    casamento = re.search(r"-\s*([^/]+?)\s*/\s*([A-Z]{2})\s*$", og_titulo)
    cidade = casamento.group(1).strip() if casamento else ""
    uf = casamento.group(2) if casamento else ""
    tipo = primeiro(r"^\s*([A-Za-zÀ-ÿ]+)", og_titulo)
    bairro = primeiro(r"^(?:[A-Za-zÀ-ÿ]+\s+em\s+|)([^,-]+?)\s*-\s*[^/]+/", og_titulo)
    # og:description: "Terreno em Adolfo Xavier - Eunápolis/BA. Rua São Jorge II... Lance mínimo..."
    og_desc = meta(html, "og:description")
    endereco = ""
    if og_desc and og_titulo:
        resto = og_desc
        if resto.startswith(og_titulo):
            resto = resto[len(og_titulo):].lstrip(". ")
        fim = re.split(r"\s+Lance\s+m[íi]nimo", resto, maxsplit=1)[0]
        fim = fim.split(".")[0].strip(" ,")
        if fim and len(fim) > 8 and not fim.lower().startswith("lance"):
            endereco = fim
    return Lote(
        codigo=codigo,
        preco=preco_br(preco),
        cidade=cidade,
        uf=uf,
        bairro=bairro,
        tipo=tipo,
        endereco=_limpa_endereco(endereco, cidade, uf),
        descricao=og_desc,
        imagem=meta(html, "og:image"),
        url=url,
        leiloeiro="Biasi Leilões",
    )


# ---------------------------------------------------------------------------
# Frazão
# ---------------------------------------------------------------------------

def _lista_frazao() -> list[str]:
    urls: list[str] = []
    for start in range(0, 140, 20):
        html = get(
            "https://www.frazaoleiloes.com.br/Sale/LotListSearch"
            f"?start={start}&limit=20&comitenteSlug=itau&loteAtivo=true&page=1"
        )
        urls.extend(re.findall(r'href="(/lote/\d+-[^"]+)"', html))
        time.sleep(0.4)
    return _unicos("https://www.frazaoleiloes.com.br" + u for u in urls)


def _preco_frazao(texto: str) -> str:
    """Escolhe o lance mínimo da próxima data de leilão (1º ou2º).

    O portal às vezes imprime o valor como ``R$ R$ 944.167,78`` (R$ duplicado
    no template), então a regex aceita um ou dois símbolos.
    """
    pares = re.findall(
        r"(\d{1,2})\s+de\s+([a-zçã]+)\s+de\s+(\d{4}).{0,80}?Lance\s+M[íi]nimo\s*-\s*(?:R\$\s*){1,2}([\d.,]+)",
        texto,
        re.I,
    )
    hoje = date.today()
    futuro, ultimo = None, None
    for dia, mes, ano, valor in pares:
        try:
            data = date(int(ano), MESES[mes.lower().replace("ç", "c")], int(dia))
        except (KeyError, ValueError):
            continue
        ultimo = valor
        if data >= hoje and futuro is None:
            futuro = valor
    return preco_br(
        futuro
        or ultimo
        or primeiro(r"Lance\s+inicial:?[\s-]*R\$\s*([\d.,]+)", texto)
        or primeiro(r"Lance\s+M[íi]nimo\s*-\s*(?:R\$\s*){1,2}([\d.,]+)", texto)
    )


def _lote_frazao(html: str, url: str) -> Lote | None:
    texto = texto_da_pagina(html)
    codigo = (
        primeiro(r"C[ÓO]DIGO\s+INTERNO\s+DO\s+IM[ÓO]VEL:?\s*(\d{5,9})", texto)
        or primeiro(r"C[óo]digo\s+do\s+im[óo]vel:?\s*(\d{5,9})", texto)
    )
    if not codigo:
        return None
    og_titulo = meta(html, "og:title") or titulo(html).split("|")[0]
    casamento = re.search(r",\s*([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s'-]*?)\s+([A-Z]{2})\s*$", og_titulo)
    cidade = casamento.group(1).strip() if casamento else ""
    uf = casamento.group(2) if casamento else ""
    tipo = primeiro(r"^\s*([A-Za-zÀ-ÿ]+)", og_titulo)
    return Lote(
        codigo=codigo,
        preco=_preco_frazao(texto),
        cidade=cidade,
        uf=uf,
        tipo=tipo,
        descricao=meta(html, "og:description") or texto[:400],
        imagem=meta(html, "og:image"),
        url=url,
        leiloeiro="Frazão Leilões",
    )


# ---------------------------------------------------------------------------
# Mega
# ---------------------------------------------------------------------------

VITRINES_MEGA = (
    "https://www.megaleiloes.com.br/vendedores/itau",
    "https://www.megaleiloes.com.br/vendedores/itau-af",
)


def _lista_mega() -> list[str]:
    """Itens das vitrines ``itau`` e ``itau-af`` do Mega (a af tem itens próprios)."""
    urls: list[str] = []
    for base in VITRINES_MEGA:
        pagina = 1
        total_paginas = 1
        while pagina <= total_paginas:
            html = get(f"{base}?page=1&pagina={pagina}")
            achados = re.findall(
                r'href="(https://www\.megaleiloes\.com\.br/imoveis/[^"]+?)(?:\?[^"]*)?"',
                html,
            )
            # só páginas de imóvel: /imoveis/{categoria}/{uf}/{cidade}/{slug}
            achados = [u for u in achados if _eh_pagina_de_imovel(u)]
            urls.extend(achados)
            m = re.search(r"Página\s*\d+\s+de\s*(\d+)", texto_da_pagina(html))
            if m:
                total_paginas = int(m.group(1))
            if pagina >= 20:
                break
            pagina += 1
            time.sleep(0.4)
    return _unicos(urls)


def _eh_pagina_de_imovel(url: str) -> bool:
    partes = [p for p in url.split("?")[0].split("/") if p]
    try:
        inicio = partes.index("imoveis")
    except ValueError:
        return False
    # categoria, uf, cidade e slug
    return len(partes) - inicio - 1 >= 4


_CATEGORIA_MEGA = {
    "casas": "casa",
    "apartamentos": "apartamento",
    "terrenos-e-lotes": "terreno",
    "imoveis-rurais": "rural",
    "imoveis-comerciais": "comercial",
    "salas": "sala",
    "lojas": "loja",
    "galpoes": "galpao",
}


def _lote_mega(html: str, url: str) -> Lote | None:
    texto = texto_da_pagina(html)
    # O item principal é o primeiro "Código do imóvel" do texto. A página
    # também lista outros lotes ("LOTE47 ... Lance mínimo ..."), então priorizar
    # "Lance mínimo" pega o código errado (aconteceu em113 de186 páginas).
    casamento = re.search(r"C[óo]digo\s+do\s+im[óo]vel\s*:?\s*(\d{5,9})", texto, re.I)
    if not casamento:
        return None
    codigo = casamento.group(1)
    # preço da mesma linha, logo antes do código
    janela = texto[max(0, casamento.start() - 140): casamento.start()]
    m_preco = re.search(r"R\$\s*([\d.,]+)", janela)
    preco = m_preco.group(1) if m_preco else primeiro(r"Lance\s+(?:m[íi]nimo|Inicial)\s*R\$\s*([\d.,]+)", texto)
    # /imoveis/{categoria}/{uf}/{cidade}/{slug}
    partes = [p for p in url.split("?")[0].split("/") if p]
    try:
        inicio = partes.index("imoveis")
        categoria, uf, cidade = partes[inicio + 1], partes[inicio + 2], partes[inicio + 3]
    except (ValueError, IndexError):
        categoria = uf = cidade = ""
    cidade = cidade.replace("-", " ").title()
    tipo = _CATEGORIA_MEGA.get(categoria, "")
    og_titulo = meta(html, "og:title") or titulo(html).split("|")[0]
    return Lote(
        codigo=codigo,
        preco=preco_br(preco),
        cidade=cidade,
        uf=uf.upper(),
        tipo=tipo,
        descricao=og_titulo,
        imagem=meta(html, "og:image"),
        url=url,
        leiloeiro="Mega Leilões",
    )


def _unicos(urls) -> list[str]:
    vistos: set[str] = set()
    saida: list[str] = []
    for url in urls:
        if url not in vistos:
            vistos.add(url)
            saida.append(url)
    return saida


SITES = (
    ("biasi", _lista_biasi, _lote_biasi),
    ("frazao", _lista_frazao, _lote_frazao),
    ("mega", _lista_mega, _lote_mega),
)


def coletar_leiloes(max_lotes: int = 0, pausa: float = 0.25) -> dict[str, Lote]:
    """Todos os lotes do Itaú nos três sites, indexados pelo código do Itaú."""
    lotes: dict[str, Lote] = {}
    for nome, lista, extrai in SITES:
        try:
            urls = lista()
        except Exception as exc:  # noqa: BLE001 - um site fora não derruba os outros
            logging.warning("leilões Itaú (%s): lista falhou: %s", nome, exc)
            continue
        if max_lotes:
            urls = urls[:max_lotes]
        logging.info("leilões Itaú (%s): %s lotes na lista", nome, len(urls))
        falhas = 0
        for indice, url in enumerate(urls, 1):
            try:
                html = get(url)
                lote = extrai(html, url)
            except Exception as exc:  # noqa: BLE001
                falhas += 1
                lote = None
                if falhas <= 3:
                    logging.warning("leilões Itaú (%s): lote falhou: %s", nome, exc)
            if lote and lote.codigo:
                lotes.setdefault(lote.codigo, lote)
            if indice % 30 == 0:
                logging.info("leilões Itaú (%s): %s/%s lotes lidos", nome, indice, len(urls))
            time.sleep(pausa)
        logging.info("leilões Itaú (%s): %s lotes com código", nome, sum(1 for l in lotes.values() if l.leiloeiro == _nome_de(nome)))
    return lotes


def _nome_de(slug: str) -> str:
    return {"biasi": "Biasi Leilões", "frazao": "Frazão Leilões", "mega": "Mega Leilões"}.get(slug, slug)


# ---------------------------------------------------------------------------
# Junção com a lista do Itaú
# ---------------------------------------------------------------------------

CAMPOS_ITAU = [
    "Nº do imóvel", "UF", "Cidade", "Bairro", "Endereço", "Preço",
    "Valor de avaliação", "Desconto", "Financiamento", "Descrição",
    "Modalidade de venda", "Link de acesso", "Imagem",
]


def _limpa_endereco(endereco: str, cidade: str, uf: str) -> str:
    """Tira o sufixo `", Cidade/UF"` que o Biasi acrescenta ao endereço."""
    texto = limpar(endereco)
    sufixo = f", {cidade}/{uf}"
    if cidade and uf and texto.endswith(sufixo):
        return texto[: -len(sufixo)].strip(" ,")
    return texto


def _local_de_texto(lote: Lote) -> tuple[str, str]:
    """Último recurso: acha ``Cidade/UF`` no texto do lote.

    Nem todo título traz o UF no fim; o corpo da página costuma ter
    ``GOIÂNIA/GO`` ou ``EUNÁPOLIS/BA``.
    """
    texto = " ".join(
        parte for parte in (lote.descricao, lote.endereco, lote.cidade, lote.bairro) if parte
    )
    casamento = re.search(r"([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s.-]*?)\s*/\s*([A-Z]{2})\b", texto)
    if not casamento:
        return "", ""
    return limpar(casamento.group(1)), casamento.group(2)


def _row_do_lote(lote: Lote) -> dict:
    """Linha de CSV no formato do Itaú para um imóvel que só existe no leiloeiro."""
    partes = []
    if lote.tipo and lote.cidade:
        partes.append(f"{lote.tipo} em {lote.cidade}/{lote.uf}.")
    if lote.descricao:
        descricao = lote.descricao.strip().rstrip(".")
        if descricao and descricao not in (partes[0] if partes else ""):
            partes.append(descricao + ".")
    return {
        "Nº do imóvel": lote.codigo,
        "UF": (lote.uf or "").upper(),
        "Cidade": lote.cidade,
        "Bairro": lote.bairro,
        "Endereço": _limpa_endereco(lote.endereco, lote.cidade, lote.uf),
        "Preço": lote.preco.replace("R$", "").strip(),
        "Valor de avaliação": "",
        "Desconto": "",
        "Financiamento": "",
        "Descrição": " ".join(partes),
        "Modalidade de venda": "Leilão",
        # Sem página no Itaú ("Não foi possível detalhar o ativo"), o card vai
        # direto para o lote do leiloeiro.
        "Link de acesso": lote.url,
        "Imagem": lote.imagem,
    }


def mesclar_leiloes(rows: list[dict], max_lotes: int = 0) -> list[dict]:
    """Junta os leilões dos três sites à lista do Itaú, sem duplicar.

    * código já conhecido → preenche o preço (a lista do Itaú vem0,00);
    * código só no leiloeiro → vira imóvel novo, com link para o lote.
    """
    if os.environ.get("ITAU_LEILOES", "1") == "0":
        logging.info("Leilões do Itaú: desativados por ITAU_LEILOES=0")
        return rows
    lotes = coletar_leiloes(max_lotes=max_lotes)
    if not lotes:
        logging.warning("Leilões do Itaú: nenhum lote coletado; lista mantida como está")
        return rows

    por_codigo = {limpar(r.get("Nº do imóvel")): r for r in rows}
    preenchidos = 0
    novos = []
    descartados = 0
    for codigo in sorted(lotes):
        lote = lotes[codigo]
        row = por_codigo.get(codigo)
        if row is not None:
            preco_atual = limpar(row.get("Preço"))
            if preco_atual in ("", "0,00") and lote.preco:
                row["Preço"] = lote.preco.replace("R$", "").strip()
                preenchidos += 1
            continue
        linha = _row_do_lote(lote)
        # Sem UF/cidade o item reprova na validação e derruba a fonte inteira.
        if not limpar(linha["UF"]) or not limpar(linha["Cidade"]):
            cidade, uf = _local_de_texto(lote)
            if uf:
                linha["UF"] = uf
                if not limpar(linha["Cidade"]):
                    linha["Cidade"] = cidade
        if not limpar(linha["UF"]) or not limpar(linha["Cidade"]):
            descartados += 1
            continue
        novos.append(linha)
    if descartados:
        logging.warning(
            "Leilões do Itaú: %s imóveis descartados por não ter UF/cidade", descartados
        )
    logging.info(
        "Leilões do Itaú: %s lotes, %s preenchidos, %s imóveis novos",
        len(lotes), preenchidos, len(novos),
    )
    return rows + novos
