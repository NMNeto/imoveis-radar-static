#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Coletor de imóveis da Vitrine Bradesco (vitrinebradesco.com.br).

A vitrine expõe uma API pública em ``api.vitrinebradesco.com.br/v1/auctions``:
o catálogo de imóveis cabe em poucas páginas (hoje 12), então a coleta não
precisa de navegador.  Grava ``imoveis_bradesco_geral.csv`` no mesmo formato
das outras fontes, com a coluna extra ``Tipo`` (categoria do anúncio).

Uso:
    python scripts/imoveis_radar/collectors/extrair_bradesco.py
    python scripts/imoveis_radar/collectors/extrair_bradesco.py --max-paginas 2
"""
from __future__ import annotations

import argparse
import csv
import logging
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

API = "https://api.vitrinebradesco.com.br/v1/auctions"
SITE = "https://vitrinebradesco.com.br/auctions"
DATE_PREFIX = os.environ.get("SOURCE_DATE_PREFIX", "")
DEFAULT_OUT = os.path.join(
    os.environ.get("SOURCE_OUTPUT_DIR", "reports"), f"{DATE_PREFIX}imoveis_bradesco_geral.csv"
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
#: Categoria da Vitrine → tipo normalizado do site.  Categorias novas passam
#: em branco no ``Tipo`` em vez de virarem um valor solto no filtro.
CATEGORIA_TIPO = {
    "casa": "casa",
    "apartamento": "apartamento",
    "terreno": "terreno",
    "imóvel comercial": "comercial",
    "imóvel rural": "rural",
    "sala/escritório": "sala",
    "galpão": "galpao",
    "loja": "loja",
    "sítio": "rural",
}

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")


def get_json(url: str, tentativas: int = 3, timeout: int = 30) -> dict:
    """GET com repetição; falha depois das tentativas (o pipeline mantém o CSV anterior)."""
    ultimo = None
    for tentativa in range(1, tentativas + 1):
        try:
            requisicao = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(requisicao, timeout=timeout) as resposta:
                import json

                return json.loads(resposta.read().decode("utf-8"))
        except (urllib.error.URLError, urllib.error.HTTPError, OSError, ValueError) as exc:
            ultimo = exc
            logging.warning("Bradesco: falha em %s (tentativa %s/%s): %s", url, tentativa, tentativas, exc)
            if tentativa < tentativas:
                time.sleep(2 * tentativa)
    raise RuntimeError(f"Bradesco: API indisponível após {tentativas} tentativas: {ultimo}")


def preco_br(valor) -> str:
    """``996500`` → ``996.500,00``; vazio ou ``None`` → ``0,00`` (imóvel sem preço)."""
    texto = str(valor or "").strip()
    if not texto or texto.lower() == "none":
        return "0,00"
    try:
        numero = float(texto)
    except ValueError:
        return "0,00"
    return f"{int(numero):,}".replace(",", ".") + ",00"


def formato_data(iso: str) -> str:
    """``2026-12-08T09:00:00.000Z`` → ``08/12/2026``; vazio → ``""``."""
    texto = str(iso or "").strip()
    if not texto or texto.lower() == "none":
        return ""
    try:
        return datetime.fromisoformat(texto.replace("Z", "+00:00")).strftime("%d/%m/%Y")
    except ValueError:
        return ""


def endereco_do_name(name: str) -> str:
    """``Apartamento - Florianópolis/SC - Rua X, 10`` → ``Rua X, 10``."""
    partes = [parte.strip() for parte in (name or "").split(" - ")]
    return " - ".join(partes[2:]) if len(partes) >= 3 else ""


def tipo_da_categoria(categoria: str) -> str:
    return CATEGORIA_TIPO.get((categoria or "").strip().lower(), "")


def preco_do_item(item: dict) -> str:
    """Preço do anúncio: `price` (valor inicial) ou os campos de lance da API.

    A API devolve o valor inicial em campos diferentes conforme o anúncio;
    quando nenhum tem número, o imóvel fica com preço 0,00 (sem preço).
    """
    for campo in ("price", "min_auction_value_1", "final_auction_value"):
        valor = preco_br(item.get(campo))
        if valor != "0,00":
            return valor
    return "0,00"


def cidade_do_item(item: dict) -> str:
    """Cidade do campo `city`; se vier vazia, lê o início da descrição (``Planaltina-GO.``)."""
    cidade = str(item.get("city") or "").strip()
    if cidade:
        return cidade
    descricao = str(item.get("description") or "")
    casamento = re.match(r"^\s*([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s.-]*?)\s*-\s*([A-Z]{2})\s*[.,]", descricao)
    return casamento.group(1).strip() if casamento else ""


def linha_de_item(item: dict) -> dict:
    """Converte um item da API na linha de CSV no formato das outras fontes."""
    guid = str(item.get("guid") or "").strip()
    if not guid:
        return {}
    leiloeiro = (item.get("auctioneer") or {}).get("name") or ""
    partes = []
    descricao = str(item.get("description") or "").strip().rstrip(".")
    if descricao:
        partes.append(descricao + ".")
    data_leilao = formato_data(item.get("date_auction_1") or item.get("auction_date"))
    if data_leilao:
        partes.append(f"Data do leilão: {data_leilao}.")
    data_2 = formato_data(item.get("date_auction_2"))
    if data_2:
        partes.append(f"Segundo leilão: {data_2}.")
    if leiloeiro:
        partes.append(f"Leiloeiro: {leiloeiro}.")
    subtipo = str(item.get("realstate_auction_type") or "").strip()
    if subtipo and subtipo.lower() != "none":
        partes.append(f"Tipo de leilão: {subtipo.replace('-', ' ')}.")
    imagens = item.get("images") or []
    return {
        "Nº do imóvel": guid,
        "UF": str(item.get("state") or "").strip(),
        "Cidade": cidade_do_item(item),
        "Bairro": str(item.get("neighborhood") or "").strip(),
        "Endereço": endereco_do_name(item.get("name")),
        "Preço": preco_do_item(item),
        "Valor de avaliação": "",
        "Desconto": "",
        "Financiamento": "",
        "Descrição": " ".join(partes),
        "Modalidade de venda": "Leilão",
        "Link de acesso": f"{SITE}/{item.get('slug')}" if item.get("slug") else "",
        "Imagem": imagens[0] if imagens else "",
        "Tipo": tipo_da_categoria(item.get("category")),
    }


def coletar(max_paginas: int = 0) -> list[dict]:
    """Baixa todas as páginas do catálogo e devolve as linhas (sem duplicatas)."""
    pagina = 1
    total_paginas = 1
    itens: dict[str, dict] = {}
    while pagina <= total_paginas:
        dados = get_json(f"{API}?page={pagina}&type=realstate")
        try:
            total_paginas = int(dados.get("total_pages") or 1)
        except (TypeError, ValueError):
            total_paginas = 1
        for item in dados.get("data") or []:
            linha = linha_de_item(item)
            if linha:
                itens[linha["Nº do imóvel"]] = linha
        logging.info("Bradesco: página %s/%s, %s imóveis acumulados", pagina, total_paginas, len(itens))
        if max_paginas and pagina >= max_paginas:
            break
        pagina += 1
        time.sleep(0.4)
    return list(itens.values())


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
    parser.add_argument("--max-paginas", type=int, default=0, help="0 = todas as páginas")
    parser.add_argument("--out", default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    linhas = coletar(max_paginas=args.max_paginas)
    if not linhas:
        print("Bradesco: nenhum imóvel coletado", file=sys.stderr)
        return 1
    salvar(linhas, args.out)
    logging.info("Bradesco: %s imóveis salvos em %s", len(linhas), args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
