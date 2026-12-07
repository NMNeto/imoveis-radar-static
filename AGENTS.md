# Visão Geral e Stack

- Site estático (HTML/CSS/JS puro) + pipeline Python >=3.11 que gera JSON.
- Cloudflare Pages: sem build, output `public/`; atualização via GitHub Actions.
- Dados de 8 fontes de imóveis/leilões; mapa Leaflet self-hosted.

# Comandos

- Setup: `make instalar-dev` (cria `.venv` com runtime + pytest).
- Atualizar dados: `make dados` | sem rede: `make dados-offline`.
- Dry-run: `make simular`.
- Testes: `make testes` (= `.venv/bin/python -m pytest -q`).
- Validar JSONs publicados: `make validar`.
- Preview: `make servir` → http://127.0.0.1:8080.
- Lint: sem linter configurado; use `make testes`, `make validar`, `scripts/verificar_seo.py`, `scripts/verificar_redirect.py`.
- Deploy: push na branch principal → Cloudflare Pages (build nenhum, `public/`).
- Limpar logs: `make limpar-logs`.

# Estrutura de Pastas

- `public/`: site publicado (HTML, `_headers`, `_redirects`, sitemap).
- `public/static/`: CSS/JS/imagens/vendor (Leaflet).
- `public/data/`: JSON/CSV gerados — não editar à mão.
- `scripts/`: pipeline Python, CLI e geradores.
- `scripts/imoveis_radar/`: pacote principal (coletores, modelo, publicação).
- `tests/`: suíte pytest.
- `data/`: config, seeds, raw, geo, history, logs (efêmeros).
- `functions/api/`: Pages Functions (proxy de imagens).
- `docs/`: documentação técnica; `deploy/`: artefatos de deploy; `reports/`: relatórios.

# Convenções de Código

- Python: snake_case; módulos em `scripts/imoveis_radar/`; CLI via `scripts/atualizar_imoveis.py`.
- Testes em `tests/test_*.py`; rodar pytest da raiz (config em `pyproject.toml`).
- Frontend sem framework/bundler; CSS em `public/static/style.css`; JS em `public/static/*.js`.
- Dados publicados apenas em `public/data/`; caminhos/URLs relativos e compatíveis com Cloudflare Pages.
- Textos e comentários em pt-BR; preservar CSP, `_headers`, `_redirects` e SEO.
- Dependências: runtime em `requirements.txt`, dev em `requirements-dev.txt`; só adicionar com aprovação.

# Guardrails do Agente

- Leia só o necessário: comece por `README.md`/`docs/`; não varra o repo inteiro sem permissão.
- Nunca leia/altere `.venv/`, `.git/`, `__pycache__/`, `.pytest_cache/`, `data/logs/`.
- Altere apenas arquivos no escopo da tarefa; não refatore nem reformate código alheio.
- Não edite `public/data/` manualmente nem commite dados/logs gerados; use `make dados`/`make validar`.
- Peça aprovação antes de mudar layout, CSP/`_headers`, `_redirects`, SEO ou URLs públicas.
- Não adicione dependências, frameworks ou build step sem aprovação.
- Antes de concluir: `make testes` e `make validar`; relate comandos e resultados.
- Não faça commit/push sem pedido explícito.
