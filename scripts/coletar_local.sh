#!/usr/bin/env bash
# Coleta local (Raspberry Pi) das fontes bloqueadas por IP e envio ao GitHub.
#
# Por que existe: a Caixa fica atrás do Radware Bot Manager (bloqueia runners) e
# o portal do BB limita IPs com rajadas.  O Pi coleta com IP residencial e
# commita só data/raw/<fonte>/; o pipeline do GitHub Actions valida, geocodifica
# e publica.  Se o Pi não enviar, o Actions continua tentando — e o
# checar_fontes.py só alarma se o arquivo commitado também estiver velho.
#
# Uso:
#   scripts/coletar_local.sh
#   scripts/coletar_local.sh --dry-run
#   FONTES="caixa" scripts/coletar_local.sh
#
# Variáveis:
#   FONTES        fontes a coletar (padrão: "caixa bb bradesco inter sicredi unicred")
#   REPO_DIR      raiz do repositório (padrão: pai deste script)
#   PYTHON        interpretador (padrão: $REPO_DIR/.venv/bin/python)
#   KUMA_PUSH_URL URL de push do Uptime Kuma (opcional)
#   GIT_PUSH      "0" desliga o push (padrão: 1)
set -euo pipefail

REPO_DIR="${REPO_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
PYTHON="${PYTHON:-$REPO_DIR/.venv/bin/python}"
FONTES="${FONTES:-caixa bb bradesco inter sicredi unicred santander-tipos}"
DRY_RUN=0
GIT_PUSH="${GIT_PUSH:-1}"

for argumento in "$@"; do
    case "$argumento" in
        --dry-run) DRY_RUN=1 ;;
        -h|--help) sed -n '2,24p' "$0"; exit 0 ;;
        *) echo "argumento desconhecido: $argumento" >&2; exit 2 ;;
    esac
done

log() { printf '%s %s\n' "$(date '+%F %T')" "$*"; }

# O Radware da Caixa barra Chromium headless; o coletor precisa de um display.
# Sem DISPLAY, reexecuta sob Xvfb automaticamente (funciona no systemd e no SSH).
if [[ -z "${DISPLAY:-}" && -z "${IMOVANTA_XVFB:-}" ]] && command -v xvfb-run >/dev/null 2>&1; then
    export IMOVANTA_XVFB=1
    exec xvfb-run -a "$0" "$@"
fi

pings() {
    local status="$1" msg="$2"
    [[ -n "${KUMA_PUSH_URL:-}" ]] || return 0
    curl -fsS -m 10 --get \
        --data-urlencode "status=$status" \
        --data-urlencode "msg=$msg" \
        "$KUMA_PUSH_URL" >/dev/null 2>&1 || log "aviso: ping do Uptime Kuma falhou"
}

cd "$REPO_DIR"

if [[ ! -x "$PYTHON" ]]; then
    log "ERRO: $PYTHON não existe (rode: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt)"
    exit 1
fi

log "atualizando o repositório…"
git pull --rebase --autostash --quiet || log "aviso: git pull falhou; seguindo com a versão local"

ARQUIVO_CAIXA="$REPO_DIR/data/raw/caixa/Lista_imoveis_geral.csv"
ARQUIVO_BB="$REPO_DIR/data/raw/bb/imoveis_bb_geral.csv"
ALTERADOS=()
COLETADOS=()
FALHAS=0

coletar_caixa() {
    local destino="$REPO_DIR/data/raw/caixa"
    local geracao
    mkdir -p "$destino"
    log "Caixa: baixando a lista completa…"
    if ! SOURCE_OUTPUT_DIR="$destino" "$PYTHON" scripts/imoveis_radar/collectors/extrair_caixa.py; then
        log "Caixa: download falhou; arquivo atual preservado"
        return 1
    fi
    if [[ ! -s "$ARQUIVO_CAIXA" ]]; then
        log "Caixa: arquivo vazio"
        return 1
    fi
    geracao="$("$PYTHON" - "$ARQUIVO_CAIXA" <<'PY'
import sys
from pathlib import Path

sys.path.insert(0, "scripts")
from imoveis_radar.csv_sources import read_generation_date

print(read_generation_date(Path(sys.argv[1])) or "")
PY
)"
    if [[ -z "$geracao" ]]; then
        log "Caixa: não consegui ler a 'Data de geração'"
        return 1
    fi
    log "Caixa: data de geração $geracao"
    COLETADOS+=("caixa $geracao")
    git status --porcelain -- "$ARQUIVO_CAIXA" | grep -q . && ALTERADOS+=("$ARQUIVO_CAIXA")
    return 0
}

coletar_bb() {
    local destino="$REPO_DIR/data/raw/bb"
    local temporario linhas_novas linhas_atuais anuncios_portal anuncios_coletados
    mkdir -p "$destino"
    temporario="$(mktemp -d)"
    log "BB: baixando catálogo (detalhes reaproveitados)…"
    # tee guarda o log do coletor para comparar com o total que o portal mostra.
    if ! SOURCE_OUTPUT_DIR="$temporario" SOURCE_DATE_PREFIX="" SOURCE_CSV_ONLY=1 \
        SOURCE_PREVIOUS_CSV="$ARQUIVO_BB" \
        "$PYTHON" scripts/imoveis_radar/collectors/extrair_bb.py 2>&1 | tee "$temporario/coleta.log"; then
        log "BB: coleta falhou; arquivo atual preservado"
        rm -rf "$temporario"
        return 1
    fi
    if [[ ! -s "$temporario/imoveis_bb_geral.csv" ]]; then
        log "BB: CSV não gerado"
        rm -rf "$temporario"
        return 1
    fi

    # "Encontramos N imóveis" é o total que o portal mostra (anúncios, não imóveis).
    # "Total de imóveis no catálogo: X" é quantos cards o coletor enxergou.
    anuncios_portal=$(grep -oE 'Encontramos [0-9.]+' "$temporario/coleta.log" | tail -1 | tr -dc '0-9')
    anuncios_coletados=$(grep -oE 'Total de imóveis no catálogo: [0-9]+' "$temporario/coleta.log" | tail -1 | tr -dc '0-9')
    linhas_novas=$(( $(wc -l < "$temporario/imoveis_bb_geral.csv") - 1 ))
    linhas_atuais=0
    [[ -f "$ARQUIVO_BB" ]] && linhas_atuais=$(( $(wc -l < "$ARQUIVO_BB") - 1 ))

    log "BB: portal mostrou ${anuncios_portal:-?} anúncios; coletados ${anuncios_coletados:-?}; imóveis únicos $linhas_novas (anúncios repetidos do mesmo ID: $(( ${anuncios_coletados:-0} - linhas_novas )))"

    # Coleta incompleta: o coletor viu menos anúncios do que o portal mostrava.
    if [[ -n "$anuncios_portal" && -n "$anuncios_coletados" ]] \
        && (( anuncios_coletados < anuncios_portal * 95 / 100 )); then
        log "BB: coleta parcial ($anuncios_coletados de $anuncios_portal anúncios); mantendo a anterior"
        rm -rf "$temporario"
        return 1
    fi

    # Sem o total do portal, mantém a regra antiga de 70% das linhas.
    if [[ -z "$anuncios_portal" ]] && (( linhas_atuais > 0 && linhas_novas < linhas_atuais * 7 / 10 )); then
        log "BB: coleta suspeita ($linhas_novas linhas contra $linhas_atuais); mantendo a anterior"
        rm -rf "$temporario"
        return 1
    fi

    mv "$temporario/imoveis_bb_geral.csv" "$ARQUIVO_BB"
    rm -rf "$temporario"
    COLETADOS+=("bb")
    git status --porcelain -- "$ARQUIVO_BB" | grep -q . && ALTERADOS+=("$ARQUIVO_BB")
    return 0
}

coletar_bradesco() {
    local destino="$REPO_DIR/data/raw/bradesco/imoveis_bradesco_geral.csv"
    local temporario novas atuais
    temporario="$(mktemp -d)"
    log "Bradesco: baixando pela API da Vitrine…"
    # A API responde403 para o runner do GitHub; do Pi (IP residencial) passa.
    if ! SOURCE_OUTPUT_DIR="$temporario" SOURCE_DATE_PREFIX="" \
        "$PYTHON" scripts/imoveis_radar/collectors/extrair_bradesco.py; then
        log "Bradesco: download falhou; arquivo atual preservado"
        rm -rf "$temporario"
        return 1
    fi
    novas=$("$PYTHON" -c "import csv,sys; print(sum(1 for _ in csv.DictReader(open(sys.argv[1],encoding='utf-8-sig',newline=''),delimiter=';')))" "$temporario/imoveis_bradesco_geral.csv")
    atuais=0
    if [[ -f "$destino" ]]; then
        atuais=$("$PYTHON" -c "import csv,sys; print(sum(1 for _ in csv.DictReader(open(sys.argv[1],encoding='utf-8-sig',newline=''),delimiter=';')))" "$destino")
    fi
    if (( atuais > 0 && novas < atuais * 7 / 10 )); then
        log "Bradesco: coleta suspeita ($novas contra $atuais); mantendo a anterior"
        rm -rf "$temporario"
        return 1
    fi
    mkdir -p "$(dirname "$destino")"
    mv "$temporario/imoveis_bradesco_geral.csv" "$destino"
    rm -rf "$temporario"
    log "Bradesco: $novas imóveis"
    COLETADOS+=("bradesco")
    git status --porcelain -- "$destino" | grep -q . && ALTERADOS+=("$destino")
    return 0
}

coletar_inter() {
    local destino="$REPO_DIR/data/raw/inter/imoveis_inter_geral.csv"
    local temporario novas atuais
    temporario="$(mktemp -d)"
    log "Inter: abrindo a vitrine (Cloudflare)…"
    if ! SOURCE_OUTPUT_DIR="$temporario" SOURCE_DATE_PREFIX="" \
        "$PYTHON" scripts/imoveis_radar/collectors/extrair_inter.py; then
        log "Inter: coleta falhou; arquivo atual preservado"
        rm -rf "$temporario"
        return 1
    fi
    novas=$("$PYTHON" -c "import csv,sys; print(sum(1 for _ in csv.DictReader(open(sys.argv[1],encoding='utf-8-sig',newline=''),delimiter=';')))" "$temporario/imoveis_inter_geral.csv")
    atuais=0
    if [[ -f "$destino" ]]; then
        atuais=$("$PYTHON" -c "import csv,sys; print(sum(1 for _ in csv.DictReader(open(sys.argv[1],encoding='utf-8-sig',newline=''),delimiter=';')))" "$destino")
    fi
    if (( atuais > 0 && novas < atuais * 7 / 10 )); then
        log "Inter: coleta suspeita ($novas contra $atuais); mantendo a anterior"
        rm -rf "$temporario"
        return 1
    fi
    mkdir -p "$(dirname "$destino")"
    mv "$temporario/imoveis_inter_geral.csv" "$destino"
    rm -rf "$temporario"
    log "Inter: $novas imóveis"
    COLETADOS+=("inter")
    git status --porcelain -- "$destino" | grep -q . && ALTERADOS+=("$destino")
    return 0
}

coletar_sicredi() {
    local destino="$REPO_DIR/data/raw/sicredi/imoveis_sicredi_geral.csv"
    local temporario novas atuais
    temporario="$(mktemp -d)"
    log "Sicredi: abrindo o portal Pestana (Radware)…"
    if ! SOURCE_OUTPUT_DIR="$temporario" SOURCE_DATE_PREFIX="" \
        "$PYTHON" scripts/imoveis_radar/collectors/extrair_sicredi.py; then
        log "Sicredi: coleta falhou; arquivo atual preservado"
        rm -rf "$temporario"
        return 1
    fi
    novas=$("$PYTHON" -c "import csv,sys; print(sum(1 for _ in csv.DictReader(open(sys.argv[1],encoding='utf-8-sig',newline=''),delimiter=';')))" "$temporario/imoveis_sicredi_geral.csv")
    atuais=0
    if [[ -f "$destino" ]]; then
        atuais=$("$PYTHON" -c "import csv,sys; print(sum(1 for _ in csv.DictReader(open(sys.argv[1],encoding='utf-8-sig',newline=''),delimiter=';')))" "$destino")
    fi
    if (( atuais > 0 && novas < atuais * 7 / 10 )); then
        log "Sicredi: coleta suspeita ($novas contra $atuais); mantendo a anterior"
        rm -rf "$temporario"
        return 1
    fi
    mkdir -p "$(dirname "$destino")"
    mv "$temporario/imoveis_sicredi_geral.csv" "$destino"
    rm -rf "$temporario"
    log "Sicredi: $novas imóveis"
    COLETADOS+=("sicredi")
    git status --porcelain -- "$destino" | grep -q . && ALTERADOS+=("$destino")
    return 0
}

coletar_unicred() {
    local destino="$REPO_DIR/data/raw/unicred/imoveis_unicred_geral.csv"
    local temporario novas atuais
    temporario="$(mktemp -d)"
    log "Unicred: lendo a agenda do Leilão VIP…"
    if ! SOURCE_OUTPUT_DIR="$temporario" SOURCE_DATE_PREFIX="" \
        "$PYTHON" scripts/imoveis_radar/collectors/extrair_unicred.py; then
        log "Unicred: coleta falhou; arquivo atual preservado"
        rm -rf "$temporario"
        return 1
    fi
    novas=$("$PYTHON" -c "import csv,sys; print(sum(1 for _ in csv.DictReader(open(sys.argv[1],encoding='utf-8-sig',newline=''),delimiter=';')))" "$temporario/imoveis_unicred_geral.csv")
    atuais=0
    if [[ -f "$destino" ]]; then
        atuais=$("$PYTHON" -c "import csv,sys; print(sum(1 for _ in csv.DictReader(open(sys.argv[1],encoding='utf-8-sig',newline=''),delimiter=';')))" "$destino")
    fi
    if (( atuais > 0 && novas < atuais * 7 / 10 )); then
        log "Unicred: coleta suspeita ($novas contra $atuais); mantendo a anterior"
        rm -rf "$temporario"
        return 1
    fi
    mkdir -p "$(dirname "$destino")"
    mv "$temporario/imoveis_unicred_geral.csv" "$destino"
    rm -rf "$temporario"
    log "Unicred: $novas imóveis"
    COLETADOS+=("unicred")
    git status --porcelain -- "$destino" | grep -q . && ALTERADOS+=("$destino")
    return 0
}

coletar_santander_tipos() {
    local csv="$REPO_DIR/data/raw/santander/santander_imoveis_geral.csv"
    local saida="$REPO_DIR/data/raw/santander/tipos_santander.json"
    if [[ ! -f "$csv" ]]; then
        log "Santander tipos: CSV do Santander ausente"
        return 1
    fi
    log "Santander: lendo o tipo nas páginas de detalhe (até ${SANTANDER_TIPOS_MAX:-400})…"
    if ! "$PYTHON" scripts/imoveis_radar/collectors/santander_tipos.py \
        --csv "$csv" --out "$saida" --max "${SANTANDER_TIPOS_MAX:-400}"; then
        log "Santander tipos: leitura falhou; arquivo atual preservado"
        return 1
    fi
    git status --porcelain -- "$saida" | grep -q . && ALTERADOS+=("$saida")
    return 0
}

for fonte in $FONTES; do
    case "$fonte" in
        caixa|bb|bradesco|inter|sicredi|unicred|santander-tipos) ;;
        *) log "fonte desconhecida: $fonte"; FALHAS=$((FALHAS + 1)); continue ;;
    esac
    if ! "coletar_${fonte//-/_}"; then
        FALHAS=$((FALHAS + 1))
    fi
done

if [[ ${#COLETADOS[@]} -eq 0 ]]; then
    log "nenhuma fonte coletada"
    pings down "nenhuma-fonte"
    exit 1
fi

log "coletado: ${COLETADOS[*]}"

if [[ ${#ALTERADOS[@]} -eq 0 ]]; then
    log "sem mudanças nos CSVs; nada a enviar"
    pings up "sem-mudancas"
    exit 0
fi

if [[ "$DRY_RUN" = "1" ]]; then
    log "dry-run: commit e push seriam feitos (${ALTERADOS[*]})"
    pings up "dry-run"
    exit 0
fi

git add "${ALTERADOS[@]}"
git commit -m "dados: coleta local (${COLETADOS[*]})"

if [[ "$GIT_PUSH" != "0" ]]; then
    for tentativa in 1 2 3; do
        if git push --quiet; then
            log "enviado ao GitHub"
            break
        fi
        log "push rejeitado; sincronizando e tentando de novo ($tentativa/3)…"
        git pull --rebase --autostash --quiet
        if (( tentativa == 3 )); then
            log "ERRO: não foi possível enviar"
            pings down "push-falhou"
            exit 1
        fi
    done
else
    log "GIT_PUSH=0: commit local feito, sem push"
fi

if (( FALHAS > 0 )); then
    pings up "parcial-${FALHAS}-falha"
else
    pings up "ok"
fi
