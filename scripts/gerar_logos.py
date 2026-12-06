#!/usr/bin/env python3
"""Normaliza os logos dos bancos para os cards.

Cada logo vira um "chip" de tamanho fixo (64x20 CSS =128x40 px para telas
retina), com fundo branco, cantos arredondados e o desenho contido, para que
todos os bancos ocupem o mesmo espaço no card.

Uso:
    python scripts/gerar_logos.py
    python scripts/gerar_logos.py --origem /caminho/para/logos

Saída: public/static/logos/{fonte}.png
"""
from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SAIDA = ROOT / "public" / "static" / "logos"
#: arquivo de origem → id da fonte
ORIGENS = {
    "Caixa.webp": "caixa",
    "Banco do Brasil.png": "bb",
    "Santander.png": "santander",
    "Bradesco.png": "bradesco",
    "Inter.webp": "inter",
    "sicredi.webp": "sicredi",
    "unicred.png": "unicred",
    # Itaú: quando o arquivo chegar em --origem, basta adicionar aqui.
    "Itau.png": "itau",
    "Itaú.png": "itau",
}
LARGURA, ALTURA = 128, 40  # px (@2x de64x20 CSS)
RAIO = 8
PADDING = 6


def _chip(imagem: Image.Image) -> Image.Image:
    """Ajusta o logo a uma caixa branca de tamanho fixo, com cantos arredondados."""
    fundo = Image.new("RGBA", (LARGURA, ALTURA), (255, 255, 255, 255))
    logo = imagem.convert("RGBA")
    caixa_max = (LARGURA - 2 * PADDING, ALTURA - 2 * PADDING)
    logo.thumbnail(caixa_max, Image.LANCZOS)
    posicao = ((LARGURA - logo.width) // 2, (ALTURA - logo.height) // 2)
    fundo.alpha_composite(logo, posicao)

    # cantos arredondados via máscara
    mascara = Image.new("L", (LARGURA, ALTURA), 0)
    ImageDraw.Draw(mascara).rounded_rectangle((0, 0, LARGURA - 1, ALTURA - 1), radius=RAIO, fill=255)
    fundo.putalpha(mascara)
    return fundo


def gerar(origem: Path, destino: Path) -> list[str]:
    destino.mkdir(parents=True, exist_ok=True)
    gerados = []
    for arquivo, fonte in ORIGENS.items():
        origem_arquivo = origem / arquivo
        if not origem_arquivo.exists():
            continue
        imagem = Image.open(origem_arquivo)
        chip = _chip(imagem)
        alvo = destino / f"{fonte}.png"
        chip.save(alvo, format="PNG", optimize=True)
        gerados.append(f"{alvo.name} ({alvo.stat().st_size // 1024} kB, de {arquivo})")
    return gerados


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origem", type=Path, default=Path("/home/nmneto/Documentos/Logos"))
    parser.add_argument("--destino", type=Path, default=SAIDA)
    args = parser.parse_args(args=None)
    if not args.origem.exists():
        print(f"Pasta de origem inexistente: {args.origem}")
        return 1
    gerados = gerar(args.origem, args.destino)
    for linha in gerados:
        print(linha)
    print(f"{len(gerados)} logo(s) gerados em {args.destino}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
