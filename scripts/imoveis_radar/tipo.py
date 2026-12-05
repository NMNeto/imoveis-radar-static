"""Tipo do imóvel (apartamento, casa, terreno...) a partir do que cada fonte publica.

Caixa e Itaú: a primeira palavra da descrição é o tipo.
BB: a descrição começa com o ID; o tipo aparece em frases como
"Imóvel Urbano: Prédio Comercial", "ASSIM DESCRITO: Casa nº 84" ou
"Residência com área construída..." (que é casa).
Santander: o CSV não traz tipo; ele fica no título da página de detalhe
(``h1.details-page__title``) e precisa ser lido por ``tipo_da_pagina``.
"""
from __future__ import annotations

import re

TIPOS = (
    "apartamento|casa|terreno|lote|sobrado|sala|loja|galp[ãa]o|pr[ée]dio|gleba|"
    "ch[áa]cara|kitnet|residência|residencia"
)
_TIPO = rf"({TIPOS})"
_NORMALIZA = {
    "imóvel comercial": "comercial",
    "imovel comercial": "comercial",
    "imóvel rural": "rural",
    "imovel rural": "rural",
    "sala/escritório": "sala",
    "sala/escritorio": "sala",
    "sítio": "rural",
    "sitio": "rural",
    "lote": "terreno",
    "gleba": "terreno",
    "kitnet": "apartamento",
    "sobrado": "casa",
    "residência": "casa",
    "residencia": "casa",
}
#: Palavras que aparecem no início da descrição mas não dizem o tipo do imóvel.
_GENERICOS = {"imovel", "imóvel", "outros", "outro", "comercial", "uma", "unidade", "n", "id", "observacoes"}
_PADROES_BB = (
    rf"ASSIM\s+DESCRITO\s*:\s*(?:um\s+|uma\s+)?{_TIPO}\b",
    rf"Im[óo]vel\s+(?:urbano|rural)?\s*[:,]?\s*(?:residencial|comercial)?\s*[:,]?\s*(?:um\s+|uma\s+)?{_TIPO}\b",
    rf"^\s*(?:um\s+|uma\s+)?{_TIPO}\b",
)


def _normaliza(texto: str) -> str:
    chave = (
        texto.lower()
        .replace("ã", "a").replace("á", "a").replace("é", "e")
        .replace("ê", "e").replace("ó", "o").replace("í", "i")
    )
    return _NORMALIZA.get(texto.lower(), _NORMALIZA.get(chave, chave))


def _primeiro_tipo(texto: str) -> str | None:
    m = re.match(rf"\s*{_TIPO}\b", texto, re.I)
    return _normaliza(m.group(1)) if m else None


def _sem_genericos(tipo: str | None) -> str | None:
    return None if tipo is None or tipo in _GENERICOS else tipo


def tipo_bb(descricao: str) -> str | None:
    texto = re.sub(r"ID\s*\d+", " ", descricao or "")
    for padrao in _PADROES_BB:
        m = re.search(padrao, texto, re.I | re.M)
        if m:
            return _normaliza(re.search(_TIPO, m.group(0), re.I).group(1))
    return None


#: Categorias que não dizem o tipo (entram em branco na coluna Tipo).
_CATEGORIA_SEM_TIPO = {"", "outros", "outro", "outros tipos", "imovel", "imóvel", "n/d", "nao informado"}


def tipo_de_coluna(valor: str | None) -> str | None:
    """Tipo vindo da coluna ``Tipo`` do CSV (ex.: categoria da Vitrine Bradesco)."""
    chave = (valor or "").strip().lower()
    if chave in _CATEGORIA_SEM_TIPO:
        return None
    return _normaliza(chave)


def tipo_do_imovel(item: dict, titulo_pagina: str | None = None, tipo_csv: str | None = None) -> str | None:
    """Tipo normalizado do imóvel, ou None quando a fonte não informa."""
    fonte = item.get("fonte")
    if titulo_pagina:
        return tipo_da_pagina(titulo_pagina)
    if tipo_csv is not None:
        return tipo_de_coluna(tipo_csv)
    descricao = item.get("descricao") or ""
    if fonte in ("caixa", "itau"):
        return _sem_genericos(_primeiro_tipo(descricao))
    if fonte == "bb":
        return tipo_bb(descricao)
    return None


def tipo_da_pagina(titulo: str | None) -> str | None:
    """Tipo lido do H1 de detalhe do Santander (ex.: "Sala Comercial")."""
    if not titulo or not titulo.strip():
        return None
    texto = titulo.strip()
    if re.search(r"\bsala\s+comercial\b", texto, re.I):
        return "sala"
    m = re.match(rf"\s*{_TIPO}\b", texto, re.I)
    return _normaliza(m.group(1)) if m else texto.lower()


def carregar_titulos_santander(paths) -> dict[str, str]:
    """``{id_anuncio: titulo}`` gravado pelo coletor do Pi; vazio se ainda não existir."""
    import json
    from pathlib import Path as _Path

    caminho = _Path(paths.raw_csv("santander")).parent / "tipos_santander.json"
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {
        id_: valor["titulo"]
        for id_, valor in dados.items()
        if isinstance(valor, dict) and valor.get("titulo")
    }
