#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Coletor Itaú Imóveis.

O portal é uma SPA Angular protegida por Akamai.  O coletor usa o Chromium
completo do Playwright e lê os cartões renderizados.  A saída é o CSV estável
consumido pelo atualizador.
"""
from __future__ import annotations

import csv
import logging
import os
import re
import sys
import tempfile
import unicodedata
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse


BASE = "https://www.itau.com.br/imoveis-itau"
DATE_PREFIX = os.environ.get("SOURCE_DATE_PREFIX", datetime.now().strftime("%Y.%m.%d_"))
REPORTS_DIR = os.environ.get("SOURCE_OUTPUT_DIR", "reports")
ARQUIVO_CSV = os.path.join(REPORTS_DIR, f"{DATE_PREFIX}itau_imoveis_geral.csv")
UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/158.0.0.0 Safari/537.36"
)

CAMPOS = [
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
]

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")

CARD_JS = """
els => els.map(card => {
    const code = ((card.querySelector('.tag') || {}).title || '').match(/\\d+/)?.[0] || '';
    const titles = [...card.querySelectorAll('p[title]')].map(p => p.title);
    const details = [...card.querySelectorAll('.at-card-ativo-content-body-details span')]
        .map(span => span.title)
        .filter(Boolean);
    const prices = [...card.querySelectorAll('h2[title]')].map(h => h.title).filter(Boolean);
    return {
        code,
        title: titles[0] || '',
        location: titles[1] || '',
        details,
        price: prices.join(' '),
        image: (card.querySelector('img.at-img') || {}).src || '',
    };
})
"""


def limpar(texto):
    return re.sub(r"\s+", " ", str(texto or "")).strip()


def normalizar_endereco(texto):
    text = unicodedata.normalize("NFKD", str(texto or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(text.split()).upper()


def localizacao_do_endereco(address):
    """Extrai (cidade, UF) do fim do endereço completo ("..., SAO BERNARDO DO CAMPO - SP").

    Desde 02/12/2026 o portal mostra "Sob consulta" no lugar da localização do
    card, sem a UF; o endereço da página de detalhe continua trazendo "cidade - UF".
    """
    casamento = re.search(r"([^,]+?)\s*-\s*([A-Z]{2})\s*$", limpar(address))
    if not casamento:
        return None
    return casamento.group(1).strip(), casamento.group(2)


def parse_endereco_detalhe(address, cidade, uf):
    """Remove cidade/UF do endereço completo exibido na página de detalhes.

    Exemplo:
      "ESTRADA BRASILIO DE LIMA, PARQUE BOTUJURU, 1760,
       SAO BERNARDO DO CAMPO - SP"
    vira:
      "ESTRADA BRASILIO DE LIMA, PARQUE BOTUJURU, 1760"
    """
    address = limpar(address)
    if not address:
        return ""
    addr = address
    suffix = f" - {limpar(uf)}" if limpar(uf) else ""
    if suffix and normalizar_endereco(addr).endswith(normalizar_endereco(suffix)):
        addr = addr[: -len(suffix)].strip()
    parts = [part.strip() for part in addr.split(",") if part.strip()]
    if parts and cidade and normalizar_endereco(parts[-1]) == normalizar_endereco(cidade):
        parts.pop()
    return ", ".join(parts)


ENDERECO_JS = """
() => {
    const icon = document.querySelector('app-icon[icon="place_base"]');
    const p = icon?.parentElement?.querySelector('p[title]');
    return (p?.getAttribute('title') || '').trim();
}
"""


def extrair_endereco_detalhe(page, link):
    page.goto(link, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_function(
        """() => document.querySelector('app-icon[icon="place_base"]') !== null
             || document.body.innerText.includes('Não foi possível detalhar o ativo')""",
        timeout=12000,
    )
    return limpar(page.evaluate(ENDERECO_JS))


def enriquecer_enderecos(page, rows):
    if os.environ.get("ITAU_DETAIL_ADDRESSES", "1") == "0":
        return rows
    try:
        limite = int(os.environ.get("MAX_ITAU_DETAILS", "0") or 0)
    except ValueError:
        limite = 0
    alvo = rows[:limite] if limite > 0 else rows
    total = len(alvo)
    extraidos = 0
    falhas = 0
    for index, row in enumerate(alvo, 1):
        link = row.get("Link de acesso")
        if not link:
            continue
        try:
            endereco = extrair_endereco_detalhe(page, link)
            if not limpar(row.get("UF")):
                derivada = localizacao_do_endereco(endereco)
                if derivada:
                    cidade_d, uf_d = derivada
                    row["UF"] = uf_d
                    if not limpar(row.get("Cidade")) or row.get("Cidade") == "Sob consulta":
                        row["Cidade"] = cidade_d
            parsed = parse_endereco_detalhe(endereco, row.get("Cidade"), row.get("UF"))
            if parsed:
                row["Endereço"] = parsed
                extraidos += 1
        except Exception as exc:
            falhas += 1
            logging.debug(
                "Endereço não extraído para %s: %s", row.get("Nº do imóvel"), exc
            )
        if index % 25 == 0:
            logging.info("Endereços: %s/%s", index, total)
    logging.info(
        "Endereços completos: %s/%s extraídos (%s falhas)",
        extraidos,
        total,
        falhas,
    )
    return rows


def parse_card(card):
    code = limpar(card.get("code"))
    if not code:
        return None
    title = limpar(card.get("title"))
    location = limpar(card.get("location"))
    details = [limpar(value) for value in card.get("details") or [] if limpar(value)]

    cidade = location
    uf = ""
    if " - " in location:
        cidade, _, uf = location.rpartition(" - ")
        cidade, uf = cidade.strip(), uf.strip()

    tipo = title
    parts = re.split(r"\s*[–-]\s*", title, maxsplit=1)
    if len(parts) > 1:
        tipo = parts[0].strip()
    if not tipo:
        tipo = "Imóvel"

    image = limpar(card.get("image"))
    image_path = urlparse(image).path.lower()
    if not image_path.endswith((".jpg", ".jpeg", ".png", ".webp", ".gif")):
        image = ""

    descricao = f"{tipo} em {cidade}/{uf}."
    if details:
        descricao += " " + "; ".join(details) + "."
    descricao += " Valor sob consulta."

    return {
        "Nº do imóvel": code,
        "UF": uf,
        "Cidade": cidade,
        "Bairro": "",
        "Endereço": "",
        "Preço": "0,00",
        "Valor de avaliação": "",
        "Desconto": "",
        "Financiamento": "",
        "Descrição": descricao,
        "Modalidade de venda": "Leilão",
        "Link de acesso": f"{BASE}/detalhes?id={code}",
        "Imagem": image,
    }


def salvar_csv(rows):
    directory = os.path.dirname(ARQUIVO_CSV) or "."
    os.makedirs(directory, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", newline="", encoding="utf-8-sig", dir=directory, delete=False
    ) as handle:
        writer = csv.DictWriter(
            handle, fieldnames=CAMPOS, delimiter=";", extrasaction="ignore"
        )
        writer.writeheader()
        writer.writerows(rows)
        temp_name = handle.name
    os.replace(temp_name, ARQUIVO_CSV)
    try:
        os.chmod(ARQUIVO_CSV, 0o664)
    except OSError:
        pass
    logging.info("CSV salvo: %s (%s imóveis)", ARQUIVO_CSV, len(rows))


def coletar():
    max_pages = int(os.environ.get("MAX_ITAU_PAGES", "0") or 0)
    # Import tardio: testes e validadores não precisam do Playwright instalado.
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            channel="chromium",
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
        )
        context = browser.new_context(
            locale="pt-BR",
            user_agent=UA,
            viewport={"width": 1366, "height": 1200},
        )
        page = context.new_page()
        page.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
        )
        try:
            logging.info("Abrindo %s ...", BASE)
            page.goto(BASE, wait_until="domcontentloaded", timeout=90000)
            page.wait_for_selector(".at-card-ativo", timeout=60000)
            page.wait_for_timeout(2500)
            texto = page.inner_text("body")
            match = re.search(r"Item\s+\d+\s+de\s+(\d+)", texto)
            total_pages = int(match.group(1)) if match else 1
            if max_pages:
                total_pages = min(total_pages, max_pages)
            logging.info("Páginas: %s", total_pages)

            found = {}
            for page_index in range(1, total_pages + 1):
                cards = page.eval_on_selector_all(".at-card-ativo", CARD_JS)
                for card in cards:
                    item = parse_card(card)
                    if item:
                        found[item["Nº do imóvel"]] = item
                logging.info(
                    "Página %s/%s: %s cards; total %s",
                    page_index,
                    total_pages,
                    len(cards),
                    len(found),
                )
                if page_index >= total_pages:
                    break
                codes = [
                    (card.get("code") or "")
                    for card in cards
                    if card.get("code")
                ]
                page.locator('button[aria-label="próximo item"]').click()
                try:
                    page.wait_for_function(
                        """codes => {
                            const current = [...document.querySelectorAll('.at-card-ativo .tag')]
                                .map(el => (el.title || '').match(/\\d+/)?.[0])
                                .filter(Boolean);
                            return current.length && !codes.includes(current[0]);
                        }""",
                        arg=codes,
                        timeout=20000,
                    )
                except Exception:
                    page.wait_for_timeout(2500)
            rows = list(found.values())
            logging.info("Buscando endereços completos nos detalhes...")
            enriquecer_enderecos(page, rows)
            return rows
        finally:
            browser.close()


def _tem_localizacao(row):
    """Linha cujo detalhe abriu e trouxe UF/cidade de verdade.

    Quando o detalhe responde "Não foi possível detalhar o ativo", o coletor
    deixa ``UF`` vazio e ``Cidade = "Sob consulta"``; publicar isso reprova a
    validação da fonte inteira (``uf`` é campo obrigatório).
    """
    uf = limpar(row.get("UF"))
    cidade = limpar(row.get("Cidade"))
    return bool(uf) and bool(cidade) and cidade.lower() != "sob consulta"


def main():
    # Import tardio (com sys.path porque o coletor roda como script solto).
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from imoveis_radar.collectors.leiloes_itau import mesclar_leiloes

    os.makedirs(REPORTS_DIR, exist_ok=True)
    rows = coletar()
    if not rows:
        raise RuntimeError("nenhum imóvel do Itaú foi coletado")
    rows = mesclar_leiloes(rows)
    validas, descartadas = [], []
    for row in rows:
        (validas if _tem_localizacao(row) else descartadas).append(row)
    if descartadas:
        logging.warning(
            "Itaú: %s imóvel(is) sem UF/cidade (detalhe indisponível) descartado(s): %s",
            len(descartadas),
            ", ".join(limpar(row.get("Nº do imóvel")) for row in descartadas),
        )
    rows = validas
    salvar_csv(rows)


if __name__ == "__main__":
    main()
