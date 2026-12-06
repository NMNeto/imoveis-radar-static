#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Coletor dos imóveis Sicredi no portal Pestana Leilões.

O portal é uma SPA protegida pelo Radware (bloqueia ``requests``/``curl`` com
uma página de CAPTCHA).  O caminho que funciona é abrir a busca em um Chromium
do Playwright e, de dentro da página já liberada, chamar a API interna:

* ``POST /search-api/lote/filtrar`` — devolve os IDs dos lotes e o filtro
  ``filtros.grupoEmpresas``, que é exatamente a lista "Empresas Vendedoras"
  exibida na barra lateral (nome, id e quantidade de lotes).
* ``POST /api/v2/lote/cards-por-ids`` — dados resumidos de cada lote.
* ``POST /api/v2/lote/por-ids`` — dados completos (endereço, observação etc.).

A lista de empresas vendedoras é lida inteira.  Depois, os grupos cujo nome
(ou cujo parceiro) contém "Sicredi" têm todos os lotes de imóveis visíveis
coletados.  O CSV final segue o mesmo esquema das demais fontes do pipeline.

Uso:
    python scripts/imoveis_radar/collectors/extrair_sicredi.py
    python scripts/imoveis_radar/collectors/extrair_sicredi.py --max-grupos 2
"""
from __future__ import annotations

import argparse
import csv
import logging
import os
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

BASE = "https://www.pestanaleiloes.com.br"
BUSCA_URL = BASE + "/procurar-bens?lotePage=1&loteQty=96&tipoBem=462"
TIPO_BEM_IMOVEIS = 462
MODALIDADE = "Leilão"
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
DATE_PREFIX = os.environ.get("SOURCE_DATE_PREFIX", "")
OUTPUT_DIR = os.environ.get("SOURCE_OUTPUT_DIR", "reports")
DEFAULT_OUT = os.path.join(OUTPUT_DIR, f"{DATE_PREFIX}imoveis_sicredi_geral.csv")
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
    # Colunas extras, ignoradas pelo pipeline, úteis para auditoria.
    "Empresa Vendedora",
    "Nº do lote",
    "Leilão",
    "Data do leilão",
    "Status",
    "Subtipo",
    "Origem",
    "Observação",
]
COLUNAS_GRUPOS = [
    "Grupo ID",
    "Empresa Vendedora",
    "Parceiro ID",
    "Parceiro",
    "Sicredi",
    "Imóveis no portal",
    "Lotes visíveis",
]

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")

FILTRAR_JS = """
async ({body}) => {
    const resposta = await fetch('/search-api/lote/filtrar', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(body),
    });
    return {status: resposta.status, json: await resposta.json()};
}
"""

LOTES_JS = """
async ({caminho, ids}) => {
    const resposta = await fetch(caminho, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ids}),
    });
    if (!resposta.ok) {
        return {status: resposta.status, json: []};
    }
    return {status: resposta.status, json: await resposta.json()};
}
"""

PARCEIROS_JS = """
async () => {
    const resposta = await fetch('/api/v2/parceiro');
    return await resposta.json();
}
"""


def limpar(texto) -> str:
    return re.sub(r"\s+", " ", str(texto or "")).strip()


def sem_acento(texto) -> str:
    decomposto = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in decomposto if not unicodedata.combining(c))


def preco_br(valor) -> str:
    """Número da API → ``1.234,56``; ``None`` → vazio."""
    if valor is None or valor == "":
        return ""
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return limpar(valor)
    return f"{numero:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def data_br(iso: str) -> str:
    texto = limpar(iso)
    if not texto:
        return ""
    try:
        return datetime.fromisoformat(texto.replace("Z", "+00:00")).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return texto


def tipo_do_card(card: dict) -> str:
    """O card traz a característica ``Tipo`` com nome; o detalhe não traz."""
    for bem in card.get("bens") or []:
        for caracteristica in bem.get("caracteristicas") or []:
            if limpar(caracteristica.get("nome")).lower() == "tipo":
                return limpar(caracteristica.get("valor"))
    return ""


TIPOS_CONHECIDOS = (
    "apartamento",
    "casa",
    "terreno",
    "predio",
    "sobrado",
    "sala",
    "loja",
    "galpao",
    "chacara",
    "sitio",
    "edificio",
    "kitnet",
    "cobertura",
    "fazenda",
    "lote",
    "area",
    "imovel",
    "gleba",
    "conjunto",
    "box",
    "vaga",
    "comercial",
    "rural",
)


def tipo_da_descricao(descricao: str) -> str:
    """Fallback: primeira palavra conhecida no começo da descrição."""
    texto = sem_acento(limpar(descricao)).lower()
    for palavra in TIPOS_CONHECIDOS:
        if re.match(rf"^{palavra}\b", texto):
            return palavra.capitalize()
    return ""


def cidade_uf(descricao: str, endereco: str) -> tuple[str, str]:
    """Extrai cidade/UF de ``Terreno - Osório - RS`` ou de ``Osório/RS. ...``."""
    descricao = limpar(descricao)
    # Formato mais comum: "Tipo - Cidade - UF".
    casamento = re.match(r"^.*?\s+-\s+(.+?)\s+-\s+([A-Z]{2})$", descricao)
    if casamento:
        return limpar(casamento.group(1)), casamento.group(2)
    # "Torres RS - Apartamento e Box" / "Cidade - UF".
    casamento = re.match(r"^(.+?)\s+-\s+([A-Z]{2})$", descricao)
    if casamento:
        return limpar(casamento.group(1)), casamento.group(2)
    # Endereço completo: "Osório/RS. Bairro ...".
    casamento = re.match(r"^([^./]+?)\s*/\s*([A-Z]{2})\b", limpar(endereco))
    if casamento:
        return limpar(casamento.group(1)), casamento.group(2)
    return "", ""


def bairro_do_endereco(endereco: str) -> str:
    """``Osório/RS. Bairro Aguapés. Rua ...`` → ``Aguapés``."""
    casamento = re.search(r"\bBairro\s+([^.;]+)", limpar(endereco), re.I)
    return limpar(casamento.group(1)) if casamento else ""


def endereco_do_lote(lote: dict) -> str:
    for bem in lote.get("bens") or []:
        for caracteristica in bem.get("caracteristicas") or []:
            if caracteristica.get("idTipoAtributo") == 1:
                return limpar(caracteristica.get("valor"))
    return ""


def imagem_do_lote(lote: dict) -> str:
    for bem in lote.get("bens") or []:
        principal = (bem.get("imagemPrincipal") or {}).get("media")
        if principal:
            return f"https://ged.pestanaleiloes.com.br/ged/{principal}"
        for imagem in bem.get("imagens") or []:
            media = imagem.get("media")
            if media:
                return f"https://ged.pestanaleiloes.com.br/ged/{media}"
    return ""


def link_do_lote(lote: dict) -> str:
    # O portal redireciona para a versão com slug, mas aceita a URL sem ele.
    return f"{BASE}/agenda-de-leiloes/{lote.get('leilao')}/{lote.get('id')}"


def preco_do_lote(lote: dict, card: dict) -> str:
    """Preço exibido: lance inicial e, na falta dele, o valor do 1º leilão."""
    lei = lote.get("informacoesLei9514") or card.get("informacoesLei9514") or {}
    for valor in (
        lote.get("lanceInicial"),
        lote.get("valorInicial"),
        card.get("valorInicial"),
        lei.get("valorLeilao1"),
    ):
        if valor:
            return preco_br(valor)
    return "0,00"


def linha_do_lote(lote_id: int, lote: dict, card: dict, grupo: dict) -> dict:
    """Converte um lote da API na linha de CSV no formato das demais fontes."""
    parceiro_id = (card.get("parceiro") or {}).get("id")
    if parceiro_id is None and lote.get("parceiro"):
        parceiro_id = lote["parceiro"].get("id")
    bem = (lote.get("bens") or [{}])[0]
    descricao = limpar(lote.get("descricao") or card.get("descricao"))
    endereco = endereco_do_lote(lote) or endereco_do_lote(card)
    cidade, uf = cidade_uf(descricao, endereco)
    footer = card.get("footer") or {}
    return {
        "Nº do imóvel": str(lote_id),
        "UF": uf,
        "Cidade": cidade,
        "Bairro": bairro_do_endereco(endereco),
        "Endereço": endereco,
        "Preço": preco_do_lote(lote, card),
        "Valor de avaliação": "",
        "Desconto": "",
        "Financiamento": "",
        "Descrição": descricao or limpar(bem.get("descricao")),
        "Modalidade de venda": MODALIDADE,
        "Link de acesso": link_do_lote(lote or card),
        "Imagem": imagem_do_lote(lote) or imagem_do_lote(card),
        "Tipo": tipo_do_card(card) or tipo_da_descricao(descricao),
        "Empresa Vendedora": limpar(grupo.get("nome")),
        "Nº do lote": limpar(lote.get("numero") or card.get("numero")),
        "Leilão": limpar(footer.get("nome")),
        "Data do leilão": data_br(footer.get("date")),
        "Status": limpar(lote.get("status") or card.get("status")),
        "Subtipo": limpar((bem.get("subTipoBem") or {}).get("nome")),
        "Origem": limpar(bem.get("origem")),
        "Observação": limpar(bem.get("observacao")),
    }


def _esperar_portal(pagina) -> None:
    """A primeira carga passa pelo Radware; aguarda a página real aparecer."""
    for tentativa in range(15):
        pagina.wait_for_timeout(2000)
        try:
            corpo = pagina.locator("body").inner_text()[:500].lower()
        except Exception:
            return
        if "radware captcha" not in corpo and "captcha" not in corpo:
            return
        logging.info("Sicredi: aguardando liberação do Radware (%s)", tentativa + 1)


def _filtrar(pagina, body: dict) -> dict:
    resultado = pagina.evaluate(FILTRAR_JS, {"body": body})
    if resultado.get("status") != 200:
        raise RuntimeError(f"Sicredi: /search-api/lote/filtrar respondeu {resultado.get('status')}")
    return resultado.get("json") or {}


def _lotes_por_ids(pagina, caminho: str, ids: list[int], tamanho: int = 25) -> dict[int, dict]:
    encontrados: dict[int, dict] = {}
    for inicio in range(0, len(ids), tamanho):
        bloco = ids[inicio : inicio + tamanho]
        resultado = pagina.evaluate(LOTES_JS, {"caminho": caminho, "ids": bloco})
        if resultado.get("status") != 200:
            raise RuntimeError(f"Sicredi: {caminho} respondeu {resultado.get('status')}")
        for lote in resultado.get("json") or []:
            if lote.get("id") is not None:
                encontrados[int(lote["id"])] = lote
    return encontrados


def coletar(max_grupos: int = 0) -> tuple[list[dict], list[dict]]:
    from playwright.sync_api import sync_playwright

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
            logging.info("Sicredi: abrindo %s", BUSCA_URL)
            pagina.goto(BUSCA_URL, wait_until="domcontentloaded", timeout=90000)
            _esperar_portal(pagina)

            corpo_base = {
                "kmSemInfo": False,
                "tipoBem": [TIPO_BEM_IMOVEIS],
                "lotePage": [1],
                "loteQty": [96],
            }
            inicial = _filtrar(pagina, corpo_base)
            grupos = (inicial.get("filtros") or {}).get("grupoEmpresas") or []
            if not grupos:
                raise RuntimeError("Sicredi: nenhuma Empresa Vendedora retornada")

            parceiros_api = pagina.evaluate(PARCEIROS_JS) or []
            nomes_parceiros = {
                int(parceiro["id"]): limpar(parceiro.get("nome"))
                for parceiro in parceiros_api
                if parceiro.get("id") is not None
            }

            if max_grupos:
                grupos = grupos[:max_grupos]

            # Cada grupo tem seu próprio filtro: além dos IDs, ele informa qual
            # parceiro (empresa) está por trás do grupo.
            por_grupo: list[dict] = []
            for posicao, grupo in enumerate(grupos, start=1):
                grupo_id = int(grupo["id"])
                body = dict(corpo_base)
                body["grupoEmpresa"] = [grupo_id]
                filtrado = _filtrar(pagina, body)
                ids = [int(i) for i in (filtrado.get("lotes") or [])]
                parceiro_ids = [
                    int(item["id"])
                    for item in (filtrado.get("filtros") or {}).get("parceiros") or []
                    if item.get("id") is not None
                ]
                nomes = [nomes_parceiros.get(pid, "") for pid in parceiro_ids]
                eh_sicredi = "sicredi" in sem_acento(grupo.get("nome", "")).lower() or any(
                    "sicredi" in sem_acento(nome).lower() for nome in nomes
                )
                por_grupo.append(
                    {
                        "grupo": grupo,
                        "ids": ids,
                        "parceiro_ids": parceiro_ids,
                        "parceiros": nomes,
                        "sicredi": eh_sicredi,
                    }
                )
                logging.info(
                    "Sicredi: grupo %s/%s %s — %s lotes visíveis (portal: %s)%s",
                    posicao,
                    len(grupos),
                    grupo.get("nome"),
                    len(ids),
                    grupo.get("total"),
                    " [SICREDI]" if eh_sicredi else "",
                )

            # Lotes: cards (tipo) + detalhe (endereço/observação).
            ids_sicredi: list[int] = []
            grupo_do_lote: dict[int, dict] = {}
            for item in por_grupo:
                if not item["sicredi"]:
                    continue
                for lote_id in item["ids"]:
                    if lote_id not in grupo_do_lote:
                        grupo_do_lote[lote_id] = item["grupo"]
                        ids_sicredi.append(lote_id)

            cards = _lotes_por_ids(pagina, "/api/v2/lote/cards-por-ids", ids_sicredi)
            detalhes = _lotes_por_ids(pagina, "/api/v2/lote/por-ids", ids_sicredi)

            linhas: list[dict] = []
            for lote_id in ids_sicredi:
                lote = detalhes.get(lote_id) or cards.get(lote_id) or {}
                card = cards.get(lote_id) or {}
                linhas.append(linha_do_lote(lote_id, lote, card, grupo_do_lote[lote_id]))
            linhas.sort(key=lambda linha: (linha["Empresa Vendedora"], linha["Nº do imóvel"]))

            grupos_linhas = []
            for item in por_grupo:
                grupo = item["grupo"]
                grupos_linhas.append(
                    {
                        "Grupo ID": grupo.get("id"),
                        "Empresa Vendedora": limpar(grupo.get("nome")),
                        "Parceiro ID": ", ".join(str(pid) for pid in item["parceiro_ids"]),
                        "Parceiro": " | ".join(n for n in item["parceiros"] if n),
                        "Sicredi": "Sim" if item["sicredi"] else "Não",
                        "Imóveis no portal": grupo.get("total"),
                        "Lotes visíveis": len(item["ids"]),
                    }
                )
            grupos_linhas.sort(key=lambda linha: str(linha["Empresa Vendedora"]).lower())
            return linhas, grupos_linhas
        finally:
            contexto.close()
            navegador.close()


def salvar(linhas: list[dict], caminho: str, colunas: list[str] = COLUNAS) -> None:
    destino = Path(caminho)
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = destino.with_suffix(".tmp")
    with open(temporario, "w", newline="", encoding="utf-8-sig") as handle:
        escritor = csv.DictWriter(
            handle, fieldnames=colunas, delimiter=";", extrasaction="ignore"
        )
        escritor.writeheader()
        escritor.writerows(linhas)
    os.replace(temporario, destino)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--max-grupos",
        type=int,
        default=0,
        help="Limita a leitura das Empresas Vendedoras (0 = todas).",
    )
    parser.add_argument("--out", default=DEFAULT_OUT, help="CSV dos imóveis Sicredi.")
    parser.add_argument(
        "--grupos-out",
        default="",
        help="CSV opcional com todas as Empresas Vendedoras (auditoria).",
    )
    args = parser.parse_args(argv)

    try:
        linhas, grupos = coletar(max_grupos=args.max_grupos)
    except Exception as exc:
        print(f"Sicredi: {exc}", file=sys.stderr)
        return 1

    if not grupos:
        print("Sicredi: nenhuma Empresa Vendedora coletada", file=sys.stderr)
        return 1
    if args.grupos_out:
        salvar(grupos, args.grupos_out, COLUNAS_GRUPOS)
        logging.info("Sicredi: %s Empresas Vendedoras salvas em %s", len(grupos), args.grupos_out)

    # O pipeline exige UF/Cidade em todas as linhas; descarta eventuais lotes
    # sem localização em vez de invalidar a fonte inteira.
    validas = [linha for linha in linhas if linha["UF"] and linha["Cidade"]]
    descartadas = len(linhas) - len(validas)
    if descartadas:
        logging.warning("Sicredi: %s lotes sem UF/Cidade descartados", descartadas)
    if not validas:
        print("Sicredi: nenhum imóvel Sicredi coletado", file=sys.stderr)
        return 1
    salvar(validas, args.out)
    logging.info("Sicredi: %s imóveis salvos em %s", len(validas), args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
