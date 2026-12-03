#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lê o tipo do imóvel (H1 da página de detalhe) para os anúncios do Santander.

O CSV do Santander não traz o tipo, e as páginas de detalhe respondem 403 a
IPs de datacenter.  Este coletor roda no Raspberry Pi (IP residencial, Chromium
headful sob Xvfb) e grava ``data/raw/santander/tipos_santander.json``:

    {"7993": {"titulo": "Sala Comercial", "verificado_em": "2026-12-04T..."}}

Só visita anúncios sem título gravado; ``--max`` limita cada execução.
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import random
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from bs4 import BeautifulSoup

TITULO_SELECTOR = "h1.details-page__title"
ID_RE = re.compile(r"/details/(\d+)")
ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CSV = ROOT / "data" / "raw" / "santander" / "santander_imoveis_geral.csv"
DEFAULT_OUT = ROOT / "data" / "raw" / "santander" / "tipos_santander.json"
PERFIL = Path(os.environ.get("SANTANDER_PROFILE_DIR", Path.home() / ".cache" / "imovanta-chrome-santander"))

logger = logging.getLogger(__name__)


def id_do_link(url: str) -> str:
    m = ID_RE.search(url or "")
    return m.group(1) if m else ""


def titulo_do_html(html: str) -> str | None:
    """Texto do H1 de detalhe, ou None se a página não tiver o título."""
    soup = BeautifulSoup(html or "", "html.parser")
    tag = soup.select_one(TITULO_SELECTOR)
    if not tag:
        return None
    texto = " ".join(tag.get_text(" ", strip=True).split())
    return texto or None


def anuncios(csv_path: Path) -> dict[str, str]:
    """``{id: url}`` de todos os anúncios do CSV do Santander."""
    with open(csv_path, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle, delimiter=";"))
    saida: dict[str, str] = {}
    for row in rows:
        url = (row.get("Link de acesso") or "").strip()
        id_ = id_do_link(url)
        if id_:
            saida[id_] = url
    return saida


def carregar(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def salvar(path: Path, dados: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporario = path.with_suffix(".tmp")
    temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(temporario, path)


def pendentes(todos: dict[str, str], ja_lidos: dict, limite: int) -> list[tuple[str, str]]:
    faltam = [(id_, url) for id_, url in todos.items() if not (ja_lidos.get(id_) or {}).get("titulo")]
    random.shuffle(faltam)
    return faltam[:limite]


def executar(csv_path: Path, out_path: Path, limite: int, espera: float) -> dict:
    from playwright.sync_api import sync_playwright

    todos = anuncios(csv_path)
    dados = carregar(out_path)
    fila = pendentes(todos, dados, limite)
    logger.info("Santander: %s anúncios, %s sem título; visitando %s", len(todos), len(todos) - len(dados), len(fila))
    lidos = erros = 0
    if not fila:
        return {"lidos": 0, "erros": 0, "pendentes": 0}
    PERFIL.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(PERFIL), headless=False, locale="pt-BR",
            args=["--disable-blink-features=AutomationControlled"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        for indice, (id_, url) in enumerate(fila, 1):
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                try:
                    page.wait_for_selector(TITULO_SELECTOR, timeout=20000)
                except Exception:
                    pass
                titulo = titulo_do_html(page.content())
                dados[id_] = {"titulo": titulo, "verificado_em": datetime.now().isoformat(timespec="seconds")}
                if titulo:
                    lidos += 1
                else:
                    erros += 1
                    logger.warning("Santander %s sem título (página pode estar bloqueada)", id_)
            except Exception as exc:  # noqa: BLE001 - segue com os próximos
                erros += 1
                logger.warning("Santander %s falhou: %s", id_, exc)
            if indice % 25 == 0:
                salvar(out_path, dados)
            time.sleep(espera * random.uniform(0.7, 1.4))
        ctx.close()
    salvar(out_path, dados)
    return {"lidos": lidos, "erros": erros, "pendentes": len(todos) - sum(1 for v in dados.values() if v.get("titulo"))}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--max", type=int, default=400, help="anúncios por execução")
    parser.add_argument("--espera", type=float, default=4.0, help="segundos entre páginas (base)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not args.csv.exists():
        print(f"CSV ausente: {args.csv}", file=sys.stderr)
        return 1
    resumo = executar(args.csv, args.out, args.max, args.espera)
    logger.info("Santander tipos: %s lidos, %s erros, %s ainda pendentes", resumo["lidos"], resumo["erros"], resumo["pendentes"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
