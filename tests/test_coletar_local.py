from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "coletar_local.sh"

FAKE_PY = """#!/usr/bin/env bash
echo "2026-12-01 05:40:00,000 INFO: Catálogo aberto: Encontramos ${FAKE_PORTAL} imóveis"
echo "2026-12-01 05:40:20,000 INFO: Total de imóveis no catálogo: ${FAKE_COLETADOS}"
{ printf '\\xef\\xbb\\xbfNº do imóvel;UF;Cidade\\n'; for i in $(seq 1 "$FAKE_UNICOS"); do echo "$i;GO;X"; done; } > "$SOURCE_OUTPUT_DIR/imoveis_bb_geral.csv"
"""


def _rodar(tmp_path: Path, portal: int, coletados: int, unicos: int) -> tuple[int, str, str]:
    if not shutil.which("bash"):
        pytest.skip("bash indisponível")
    repo = tmp_path / "repo"
    (repo / "data" / "raw" / "bb").mkdir(parents=True)
    (repo / "scripts").mkdir()
    atual = repo / "data" / "raw" / "bb" / "imoveis_bb_geral.csv"
    atual.write_text("\n".join(["cabecalho"] + [f"{i};GO;X" for i in range(1144)]) + "\n", encoding="utf-8")
    fake = tmp_path / "fakepy.sh"
    fake.write_text(FAKE_PY, encoding="utf-8")
    fake.chmod(0o755)
    env = {
        **os.environ,
        "REPO_DIR": str(repo),
        "PYTHON": str(fake),
        "FONTES": "bb",
        "GIT_PUSH": "0",
        "IMOVANTA_XVFB": "1",
        "FAKE_PORTAL": str(portal),
        "FAKE_COLETADOS": str(coletados),
        "FAKE_UNICOS": str(unicos),
    }
    resultado = subprocess.run(
        ["bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=120
    )
    return resultado.returncode, resultado.stdout + resultado.stderr, atual.read_text(encoding="utf-8")


def test_coleta_completa_substitui_o_arquivo(tmp_path):
    codigo, saida, conteudo = _rodar(tmp_path, portal=1077, coletados=1074, unicos=916)
    assert "portal mostrou 1077 anúncios; coletados 1074; imóveis únicos 916" in saida
    assert "anúncios repetidos do mesmo ID: 158" in saida
    assert "coleta parcial" not in saida
    assert conteudo.count("\n") == 917  # cabeçalho + 916


def test_coleta_parcial_mantem_o_arquivo_anterior(tmp_path):
    codigo, saida, conteudo = _rodar(tmp_path, portal=1305, coletados=800, unicos=600)
    assert "coleta parcial (800 de 1305 anúncios); mantendo a anterior" in saida
    assert conteudo.count("\n") == 1145  # arquivo anterior intacto


def test_coleta_que_cobre_quase_tudo_e_aceita(tmp_path):
    codigo, saida, conteudo = _rodar(tmp_path, portal=1305, coletados=1290, unicos=1000)
    assert "coleta parcial" not in saida
    assert conteudo.count("\n") == 1001
