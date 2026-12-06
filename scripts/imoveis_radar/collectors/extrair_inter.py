#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Coletor de imóveis da Vitrine Inter (inter.superbid.net).

A vitrine é uma SPA protegida pelo Cloudflare: o acesso abre um Chromium
(headless, com espera para a "verificação de segurança") e lê os cards já
renderizados.  Cada card é um ``<a id="offer-card-{id}">`` com link, texto e
preço; o wrapper ``div#offer-{id}`` traz os atributos do leilão.

A API pública da Superbid existe, mas só devolve o catálogo inteiro (1,5 milhão
de itens) e rejeita qualquer filtro — por isso o caminho é o navegador.

Uso:
    python scripts/imoveis_radar/collectors/extrair_inter.py
    python scripts/imoveis_radar/collectors/extrair_inter.py --max-paginas 1
"""
from __future__ import annotations

import argparse
import csv
import logging
import os
import re
import sys
import tempfile
from pathlib import Path

BASE = "https://inter.superbid.net"
TAMANHO_PAGINA = 90  # os79 imóveis cabem em uma página só
LISTA = BASE + "/stores?searchType=opened&pageNumber={}&pageSize=90&orderBy=endDate:asc"
DATE_PREFIX = os.environ.get("SOURCE_DATE_PREFIX", "")
DEFAULT_OUT = os.path.join(
    os.environ.get("SOURCE_OUTPUT_DIR", "reports"), f"{DATE_PREFIX}imoveis_inter_geral.csv"
)
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
COLUNAS = [
    "Nº do imóvel",
    "UF",
    "Cidade",
    "Bairro",
    "Endereço",
    "Preço",
    "Valor de avaliação",
    "Desconto",
    "Financiamento",
    "Descrição",
    "Modalidade de venda",
    "Link de acesso",
    "Imagem",
    "Tipo",
]
#: Primeira palavra do card → tipo normalizado do site.
TIPOS = {
    "apartamento": "apartamento",
    "apto": "apartamento",
    "apart": "apartamento",
    "casa": "casa",
    "terreno": "terreno",
    "lote": "terreno",
    "sala": "sala",
    "escritorio": "sala",
    "galpao": "galpao",
    "loja": "loja",
    "fazenda": "rural",
    "predio": "predio",
    "kitnet": "apartamento",
    "cobertura": "cobertura",
    "sobrado": "casa",
    "chacara": "rural",
    "sitio": "rural",
    "edificio": "predio",
}

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")


def limpar(texto: str) -> str:
    return re.sub(r"\s+", " ", str(texto or "")).strip()


def tipo_de_texto(texto: str) -> str:
    """Primeira palavra do trecho de tipo (``Apartamento1 Vaga64m²`` → apartamento).

    Palavra que não é tipo conhecido ("Imóvel Com125 M²", "Área De420m²")
    vira vazio em vez de virar uma opção solta no filtro.
    """
    m = re.match(r"\s*([A-Za-zÀ-ÿ]+)", texto or "")
    if not m:
        return ""
    return TIPOS.get(m.group(1).lower(), "")


def preco_de_texto(texto: str) -> str:
    """Último ``R$ X`` do card (o preço da proposta)."""
    valores = re.findall(r"R\$\s*([\d.,]+)", texto or "")
    if not valores:
        return "0,00"
    valor = valores[-1]
    return valor if "," in valor else valor + ",00"


def parse_card(texto: str, href: str, imagem: str = "") -> dict | None:
    """Card da vitrine → linha de CSV no formato das demais fontes."""
    texto = limpar(texto)
    codigo = re.search(r"C[óo]d\.?\s*do\s*Produto\s*(\d+)", texto, re.I)
    if not codigo:
        return None
    resto = texto[codigo.end():]
    situacao = limpar(texto[: codigo.start()])
    # "Maria Da Graça, Rio De Janeiro/RJ" → bairro, cidade, uf
    local = re.search(
        r"([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s.'-]*?),\s*([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s.'-]*?)/\s*([A-Z]{2})\b",
        resto,
    )
    bairro = cidade = uf = ""
    if local:
        bairro, cidade, uf = limpar(local.group(1)), limpar(local.group(2)), local.group(3)
    if not cidade:
        # fallback: "Cidade - UF" (ex.: "Rio De Janeiro - RJ")
        alt = re.search(r"([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s.'-]*?)\s*-\s*([A-Z]{2})\b", resto)
        if alt:
            cidade, uf = limpar(alt.group(1)), alt.group(2)
    tipo = tipo_de_texto(resto)
    return {
        "Nº do imóvel": codigo.group(1),
        "UF": uf,
        "Cidade": cidade,
        "Bairro": bairro,
        "Endereço": "",
        "Preço": preco_de_texto(texto),
        "Valor de avaliação": "",
        "Desconto": "",
        "Financiamento": "",
        "Descrição": texto,
        # "Mercado Balcão" (disponível) e "Reservado" são situações do próprio
        # site; viram modalidade para o filtro separar as duas.
        "Modalidade de venda": situacao or "Leilão",
        "Link de acesso": url_completa(href),
        "Imagem": limpar(imagem),
        "Tipo": tipo,
    }


def url_completa(href: str) -> str:
    href = limpar(href)
    if not href:
        return ""
    return href if href.startswith("http") else BASE + href


def coletar(max_paginas: int = 0) -> list[dict]:
    """Percorre as páginas da vitrine e devolve as linhas (sem duplicatas)."""
    from playwright.sync_api import sync_playwright

    linhas: dict[str, dict] = {}
    with sync_playwright() as p:
        navegador = p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
        )
        contexto = navegador.new_context(
            locale="pt-BR",
            user_agent=USER_AGENT,
            viewport={"width": 1440, "height": 1200},
        )
        pagina = contexto.new_page()
        try:
            pagina_numero = 1
            while True:
                if max_paginas and pagina_numero > max_paginas:
                    break
                logging.info("Inter: abrindo página %s", pagina_numero)
                pagina.goto(LISTA.format(pagina_numero), wait_until="domcontentloaded", timeout=90000)
                _esperar_verificacao(pagina)
                try:
                    pagina.wait_for_selector('a[id^="offer-card-"]', timeout=60000)
                except Exception:
                    logging.warning("Inter: nenhum card na página %s", pagina_numero)
                    break
                cards = pagina.locator('a[id^="offer-card-"]')
                total = cards.count()
                novos = 0
                for indice in range(total):
                    card = cards.nth(indice)
                    # As fotos do imóvel são as primeiras ``img`` do card, no CDN
                    # ``ms.sbwebservices.net``; os ícones ficam em
                    # ``inter.superbid.net/static``.  Remover a querystring traz
                    # a foto em resolução maior.
                    imagem = ""
                    try:
                        fotos = card.locator('img[src*="sbwebservices.net/photos"]')
                        if fotos.count():
                            imagem = (fotos.first.get_attribute("src") or "").split("?")[0]
                    except Exception:
                        imagem = ""
                    linha = parse_card(
                        card.inner_text(), card.get_attribute("href") or "", imagem
                    )
                    if not linha:
                        continue
                    chave = linha["Nº do imóvel"]
                    if chave not in linhas:
                        novos += 1
                    linhas[chave] = linha
                logging.info("Inter: página %s com %s cards (%s novos)", pagina_numero, total, novos)
                # última página quando veio menos que o limite; evita abrir uma
                # página extra que cai na verificação de segurança sem precisar.
                if total == 0 or novos == 0 or total < TAMANHO_PAGINA:
                    break
                pagina_numero += 1
        finally:
            contexto.close()
            navegador.close()
    return list(linhas.values())


def _esperar_verificacao(pagina) -> None:
    """Espera o desafio do Cloudflare liberar (aparece como página de aviso)."""
    for tentativa in range(12):
        pagina.wait_for_timeout(5000)
        try:
            corpo = pagina.locator("body").inner_text()[:300].lower()
        except Exception:
            return
        if "verificação de segurança" not in corpo and "just a moment" not in corpo:
            return
        logging.info("Inter: esperando a verificação de segurança (%s)", tentativa + 1)
    logging.warning("Inter: verificação de segurança não liberou; seguindo assim mesmo")


def salvar(linhas: list[dict], caminho: str) -> None:
    destino = Path(caminho)
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = destino.with_suffix(".tmp")
    with open(temporario, "w", newline="", encoding="utf-8-sig") as handle:
        escritor = csv.DictWriter(handle, fieldnames=COLUNAS, delimiter=";", extrasaction="ignore")
        escritor.writeheader()
        escritor.writerows(linhas)
    os.replace(temporario, destino)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-paginas", type=int, default=0, help="0 = todas")
    parser.add_argument("--out", default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    linhas = coletar(max_paginas=args.max_paginas)
    if not linhas:
        print("Inter: nenhum imóvel coletado", file=sys.stderr)
        return 1
    salvar(linhas, args.out)
    logging.info("Inter: %s imóveis salvos em %s", len(linhas), args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
