# Imóveis Radar — site estático

Versão estática do **Imóveis Radar**, publicada na Cloudflare Pages e
atualizada automaticamente por um script Python no GitHub Actions.

O visual, o layout, os filtros, a busca, a ordenação, o mapa e o conteúdo são
equivalentes aos do projeto original. O site original
(`/home/nmneto/github/imoveis-radar`) foi tratado como **somente leitura** e
não foi modificado.

## O que este projeto faz

- Gera JSON estático a partir de oito fontes: **Caixa**, **Banco do Brasil**,
  **Santander**, **Itaú**, **Bradesco** (Vitrine Bradesco), **Inter**,
  **Sicredi** (portal Pestana Leilões) e **Unicred** (Leilão VIP).
- Preserva os campos e as fórmulas de desconto/lucro do projeto original.
- Mantém filtros, busca, ordenação, paginação progressiva, mapa Leaflet,
  compartilhamento por URL e exportação CSV.
- Unifica variantes de cidades/bairros com o mesmo nome normalizado
  (ex.: Niteroi/Niterói) em uma única opção.
- Inicia com o filtro do mapa ativo; “Limpar área” desativa. A geocodificação
  é automática, sem botões manuais.
- Atualiza os dados diariamente no GitHub Actions e publica no Cloudflare
  Pages via integração Git.
- Faz proxy das imagens de BB/Santander/Itaú/Bradesco/Sicredi/Unicred por uma Pages
  Function, sem armazenar imagens no repositório.
- Mantém localmente (no navegador) ajustes de valor de venda, exclusões e
  premissas, com exportação para aplicar ao repositório.

## Arquitetura em uma tela

```text
Raspberry Pi (IP residencial, 05:30 BRT)
        │  scripts/coletar_local.sh
        ├── Caixa (tela de download com Chromium + Xvfb)
        ├── BB (Playwright, catálogo)
        ├── Bradesco (API da Vitrine)
        ├── Inter (Chromium na vitrine)
        ├── Sicredi (Chromium no portal Pestana/Radware)
        ├── Unicred (agenda do Leilão VIP + AJAX)
        ├── tipos do Santander (páginas de detalhe)
        └── commit só de data/raw/<fonte>/ e push
                              │
GitHub Actions (cron diário 06:00 BRT / manual)
        │
        ├── reaproveita o CSV do Pi commitado nas últimas 30 h
        ├── roda coletores Playwright (Santander, Itaú)
        ├── coleta as demais fontes só se o Pi não estiver fresco
        ├── normaliza, valida, deduplica, calcula desconto/lucro
        ├── geocodifica novos bairros (Nominatim/Photon, com cache)
        ├── compara com a versão anterior (novos/alterados/removidos)
        ├── grava JSON/CSV em public/data/ e faz commit
        └── checa fontes e envia alerta por e-mail se algo falhou
                              │
                              ▼
Cloudflare Pages (build: nenhum; output: public/)
        ├── index.html + static/ (HTML/CSS/JS/Leaflet)
        ├── data/manifest.json → blocos de imóveis
        └── functions/api/image.js (proxy de imagens)
                              │
                              ▼
Navegador: carrega os JSON, filtra/ordena no cliente e desenha cartões + mapa
```

O frontend **não executa Python**. O Python roda apenas no GitHub Actions ou
na sua máquina.

## Estrutura

```text
.
├── public/                     # artefato publicado no Pages
│   ├── index.html
│   ├── static/                 # CSS, JS, theme, Leaflet, placeholder
│   ├── data/                   # JSON/CSV gerados (versionados)
│   ├── imoveis/                # páginas de SEO geradas (estado/cidade/banco)
│   ├── sitemap.xml             # gerado a partir das páginas publicadas
│   ├── _headers
│   ├── _redirects
│   ├── _routes.json
│   └── robots.txt
├── functions/api/image.js      # Pages Function: proxy de imagens
├── scripts/
│   ├── atualizar_imoveis.py    # entrada do atualizador
│   ├── importar_config.py      # aplica config-local.json ao repositório
│   ├── normalizar_enderecos.py # normaliza endereços e gera fila de geocodificação
│   ├── dev_server.py           # pré-visualização local com /api/image
│   ├── gerar_paginas.py        # gera as páginas /imoveis/...
│   ├── gerar_sitemap.py        # gera public/sitemap.xml
│   ├── verificar_seo.py        # auditoria rápida de SEO (local ou produção)
│   ├── verificar_redirect.py   # confere o 301 de www para o apex
│   ├── checar_fontes.py        # falha quando uma fonte fica sem dados novos
│   ├── enviar_alerta_email.py  # e-mail de alerta da atualização automática
│   ├── coletar_local.sh        # coleta local no Pi (Caixa/BB/Bradesco/Inter/Sicredi/Unicred/tipos) + push
│   ├── gerar_og_image.py       # regera a imagem de compartilhamento (Pillow)
│   └── imoveis_radar/          # núcleo (coleta, modelo, geo, publicação)
├── data/
│   ├── raw/                    # CSVs (Caixa/BB/Santander/Itaú/Bradesco/Inter/Sicredi/Unicred)
│   ├── config/                 # settings, exclusões, valores de venda
│   ├── geo/geocode_cache.json
│   ├── seeds/                  # centroides de estados/cidades
│   ├── history/removidos.json
│   └── logs/                   # logs locais (ignorados pelo Git)
├── tests/                      # pytest
├── docs/
├── .github/workflows/
│   ├── atualizar-imoveis.yml   # cron + manual + commit + deploy
│   └── validar.yml             # testes em push/PR
├── requirements.txt
├── requirements-dev.txt
└── pyproject.toml
```

## Pré-requisitos

- Python 3.11+ (recomendado 3.12)
- Para os coletores: Playwright + Chromium (`playwright install chromium`)
- No Raspberry Pi, `xvfb` (a Caixa barra Chromium headless)
- Nenhum Node.js/build step é necessário.

## Rodar localmente

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
pip install pytest            # opcional, para testes

# 1) Gera os dados iniciais a partir dos CSVs já incluídos (sem rede)
python scripts/atualizar_imoveis.py --skip-collect --no-geocode

# 2) Pré-visualiza o site em http://127.0.0.1:8080
python scripts/dev_server.py --port 8080
```

O pipeline também gera as páginas de SEO e o sitemap. Para rodar só essa parte:

```bash
python scripts/gerar_paginas.py   # /imoveis/, /imoveis/{uf}/{cidade}/, /imoveis/banco/{fonte}/
python scripts/gerar_sitemap.py   # public/sitemap.xml
python scripts/verificar_seo.py --url http://127.0.0.1:8080/
```

O tema claro/escuro é resolvido por `public/static/theme.js` (localStorage +
`prefers-color-scheme`) e pelo bloco `html[data-theme="dark"]` em `style.css`.
Qualquer elemento com `data-theme-toggle` funciona como botão de alternância.

O `dev_server.py` serve `public/` e implementa o mesmo `/api/image` da Pages
Function, para que as imagens de BB/Santander/Itaú/Bradesco/Sicredi/Unicred apareçam no
preview.

## Atualizar os dados

```bash
# Simulação: coleta e compara, mas não grava nada
python scripts/atualizar_imoveis.py --dry-run

# Usa os CSVs existentes em data/raw/ (sem acessar os portais)
python scripts/atualizar_imoveis.py --skip-collect

# Atualização completa (oito fontes + geocodificação)
python scripts/atualizar_imoveis.py

# Somente validar os JSONs publicados
python scripts/atualizar_imoveis.py --validate-only
```

O script é idempotente: se a origem não mudou, os arquivos de dados não são
regravados. Se uma fonte falhar, a versão anterior dela é preservada e o
processo registra o erro; nenhuma fonte é considerada removida por falha.

## Como a coleta funciona

A coleta é dividida em duas frentes para contornar bloqueios por IP:

| Onde | Quando | O que faz |
| --- | --- | --- |
| **Raspberry Pi** (IP residencial) | diariamente às 05:30 BRT | `scripts/coletar_local.sh` baixa Caixa, BB, Bradesco, Inter, Sicredi e Unicred (e lê os tipos do Santander) e commita **somente** `data/raw/<fonte>/` |
| **GitHub Actions** | diariamente às 06:00 BRT ou manual | coleta Santander e Itaú; usa o CSV do Pi quando ele é recente; valida, geocodifica e publica `public/` |

### Fontes e coletores

| Fonte | Onde coleta | Como | Proteções |
| --- | --- | --- | --- |
| **Caixa** | Pi (fallback: Actions) | Chromium/Xvfb na tela de download; o Actions tenta o CSV direto primeiro | Radware bloqueia runners; só substitui se a `Data de geração` for mais nova |
| **BB** | Pi (fallback: Actions) | Playwright no catálogo | espera `Encontramos N imóveis`; retenta com esperas crescentes (3/10/30/90/180 s); exige 95% dos anúncios do portal; reaproveita detalhes; deduplica anúncios do mesmo ID |
| **Bradesco** | Pi | API pública `api.vitrinebradesco.com.br/v1/auctions` | o runner do GitHub recebe **403**; do IP residencial passa; exige 70% das linhas anteriores |
| **Santander** | Actions | Playwright/API pública | coleta em ~15 s; os **tipos** vêm do Pi (`tipos_santander.json`) |
| **Itaú** | Actions | Playwright na SPA protegida por Akamai | ~16 min; complementa com leilões de Biasi, Frazão e Mega; valida por fonte |
| **Inter** | Pi (fallback: Actions) | Chromium na vitrine `inter.superbid.net` | Cloudflare exige "verificação de segurança"; página única (`pageSize=90`) para não cair no desafio |
| **Sicredi** | Pi (fallback: Actions) | Chromium no portal Pestana (`pestanaleiloes.com.br`) | Radware bloqueia `requests`/runners; lê as Empresas Vendedoras pela API interna e coleta só os grupos Sicredi; exige 70% das linhas anteriores |
| **Unicred** | Pi (fallback: Actions) | `requests` na agenda do Leilão VIP (`leilaovip.com.br`) + handlers AJAX de eventos e lotes | Cloudflare aceita navegador sem Chromium; exige 70% das linhas anteriores e nunca apaga a coleta anterior em caso de falha |

### Janela de 30 horas (CSV do Pi)

Antes de coletar, o Actions procura o último commit de cada CSV cuja mensagem
contenha `coleta local`. Se o arquivo foi commitado nas últimas **30 h**
(`IMOVEIS_LOCAL_FRESH_HOURS`), a fonte é usada como está e o portal não é
acessado. Isso impede que o runner sobrescreva o CSV residencial com uma coleta
bloqueada ou parcial. Passadas as 30 h sem envio do Pi, o Actions volta a
tentar a fonte normalmente.

### Falhas, validação e alerta

- Cada coletor Playwright roda até 2 vezes, com 120 s entre tentativas
  (`--collector-attempts` / `--collector-retry-delay`).
- Antes de publicar, o pipeline valida campos obrigatórios, tipos, IDs únicos,
  URLs e limites de tamanho. Se uma fonte tiver erro de validação, **só ela**
  volta para a versão anterior e fica com `status: falhou`; as demais seguem.
- Uma coleta vazia ou muito menor que a anterior é recusada (50% das linhas por
  padrão, além dos mínimos por fonte).
- `stale_days`/`desatualizado` marcam CSV velho pela `Data de geração`; acima
  de 3 dias o alerta dispara, mas os dados antigos continuam publicados.
- Depois do commit, `scripts/checar_fontes.py --max-stale-days 3` falha o job
  quando alguma fonte está `falhou` ou desatualizada. Se o CSV foi commitado
  pelo Pi nas últimas 30 h, a falha do Actions é ignorada.
- Com o job vermelho, `scripts/enviar_alerta_email.py` envia o e-mail com a
  tabela de fontes, o erro e o link do run.

Nada é apagado em caso de falha: a publicação é atômica e a versão anterior da
fonte permanece no site até a próxima coleta bem-sucedida.

## Testes

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

Cobrem normalização, leitura dos oito CSVs, pontuação, exclusões, geocache,
diff/histórico, publicação atômica, idempotência, importação de configuração e
o fluxo completo do CLI.

## Normalizar endereços para geocodificação

Antes de consultar o geocodificador, normalize a planilha para não repetir a
mesma rua em vários imóveis (quadra, lote, apartamento e bloco não mudam o
logradouro):

```bash
python scripts/normalizar_enderecos.py "Planilha Endereços.csv"
```

Gera, ao lado da entrada, `*_normalizado.csv` (planilha original + colunas de
logradouro, número, complemento, cidade/bairro normalizados e chave) e
`*_geocodificacao.csv` (uma linha por endereço único, com a contagem de
imóveis). Use `--sem-numero` para agrupar apenas pelo logradouro e reduzir
ainda mais as consultas.

## Geocodificar a planilha normalizada

Depois de normalizar, geocodifique com o Nominatim. Por padrão é feita **uma
consulta por logradouro** (não por número) e o resultado é aplicado a todos os
imóveis daquela rua:

```bash
python scripts/geocodificar_planilha.py "Planilha Endereços_normalizado.csv"
```

Gera `*_geocodificado.csv` com as colunas `Status geocodificação`,
`Latitude/Longitude geocodificada`, `Precisão geocodificada`,
`Fonte geocodificação`, `Endereço retornado` e `Distância da sede (km)`, além
de um cache `*_geocache.json` que permite **retomar** a execução de onde parou
(basta rodar o mesmo comando de novo).

A precisão é classificada como:

| Valor | Significado |
| --- | --- |
| `endereco` | o número de porta foi encontrado |
| `rua` | a via foi localizada, sem o número |
| `bairro` | só o bairro foi localizado |
| `aproximado` | a cidade confere, mas a via não pôde ser confirmada |

Cada candidato é validado por UF, município e semelhança do nome da rua;
resultados de outra cidade e centroides de município são descartados. Quando a
cidade não aparece nos campos de endereço, ela é conferida no `display_name`
(ignorando o nome do estado).

Opções úteis:

```bash
# testar rápido (50 consultas novas)
python scripts/geocodificar_planilha.py planilha.csv --limite 50

# consultar cada número de porta (mais preciso e mais demorado)
python scripts/geocodificar_planilha.py planilha.csv --por-numero
```

O Nominatim é público e aceita no máximo **1 requisição por segundo** em um
bulk único; o padrão de 1,05 s respeita esse limite. A execução é sequencial e o
cache evita repetir consultas.

## Geocodificação semanal de ruas e bairros

O workflow **Melhorar precisão dos endereços**
(`.github/workflows/geocodificar-ruas.yml`) roda aos domingos e melhora as
coordenadas já publicadas sem atrasar a coleta diária:

```bash
python scripts/geocodificar_ruas.py --max-minutos 180 --intervalo 16 --json
```

- `--intervalo 16` = **4 requisições por minuto**, o limite da política do
  Nominatim para scripts recorrentes.
- A fila prioriza ruas novas, depois retentativas vencidas (90 dias) e, dentro
  disso, ruas com mais imóveis e imóveis ainda sem coordenada.
- Só resultados `endereco`/`rua` viram coordenada de rua. O centroide do bairro
  é gravado no cache de localidades para melhorar o fallback.
- Ao terminar, o workflow roda `atualizar_imoveis.py --skip-collect
  --no-geocode`, valida e commita `data/` + `public/`.

O cache `data/geo/geocode_cache.json` tem duas seções:

- `points`: bairros, cidades e estados;
- `ruas`: logradouros, com `proxima_tentativa` para o ciclo de 90 dias.

Após um bulk local, importe o resultado uma única vez:

```bash
python scripts/importar_geocache_local.py \
  --planilha "Planilha Endereços_normalizado_geocodificado.csv" \
  --cache-local "Planilha Endereços_normalizado_geocache.json"
```

O importador copia ruas terminais, registra ruas de baixa precisão sem
coordenada, importa os centroides de bairro e é idempotente. A coleta diária usa
a melhor informação disponível:

```
rua → bairro → cidade → estado
```

Imóveis de ruas ainda não geocodificadas usam bairro/cidade e entram
automaticamente na fila do domingo seguinte.

## Configuração

Os arquivos canônicos ficam em `data/config/`:

- `settings.json` — taxa de venda, custos fixos, fator de leilão;
- `exclude_ids.txt` — um ID por linha;
- `exclude_locations.csv` — `Cidade,Bairro,Endereço` (`all` é curinga);
- `market_value.csv` — `ID,Valor de Venda Aproximado`.

O repositório vem com **um exemplo em cada lista** (`00000000` /
`CIDADE EXEMPLO,BAIRRO EXEMPLO,all` / `00000000,350000.00`). Esses exemplos
não correspondem a imóveis reais e servem apenas para mostrar o formato; o
site público não esconde nem ajusta nenhum imóvel por causa deles.

No site, a caixa **Configurações** edita esses valores **neste navegador**
(localStorage). O botão **Exportar** baixa `config-local.json`; para aplicar
ao repositório, rode:

```bash
python scripts/importar_config.py ~/Downloads/config-local.json
```

Depois faça commit de `data/config/`. A próxima atualização já usará a nova
configuração para todos os visitantes.

## Deploy na Cloudflare Pages

Configuração resumida (detalhes em [docs/cloudflare-pages.md](docs/cloudflare-pages.md)):

| Item | Valor |
| --- | --- |
| Repositório | este repositório |
| Branch de produção | `main` |
| Framework preset | None / Static HTML |
| Build command | *(vazio)* |
| Build output directory | `public` |
| Functions directory | `functions` (padrão) |
| Variáveis obrigatórias | nenhuma |

A Pages Function `/api/image` é publicada junto com o site e usa o cache de
borda. O Cloudflare Pages faz um novo deploy a cada push; opcionalmente,
configure o secret `CLOUDFLARE_DEPLOY_HOOK_URL` para disparar um deploy hook
ao final do workflow.

## Atualização automática

O workflow `.github/workflows/atualizar-imoveis.yml` roda:

- diariamente às **09:00 UTC** (= 06:00 em America/Sao_Paulo);
- manualmente via **Actions → Atualizar imóveis → Run workflow**;
- testes, atualização, validação, commit somente se houver mudança e push;
- deploy hook opcional;
- `checar_fontes.py` ao final e e-mail de alerta em caso de falha.

A coleta em si é híbrida (Pi + Actions) e está detalhada em
[Como a coleta funciona](#como-a-coleta-funciona). O Pi roda antes, às 05:30
BRT, para o Actions reaproveitar os CSVs recentes.

Para outra frequência, edite o `cron`. O GitHub Actions sempre usa UTC.

## Documentação

- [Checklist de entrega](docs/entrega.md)
- [Aviso de primeira visita e privacidade](docs/aviso-e-privacidade.md)
- [Auditoria de segurança](docs/security-audit.md)
- [Relatório técnico do site original](docs/relatorio-tecnico-original.md)
- [Arquitetura e decisões](docs/arquitetura.md)
- [Dados, campos e atualização](docs/dados-e-atualizacao.md)
- [Atualização automática](docs/atualizacao-automatica.md)
- [Coleta local no Raspberry Pi](docs/coleta-local.md)
- [Cloudflare Pages](docs/cloudflare-pages.md)
- [Comparação visual](docs/comparacao-visual.md)
- [Validação dos dados](docs/validacao-dados.md)
- [Integridade do projeto original](docs/integridade-original.md)
- [Franquias gratuitas](docs/franquias-gratuitas.md)
- [Avisos de terceiros](THIRD_PARTY_NOTICES.md)

## Decisões e limitações

- **Sem backend de aplicação.** O Pages serve arquivos estáticos; a única
  função é o proxy de imagens.
- **Atualização** é feita pelo cron do GitHub Actions ou manualmente em
  Actions → Atualizar imóveis. O botão “Atualizar agora” foi removido do site
  público para não expor um token no navegador.
- **Aviso de primeira visita** — o site informa que é apenas consulta, que os
  dados devem ser confirmados nas fontes originais e que não há cookies
  próprios de análise/publicidade; usa-se `localStorage` para preferências e
  para não repetir o aviso. O botão **Não concordo** redireciona para o
  Google.
- **Sugestões** — o botão abre um Google Form em um modal; as respostas ficam
  privadas na conta do responsável. Há fallback para abrir o formulário em
  nova aba. A URL fica em `public/static/config.js`
  (`feedbackUrl`/`feedbackEmbedUrl`).
- **Ajuda** — guia no próprio site explicando filtros, ordenação, fórmulas de
  desconto/lucro, imóveis sem avaliação/preço, configurações, mapa e
  privacidade.
- **Google Tag Manager** — container `GTM-PQ5NNHX6` carregado apenas após
  consentimento no aviso; a inicialização fica em
  `public/static/gtm-loader.js`, sem `unsafe-inline`.
- **Geocodificação** roda no Python, com cache e limite de requisições;
  a precisão é aproximada (bairro, cidade ou estado) e os pontos são
  atualizados automaticamente.
- **Configurações** no navegador são locais; use Exportar + `importar_config.py`
  para torná-las globais.
- **Imagens de terceiros** podem ser bloqueadas pela origem; nesse caso o site
  usa o placeholder local.
- **Dados** pertencem às fontes originais; o projeto não é afiliado à Caixa,
  BB, Santander, Itaú, Bradesco, Inter, Sicredi ou Unicred.
