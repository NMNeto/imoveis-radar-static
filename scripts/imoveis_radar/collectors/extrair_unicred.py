#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Coletor dos imóveis da Unicred no Leilão VIP (leilaovip.com.br).

A agenda do comitente não vem no HTML: o site carrega os eventos por AJAX
(``POST /agenda?handler=pesquisarEventos``).  Cada evento aponta para uma
página de detalhes, que também pagina os lotes por AJAX
(``POST /evento/detalhes/<codigo>?handler=pesquisar``) usando o antiforgery
token da própria página.  O coletor percorre todos os eventos do comitente
UNICRED, entra em cada lote e grava o CSV no mesmo formato das demais fontes.

O Cloudflare do portal aceita ``requests`` desde que a requisição use um
User-Agent de navegador e mantenha o cookie de canal (``__CBCanal``) obtido ao
abrir ``/agenda``.  Não é necessário Chromium.

Uso:
    python scripts/imoveis_radar/collectors/extrair_unicred.py
    python scripts/imoveis_radar/collectors/extrair_unicred.py --max-lotes 5
"""
from __future__ import annotations

import argparse
import csv
import logging
import os
import re
import sys
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE = "https://www.leilaovip.com.br"
COMITENTE_ID = os.environ.get(
    "UNICRED_COMITENTE_ID", "84d1a278-7b5a-42c9-aaf6-b19600f6a51d"
)
DATE_PREFIX = os.environ.get("SOURCE_DATE_PREFIX", "")
DEFAULT_OUT = os.path.join(
    os.environ.get("SOURCE_OUTPUT_DIR", "reports"),
    f"{DATE_PREFIX}imoveis_unicred_geral.csv",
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
    # Colunas extras, ignoradas pelo pipeline, úteis para auditoria.
    "Leilão",
    "Código do leilão",
    "Data do leilão",
    "Lote",
    "Situação",
    "Leiloeiro",
    "Matrícula",
]
#: Categoria exibida pelo portal → tipo normalizado do site.  Categorias novas
#: passam em branco para não criar opções soltas no filtro.
CATEGORIA_TIPO = {
    "apartamento": "apartamento",
    "casa": "casa",
    "terreno": "terreno",
    "sala comercial": "sala",
    "loja": "loja",
    "galpão": "galpao",
    "galpao": "galpao",
    "prédio": "predio",
    "predio": "predio",
    "prédio comercial": "predio",
    "predio comercial": "predio",
    "imóvel rural": "rural",
    "imovel rural": "rural",
    "chácara": "chacara",
    "chacara": "chacara",
}

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")


def limpar(texto) -> str:
    return re.sub(r"\s+", " ", str(texto or "")).strip()


def preco_br(texto) -> str:
    """``R$ 1.213.856,95`` → ``1.213.856,95``; vazio → ``0,00``."""
    achado = re.search(r"([\d.]+,\d{2})", str(texto or ""))
    if achado:
        return achado.group(1)
    achado = re.search(r"(\d[\d.]*)", str(texto or ""))
    return f"{achado.group(1)},00" if achado else "0,00"


def tipo_da_categoria(categoria: str) -> str:
    return CATEGORIA_TIPO.get(limpar(categoria).lower(), "")


def nova_sessao() -> requests.Session:
    sessao = requests.Session()
    sessao.headers.update(
        {
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
        }
    )
    return sessao


def _request(sessao: requests.Session, metodo: str, url: str, **kwargs) -> requests.Response:
    ultimo = None
    for tentativa in range(1, 4):
        try:
            resposta = sessao.request(metodo, url, timeout=30, **kwargs)
            if resposta.status_code in (429, 500, 502, 503, 504):
                raise RuntimeError(f"HTTP {resposta.status_code}")
            corpo = resposta.text[:5000].lower()
            if resposta.status_code == 403 or "just a moment" in corpo or "attention required" in corpo:
                raise RuntimeError("Cloudflare bloqueou a requisição")
            resposta.raise_for_status()
            return resposta
        except (requests.RequestException, RuntimeError) as exc:
            ultimo = exc
            logging.warning(
                "Unicred: falha em %s %s (tentativa %s/3): %s",
                metodo,
                url,
                tentativa,
                exc,
            )
            if tentativa < 3:
                time.sleep(2 * tentativa)
    raise RuntimeError(f"Unicred: não foi possível acessar {url}: {ultimo}")


def abrir_agenda(sessao: requests.Session) -> None:
    """Abre a agenda para receber o cookie de canal (__CBCanal)."""
    _request(
        sessao,
        "GET",
        f"{BASE}/agenda",
        params={"Filtro.ComitenteId": COMITENTE_ID},
    )


def _ajax_headers(referer: str) -> dict[str, str]:
    return {"X-Requested-With": "XMLHttpRequest", "Referer": referer}


def _texto(elemento) -> str:
    return limpar(elemento.get_text(" ")) if elemento else ""


def parse_eventos(html: str) -> list[dict]:
    """Cards de evento devolvidos por ``pesquisarEventos``."""
    soup = BeautifulSoup(html, "html.parser")
    eventos: dict[str, dict] = {}
    for card in soup.select(".card-evento"):
        link = card.select_one("a[href*='/evento/detalhes/']")
        if not link:
            continue
        href = link.get("href", "")
        url = href if href.startswith("http") else BASE + href
        imagem = card.select_one("img.card-img-top")
        eventos[url] = {
            "titulo": _texto(card.select_one(".anc-title")),
            "codigo": _texto(card.select_one(".anc-cod")),
            "url": url,
            "data": _texto(card.select_one(".anc-date")),
            "hora": _texto(card.select_one(".anc-hour")),
            "lotes_txt": _texto(card.select_one(".anc-lote")),
            "status": _texto(card.select_one(".situacao")),
            "modalidade": _texto(card.select_one(".anc-left-txt")),
            "imagem": imagem.get("src", "") if imagem else "",
        }
    return list(eventos.values())


def descobrir_eventos(sessao: requests.Session) -> list[dict]:
    """Todos os eventos do comitente, inclusive em páginas futuras do AJAX."""
    formulario = {
        "Filtro.LocalEstadoId": "",
        "Filtro.LocalCidade": "",
        "Filtro.ComitenteId": COMITENTE_ID,
        "Filtro.Segmento": "",
        "Filtro.EventoCodigo": "",
        "Filtro.CurrentPage": "1",
    }
    referer = f"{BASE}/agenda?Filtro.ComitenteId={COMITENTE_ID}"
    eventos: dict[str, dict] = {}
    for pagina in range(1, 21):
        parametros = {"handler": "pesquisarEventos"}
        if pagina > 1:
            parametros["pageNumber"] = pagina
        corpo = dict(formulario)
        corpo["Filtro.CurrentPage"] = str(pagina)
        resposta = _request(
            sessao,
            "POST",
            f"{BASE}/agenda",
            params=parametros,
            data=corpo,
            headers=_ajax_headers(referer),
        )
        novos = parse_eventos(resposta.text)
        if not novos:
            break
        antes = len(eventos)
        for evento in novos:
            eventos.setdefault(evento["url"], evento)
        if len(eventos) == antes:
            break
    return list(eventos.values())


def parse_form_evento(html: str) -> tuple[dict[str, str], str]:
    """Campos hidden e antiforgery token da página do evento."""
    soup = BeautifulSoup(html, "html.parser")
    dados: dict[str, str] = {}
    for entrada in soup.select("form#formPost input[type=hidden]"):
        nome = entrada.get("name")
        if nome:
            dados[nome] = entrada.get("value", "")
    token = dados.pop("__RequestVerificationToken", "")
    return dados, token


def parse_lotes(html: str) -> list[dict]:
    """Resumos dos lotes devolvidos por ``pesquisar``."""
    soup = BeautifulSoup(html, "html.parser")
    lotes: dict[str, dict] = {}
    for card in soup.select(".card-anuncio"):
        link = card.select_one("a[href*='/evento/anuncio/']")
        if not link:
            continue
        href = link.get("href", "")
        url = href if href.startswith("http") else BASE + href
        imagem = card.select_one("img.card-img-top")
        lotes[url] = {
            "titulo": _texto(card.select_one(".anc-title")),
            "local": _texto(card.select_one(".anc-local")).replace("Local:", "").strip(),
            "categoria": _texto(card.select_one(".anc-type")),
            "situacao": _texto(card.select_one(".anc-ocup")),
            "status": _texto(card.select_one(".situacao")),
            "valor": _texto(card.select_one(".valor-atual")),
            "data": _texto(card.select_one(".anc-date")),
            "hora": _texto(card.select_one(".anc-hour")),
            "lote": _texto(card.select_one(".anc-lote")),
            "leilao": _texto(card.select_one(".anc-lel")),
            "modalidade": _texto(card.select_one(".anc-left-txt")),
            "url": url,
            "imagem": imagem.get("src", "") if imagem else "",
        }
    return list(lotes.values())


def _documentos(soup: BeautifulSoup) -> dict[str, str]:
    documentos = {}
    for link in soup.select("a.an-document"):
        documentos[limpar(link.get_text(" "))] = link.get("href", "")
    return documentos


def parse_detalhe(html: str, url: str) -> dict:
    """Dados completos de um anúncio de lote."""
    soup = BeautifulSoup(html, "html.parser")
    texto = soup.get_text("\n")
    linhas = [limpar(linha) for linha in texto.splitlines() if limpar(linha)]
    bruto = " \n ".join(linhas)

    def entre(inicio: str, fim: str) -> str:
        achado = re.search(re.escape(inicio) + r"(.*?)" + re.escape(fim), bruto, re.S)
        return limpar(achado.group(1)) if achado else ""

    # Bloco "Descrição" em formato de tabela: Lote, Categoria, Situação, Data...
    itens: dict[str, str] = {}
    bloco = soup.select_one(".an-desc")
    if bloco:
        atual = None
        for span in bloco.select(".an-descitm, .an-descitm-fll"):
            classes = span.get("class", [])
            if "an-descitm" in classes:
                atual = limpar(span.get_text(" "))
            elif "an-descitm-fll" in classes and atual:
                itens.setdefault(atual, limpar(span.get_text(" ")))
                atual = None

    endereco = _texto(soup.select_one(".an-end")).replace("Endereço:", "").strip()
    cidade = estado = cep = ""
    if soup.select_one(".an-cty"):
        local = limpar(soup.select_one(".an-cty").get_text(" "))
        achado = re.search(r"Cidade:\s*(.*?)\s*Estado:", local)
        cidade = achado.group(1) if achado else ""
        achado = re.search(r"Estado:\s*([A-Z]{2})", local)
        estado = achado.group(1) if achado else ""
        achado = re.search(r"CEP:\s*([\d-]+)", local)
        cep = achado.group(1) if achado else ""
    leiloeiro = _texto(soup.select_one(".an-lei")).replace("Leiloeiro:", "").strip()
    observacao = _texto(soup.select_one(".an-obs"))

    titulo = ""
    achado = re.search(r"LOTE\s+\d+:\s*\n\s*([^\n]+)", bruto)
    if achado:
        titulo = limpar(achado.group(1))

    area_m2 = None
    area_ha = None
    achado = re.search(r"([\d.]+,\d+)\s*(m²|ha)\b", titulo)
    if achado:
        valor_area = float(achado.group(1).replace(".", "").replace(",", "."))
        if achado.group(2) == "ha":
            area_ha = valor_area
            area_m2 = valor_area * 10000
        else:
            area_m2 = valor_area
    partes_titulo = re.split(r"\s*-\s*", titulo, maxsplit=1)
    bairro = partes_titulo[1].strip() if len(partes_titulo) > 1 else ""

    achado = re.search(r"Código:\s*(\d+)", bruto)
    codigo = achado.group(1) if achado else ""
    achado = re.search(r"Tipo de Leilão:\s*\n?\s*([^\n]+)", bruto)
    tipo_leilao = limpar(achado.group(1)) if achado else ""
    achado = re.search(r"Status:\s*\n?\s*([^\n]+)", bruto)
    status = limpar(achado.group(1)) if achado else ""
    achado = re.search(r"Incremento:\s*\n?\s*(R\$[\s\d.]*,\d{2})", bruto)
    incremento = limpar(achado.group(1)) if achado else ""
    achado = re.search(r"Lance Inicial:\s*R\$\s*([\d.]*,\d{2})", bruto)
    lance = preco_br(achado.group(1)) if achado else "0,00"
    if lance == "0,00":
        lance = preco_br(itens.get("Lance Inicial"))

    documentos = _documentos(soup)
    imagem = ""
    for tag in soup.select("img[src*='uploads/']"):
        src = tag.get("src", "")
        if "produto-sem-imagem" in src:
            continue
        if re.search(r"\.(?:png|jpe?g|webp)(?:\?|$)", src, re.I):
            imagem = src
            break

    latitude = longitude = None
    mapa = soup.select_one("a.an-map")
    if mapa and mapa.get("href"):
        achado = re.search(r"@(-?\d+\.\d+),(-?\d+\.\d+)", mapa["href"])
        if achado:
            latitude, longitude = float(achado.group(1)), float(achado.group(2))

    return {
        "url": url,
        "titulo": titulo,
        "lote": itens.get("Lote", ""),
        "categoria": itens.get("Categoria", ""),
        "situacao": itens.get("Situação", ""),
        "data": itens.get("Data", ""),
        "tipo_leilao": tipo_leilao,
        "codigo": codigo,
        "status": status,
        "incremento": incremento,
        "lance_inicial": lance,
        "endereco": endereco,
        "cidade": cidade,
        "estado": estado,
        "cep": cep,
        "bairro": bairro,
        "area_m2": area_m2,
        "area_ha": area_ha,
        "leiloeiro": leiloeiro,
        "observacao": observacao,
        "edital": documentos.get("Edital", ""),
        "matricula": documentos.get("Matrícula", ""),
        "imagem": imagem,
        "lat": latitude,
        "lng": longitude,
    }


def listar_lotes(sessao: requests.Session, evento: dict) -> list[dict]:
    """Pagina o handler ``pesquisar`` e devolve todos os resumos do evento."""
    resposta = _request(sessao, "GET", evento["url"])
    dados, token = parse_form_evento(resposta.text)
    if not token:
        raise RuntimeError(f"Unicred: token antiforgery ausente em {evento['url']}")
    if "Evento.Id" not in dados:
        raise RuntimeError(f"Unicred: Evento.Id ausente em {evento['url']}")
    dados["Filtro.EventoId"] = evento.get("id") or dados.get("Filtro.EventoId", "")
    if not dados.get("Filtro.EventoId"):
        dados["Filtro.EventoId"] = dados["Evento.Id"]

    lotes: dict[str, dict] = {}
    for pagina in range(1, 101):
        parametros = {"handler": "pesquisar"}
        if pagina > 1:
            parametros["pageNumber"] = pagina
        corpo = dict(dados)
        corpo["Filtro.CurrentPage"] = str(pagina)
        corpo["Anuncios.CurrentPage"] = str(pagina)
        corpo["__RequestVerificationToken"] = token
        resposta = _request(
            sessao,
            "POST",
            evento["url"],
            params=parametros,
            data=corpo,
            headers=_ajax_headers(evento["url"]),
        )
        novos = parse_lotes(resposta.text)
        if not novos:
            break
        antes = len(lotes)
        for lote in novos:
            lotes.setdefault(lote["url"], lote)
        if len(lotes) == antes:
            break
        time.sleep(0.2)
    return list(lotes.values())


def linha_de_imovel(detalhe: dict, resumo: dict | None, evento: dict) -> dict:
    """Converte os dados do lote na linha de CSV do pipeline."""
    codigo = limpar(detalhe.get("codigo"))
    if not codigo:
        codigo = limpar(detalhe.get("url", "").rstrip("/").rsplit("-", 1)[-1])
    uf = limpar(detalhe.get("estado"))
    cidade = limpar(detalhe.get("cidade"))
    if not codigo or not uf or not cidade:
        return {}

    resumo = resumo or {}
    observacao = limpar(detalhe.get("observacao"))
    codigo_evento = re.sub(r"^C[óo]d\.?\s*", "", limpar(evento.get("codigo", "")))
    data_leilao = limpar(
        detalhe.get("data")
        or " ".join(filter(None, [evento.get("data", ""), evento.get("hora", "")]))
    )
    partes = [
        f"{evento.get('titulo')} (cód. {codigo_evento}).".strip()
        if evento.get("titulo")
        else f"Leilão {codigo_evento}.".strip(),
        f"Lote {detalhe.get('lote') or resumo.get('lote', '')}.".strip(),
        f"Data do leilão: {data_leilao}." if data_leilao else "",
        f"Situação: {detalhe.get('situacao')}." if detalhe.get("situacao") else "",
        f"Tipo de leilão: {detalhe.get('tipo_leilao')}." if detalhe.get("tipo_leilao") else "",
        f"Matrícula: {detalhe.get('matricula')}." if detalhe.get("matricula") else "",
    ]
    descricao = limpar(" ".join(parte for parte in partes if parte) + " " + observacao)
    financiamento = "Sim" if re.search(r"financiamento", observacao, re.I) else ""
    imagem = detalhe.get("imagem") or resumo.get("imagem", "")
    if "produto-sem-imagem" in imagem:
        imagem = ""

    return {
        "Nº do imóvel": codigo,
        "UF": uf,
        "Cidade": cidade,
        "Bairro": limpar(detalhe.get("bairro")),
        "Endereço": limpar(detalhe.get("endereco")),
        "Preço": preco_br(detalhe.get("lance_inicial") or resumo.get("valor")),
        "Valor de avaliação": "",
        "Desconto": "",
        "Financiamento": financiamento,
        "Descrição": descricao,
        "Modalidade de venda": "Leilão",
        "Link de acesso": detalhe.get("url", ""),
        "Imagem": imagem,
        "Tipo": tipo_da_categoria(detalhe.get("categoria") or resumo.get("categoria", "")),
        "Leilão": evento.get("titulo", ""),
        "Código do leilão": codigo_evento,
        "Data do leilão": data_leilao,
        "Lote": detalhe.get("lote") or resumo.get("lote", ""),
        "Situação": detalhe.get("situacao") or resumo.get("situacao", ""),
        "Leiloeiro": detalhe.get("leiloeiro", ""),
        "Matrícula": detalhe.get("matricula", ""),
    }


def coletar(
    comitente_id: str | None = None,
    max_eventos: int = 0,
    max_lotes: int = 0,
) -> list[dict]:
    """Percorre a agenda do comitente e devolve todas as linhas (sem duplicatas)."""
    global COMITENTE_ID
    if comitente_id:
        COMITENTE_ID = comitente_id
    sessao = nova_sessao()
    abrir_agenda(sessao)
    eventos = descobrir_eventos(sessao)
    if max_eventos and max_eventos > 0:
        eventos = eventos[:max_eventos]
    if not eventos:
        raise RuntimeError("Unicred: nenhum evento encontrado na agenda")

    linhas: dict[str, dict] = {}
    for indice, evento in enumerate(eventos, start=1):
        logging.info(
            "Unicred: evento %s/%s %s (%s)",
            indice,
            len(eventos),
            evento.get("codigo"),
            evento.get("url"),
        )
        resumos = listar_lotes(sessao, evento)
        if max_lotes and max_lotes > 0:
            resumos = resumos[:max_lotes]
        logging.info("Unicred: %s lote(s) no evento %s", len(resumos), evento.get("codigo"))
        for posicao, resumo in enumerate(resumos, start=1):
            try:
                resposta = _request(sessao, "GET", resumo["url"])
                detalhe = parse_detalhe(resposta.text, resumo["url"])
                linha = linha_de_imovel(detalhe, resumo, evento)
            except Exception as exc:  # um lote com problema não derruba o evento
                logging.warning("Unicred: falha no lote %s: %s", resumo.get("url"), exc)
                continue
            if not linha:
                logging.warning(
                    "Unicred: lote sem código/UF/cidade descartado: %s", resumo.get("url")
                )
                continue
            linhas[linha["Nº do imóvel"]] = linha
            if posicao % 10 == 0:
                logging.info(
                    "Unicred: %s/%s lotes no evento %s", posicao, len(resumos), evento.get("codigo")
                )
            time.sleep(0.2)
    return list(linhas.values())


def salvar(linhas: list[dict], caminho: str) -> None:
    destino = Path(caminho)
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = destino.with_suffix(".tmp")
    with open(temporario, "w", newline="", encoding="utf-8-sig") as handle:
        escritor = csv.DictWriter(
            handle, fieldnames=COLUNAS, delimiter=";", extrasaction="ignore"
        )
        escritor.writeheader()
        escritor.writerows(linhas)
    os.replace(temporario, destino)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=DEFAULT_OUT, help="CSV dos imóveis Unicred.")
    parser.add_argument("--comitente-id", default=COMITENTE_ID)
    parser.add_argument("--max-eventos", type=int, default=0, help="0 = todos")
    parser.add_argument("--max-lotes", type=int, default=0, help="0 = todos")
    args = parser.parse_args(argv)

    try:
        linhas = coletar(
            comitente_id=args.comitente_id,
            max_eventos=args.max_eventos,
            max_lotes=args.max_lotes,
        )
    except Exception as exc:
        print(f"Unicred: {exc}", file=sys.stderr)
        return 1

    if not linhas:
        print("Unicred: nenhum imóvel coletado", file=sys.stderr)
        return 1
    salvar(linhas, args.out)
    logging.info("Unicred: %s imóveis salvos em %s", len(linhas), args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
