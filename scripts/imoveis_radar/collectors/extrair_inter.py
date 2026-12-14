#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Coletor de imóveis da Vitrine Inter (inter.superbid.net).

A vitrine é uma SPA protegida pelo Cloudflare: o acesso abre um Chromium
(headful quando há display — no Pi, via Xvfb —, com espera para a
"verificação de segurança") e lê os cards já renderizados.  Cada card é um
``<a id="offer-card-{id}">`` com link, texto e preço; o wrapper
``div#offer-{id}`` traz os atributos do leilão.

A paginação seguinte é feita clicando no link da própria SPA; abrir a URL
``pageNumber=N`` direto às vezes cai no desafio (a URL fica como último
recurso).  ``IMOVEIS_INTER_HEADLESS=1`` força headless.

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
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE = "https://inter.superbid.net"
OFFER_API = "https://offer-query.superbid.net/offers/"
TAMANHO_PAGINA = 90  # os 79 imóveis cabem em uma página só
LISTA = BASE + "/stores?searchType=opened&pageNumber={}&pageSize=90&orderBy=endDate:asc"
DATE_PREFIX = os.environ.get("SOURCE_DATE_PREFIX", "")
DEFAULT_OUT = os.path.join(
    os.environ.get("SOURCE_OUTPUT_DIR", "reports"), f"{DATE_PREFIX}imoveis_inter_geral.csv"
)
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


def _user_agent(versao: str) -> str:
    """UA com a versão real do Chromium (UA fixo defasado denuncia o bot)."""
    principal = (versao or "131").split(".")[0]
    return (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
        f"Chrome/{principal}.0.0.0 Safari/537.36"
    )


def _headless() -> bool:
    """Headful quando existe display (Xvfb no Pi); headless no runner.

    O Cloudflare barra o headless shell e aperta o cerco no headless novo; o
    Chromium headful é o que passa de forma consistente.  Sem ``DISPLAY`` (CI)
    não há como abrir janela.  ``IMOVEIS_INTER_HEADLESS=1`` força headless.
    """
    forcado = os.environ.get("IMOVEIS_INTER_HEADLESS", "").strip().lower()
    if forcado in ("1", "true", "sim", "yes"):
        return True
    return not os.environ.get("DISPLAY")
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


def oferta_id(url: str) -> str:
    """``.../oferta/...-4500652`` → ``4500652``."""
    achado = re.search(r"-(\d+)(?:[/?#].*)?$", limpar(url))
    return achado.group(1) if achado else ""


def _texto_endereco_oferta(oferta: dict) -> str:
    """Endereço completo da oferta: template do anúncio ou descrição."""
    produto = oferta.get("product") or {}
    template = produto.get("template") or {}
    for grupo in template.get("groups") or []:
        for prop in grupo.get("properties") or []:
            titulo = limpar(prop.get("title")).lower()
            if titulo in (
                "endereço",
                "endereco",
                "endereço completo",
                "endereco completo",
            ):
                valor = limpar(prop.get("value"))
                if valor:
                    return valor

    descricoes = [produto.get("detailedDescription")]
    descricoes.append((oferta.get("offerDescription") or {}).get("offerDescription"))
    for bruto in descricoes:
        if not bruto:
            continue
        texto = BeautifulSoup(str(bruto), "html.parser").get_text(" ", strip=True)
        achado = re.search(
            r"Endere[çc]o(?:\s+Completo)?\s*[-:]?\s*(.*?)"
            r"(?=\s+Caracter[íi]sticas do Im[óo]vel|\s+Informa[çc][õo]es|\s*$)",
            texto,
            re.I,
        )
        if achado:
            return limpar(achado.group(1))
    return ""


def endereco_da_oferta(oferta: dict) -> dict:
    """Separa o endereço completo em rua, bairro, cidade, UF e CEP."""
    texto = _texto_endereco_oferta(oferta)
    if not texto:
        return {}
    texto = re.sub(r"\s+", " ", texto).strip(" .,;-")

    cep = ""
    achado = re.search(r"CEP[:\s]*([\d.-]+)", texto, re.I)
    if achado:
        digitos = re.sub(r"\D", "", achado.group(1))
        if len(digitos) >= 8:
            cep = f"{digitos[:5]}-{digitos[5:8]}"
        texto = texto[: achado.start()].strip(" .,;-")

    achado = re.match(
        r"^(.*)\s+-\s+([^,]+),\s*([^/]+)/([A-Za-z]{2})\s*$", texto
    )
    if achado:
        rua, bairro, cidade, uf = [limpar(parte) for parte in achado.groups()]
        rua = rua.strip(" ,.;-")
        bairro = bairro.strip(" ,.;-")
        cidade = cidade.strip(" ,.;-")
        uf = uf.upper()
    else:
        rua, bairro, cidade, uf = texto.strip(" ,.;-"), "", "", ""

    if not cidade or not uf:
        local = (oferta.get("product") or {}).get("location") or {}
        achado = re.match(
            r"^(.*?)\s*-\s*([A-Z]{2})$", limpar(local.get("city")), re.I
        )
        if achado:
            cidade = cidade or limpar(achado.group(1))
            uf = uf or achado.group(2).upper()

    if not rua:
        return {}
    return {
        "Endereço": rua,
        "Bairro": bairro,
        "Cidade": cidade,
        "UF": uf,
        "CEP": cep,
    }


def _buscar_ofertas(ids: list[str]) -> dict[str, dict]:
    """Consulta a API pública da Superbid em lotes (ela aceita ``id:[...]``)."""
    if not ids:
        return {}
    resultados: dict[str, dict] = {}
    cabecalhos = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    for inicio in range(0, len(ids), 50):
        lote = ids[inicio : inicio + 50]
        parametros = {
            "portalId": "[2,15]",
            "locale": "pt_BR",
            "timeZoneId": "America/Sao_Paulo",
            "filter": "id:[" + ",".join(lote) + "]",
            "pageNumber": 1,
            "pageSize": len(lote),
            "requestOrigin": "store",
        }
        for tentativa in range(1, 4):
            try:
                resposta = requests.get(
                    OFFER_API, params=parametros, headers=cabecalhos, timeout=60
                )
                if resposta.status_code in (429, 500, 502, 503, 504):
                    raise RuntimeError(f"HTTP {resposta.status_code}")
                resposta.raise_for_status()
                for oferta in resposta.json().get("offers") or []:
                    resultados[str(oferta.get("id"))] = oferta
                break
            except Exception as exc:  # noqa: BLE001
                logging.warning(
                    "Inter: falha na API de endereços (tentativa %s/3): %s",
                    tentativa,
                    exc,
                )
                if tentativa < 3:
                    time.sleep(2 * tentativa)
    return resultados


def enriquecer_com_api(linhas: list[dict]) -> list[dict]:
    """Preenche ``Endereço``/bairro/cidade/UF a partir da API de ofertas."""
    por_id = {}
    for linha in linhas:
        identificador = oferta_id(linha.get("Link de acesso", ""))
        if identificador:
            por_id[identificador] = linha
    if not por_id:
        return linhas

    ofertas = _buscar_ofertas(list(por_id))
    preenchidos = 0
    for identificador, linha in por_id.items():
        oferta = ofertas.get(identificador)
        if not oferta:
            continue
        endereco = endereco_da_oferta(oferta)
        if not endereco:
            continue
        if endereco.get("Endereço"):
            linha["Endereço"] = endereco["Endereço"]
            preenchidos += 1
        if endereco.get("Bairro"):
            linha["Bairro"] = endereco["Bairro"]
        if endereco.get("Cidade"):
            linha["Cidade"] = endereco["Cidade"]
        if endereco.get("UF"):
            linha["UF"] = endereco["UF"]
    logging.info(
        "Inter: endereço preenchido em %s/%s imóveis (API Superbid)",
        preenchidos,
        len(linhas),
    )
    return linhas


def coletar(max_paginas: int = 0) -> list[dict]:
    """Percorre as páginas da vitrine e devolve as linhas (sem duplicatas)."""
    from playwright.sync_api import sync_playwright

    linhas: dict[str, dict] = {}
    headless = _headless()
    logging.info(
        "Inter: Chromium %s",
        "headless" if headless else f"headful (display {os.environ.get('DISPLAY')})",
    )
    with sync_playwright() as p:
        # O ``headless shell`` (padrão do headless=True) é detectado pelo
        # Cloudflare; o Chromium completo em novo headless passa pelo desafio.
        navegador = p.chromium.launch(
            headless=headless,
            channel="chromium",
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
        )
        contexto = navegador.new_context(
            locale="pt-BR",
            user_agent=_user_agent(navegador.version),
            viewport={"width": 1440, "height": 1200},
        )
        pagina = contexto.new_page()
        try:
            pagina_numero = 1
            while True:
                if max_paginas and pagina_numero > max_paginas:
                    break
                if pagina_numero == 1:
                    logging.info("Inter: abrindo página 1")
                    pagina.goto(LISTA.format(1), wait_until="domcontentloaded", timeout=90000)
                    _esperar_verificacao(pagina)
                elif not _clicar_pagina(pagina, pagina_numero):
                    # Último recurso: com o Chromium completo a URL direta
                    # costuma passar (o headless shell é que era barrado).
                    logging.info(
                        "Inter: clique falhou; abrindo página %s pela URL", pagina_numero
                    )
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
    return enriquecer_com_api(list(linhas.values()))


def _clicar_pagina(pagina, numero: int) -> bool:
    """Abre a página ``numero`` pelo link da própria SPA.

    Abrir ``pageNumber=N`` direto na URL cai no desafio do Cloudflare; o clique
    na paginação navega no cliente e costuma passar.  Se o conteúdo não trocar,
    espera o desafio liberar e tenta mais uma vez.
    """
    for tentativa in range(1, 3):
        cards = pagina.locator('a[id^="offer-card-"]')
        if not cards.count():
            logging.warning("Inter: página %s sem cards antes do clique", numero)
            return False
        primeiro = cards.first.get_attribute("id")
        logging.info(
            "Inter: clicando para a página %s (tentativa %s)", numero, tentativa
        )
        link_pagina = pagina.locator("a").filter(has_text=re.compile(rf"^{numero}$"))
        if link_pagina.count():
            link_pagina.first.click()
        else:
            proximo = pagina.locator("button").filter(
                has_text=re.compile("Próximo", re.I)
            )
            if not proximo.count():
                return False
            proximo.first.click()
        try:
            pagina.wait_for_function(
                """id => {
                    const el = document.querySelector('a[id^="offer-card-"]');
                    return el && el.id !== id;
                }""",
                arg=primeiro,
                timeout=30000,
            )
            return True
        except Exception:
            logging.warning(
                "Inter: página %s não carregou (tentativa %s)", numero, tentativa
            )
            _esperar_verificacao(pagina)
    return False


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
