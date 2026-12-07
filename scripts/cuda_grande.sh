#!/usr/bin/env bash
# CUDA com matrizes grandes: gera A e B na GPU (formato binario) e mede a
# multiplicacao em double e em float para cada N.
#
# Uso (da raiz do projeto, pelo Windows):
#   wsl bash scripts/cuda_grande.sh                      -> N = 5000 10000 15000 20000
#   wsl bash scripts/cuda_grande.sh 8000 12000           -> outros N
#   wsl env REPETICOES=5 bash scripts/cuda_grande.sh     -> mais repeticoes (padrao 3)
#
# Memoria: o cod_cuda precisa de ~48 bytes de RAM por elemento em double
# (N = 20000 -> ~19 GB) e A, B e C cabem na GPU ate N ~ 21600 (12 GB). Com
# N = 20000 o WSL precisa de mais RAM que o padrao (metade do PC): ver
# memory= em %UserProfile%\.wslconfig.
#
# Saida (relatorio/dados/cuda-grande/):
#   execucoes.csv  mesmo formato do execucoes.csv da bateria (scripts/rodar_testes.sh)
#   log.txt        comando e saida de cada execucao
# As matrizes (~3,2 GB cada com N = 20000) ficam em $DIR_TRABALHO/N<n> e sao
# apagadas depois de cada N.

set -u

PROJETO="$(cd "$(dirname "$0")/.." && pwd)"
TAMANHOS=("$@")
[ ${#TAMANHOS[@]} -eq 0 ] && TAMANHOS=(5000 10000 15000 20000)
REPETICOES="${REPETICOES:-3}"
BLOCO="${BLOCO:-16}"
KERNEL="${KERNEL:-tiling}"
PRECISOES=(double float)
DIR_TRABALHO="${DIR_TRABALHO:-$HOME/programacao_paralela/cuda_grande}"
SAIDA="${SAIDA:-$PROJETO/relatorio/dados/cuda-grande}"
BIN="$PROJETO/bin"

make -C "$PROJETO" --no-print-directory > /dev/null || exit 1
[ -x "$BIN/cod_cuda" ] || { echo "Erro: bin/cod_cuda nao existe (precisa do nvcc)"; exit 1; }
GERADOR=gerar_matriz_gpu
[ -x "$BIN/$GERADOR" ] || GERADOR=gerar_matriz

mkdir -p "$SAIDA"
CSV="$SAIDA/execucoes.csv"
LOG="$SAIDA/log.txt"
echo "fase,n,programa,config,workers,execucao,tempo_medido_s,tempo_total_processo_s,codigo_saida,extras" > "$CSV"
{
    echo "# CUDA com N grandes - $(date '+%Y-%m-%d %H:%M:%S')"
    echo "# GPU: $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null)"
    echo "# RAM do WSL: $(free -g | awk '/Mem:/ {print $2}') GB; bloco ${BLOCO}x${BLOCO}, kernel $KERNEL; $REPETICOES execucoes de cada"
    echo
} > "$LOG"

# medir <fase> <n> <programa> <config> <execucao> <comando...>: roda, guarda no log e no CSV
medir() {
    local fase="$1" n="$2" programa="$3" config="$4" execucao="$5"
    shift 5
    local inicio fim saida codigo total medido extras
    inicio=$(date +%s.%N)
    saida=$("$@" < /dev/null 2>&1)
    codigo=$?
    fim=$(date +%s.%N)
    total=$(awk -v a="$inicio" -v b="$fim" 'BEGIN { printf "%.3f", b - a }')
    medido=$(echo "$saida" | grep -oE 'multiplicacao: [0-9.]+' | head -1 | awk '{print $2}')
    extras=$(echo "$saida" | grep -oE '\| [a-z0-9_]+: [0-9.]+ s' | sed -E 's/^\| ([a-z0-9_]+): ([0-9.]+) s$/\1=\2/' | paste -sd';' -)
    echo "$fase,$n,$programa,$config,1,$execucao,${medido:-},$total,$codigo,$extras" >> "$CSV"
    {
        echo "\$ $* (execucao $execucao)"
        echo "$saida"
        echo "[codigo de saida: $codigo | tempo total do processo: $total s]"
        echo
    } >> "$LOG"
    echo "$saida" | head -1
    [ "$codigo" -eq 0 ] || echo "   !! codigo de saida $codigo (ver $LOG)"
}

for n in "${TAMANHOS[@]}"; do
    pasta="$DIR_TRABALHO/N$n"
    rm -rf "$pasta"; mkdir -p "$pasta"; cd "$pasta" || exit 1
    echo "== N=$n: gerando matrizes ($GERADOR, semente $n) =="
    medir geracao "$n" "$GERADOR" - 1 "$BIN/$GERADOR" "$n" "$n"
    for p in "${PRECISOES[@]}"; do
        config="$BLOCO-$KERNEL"; [ "$p" = float ] && config="$config-float"
        for (( r = 1; r <= REPETICOES; r++ )); do
            medir multiplicacao "$n" cod_cuda "$config" "$r" "$BIN/cod_cuda" "$BLOCO" "$KERNEL" "$p"
        done
    done
    cd "$DIR_TRABALHO" && rm -rf "$pasta"
done

echo
echo "== Media do tempo medido (s) =="
awk -F, 'NR > 1 && $1 == "multiplicacao" && $9 == 0 {
        t[$2 " " $4] += $7; k[$2 " " $4]++ }
    END { for (c in t) printf "%-22s %10.3f\n", c, t[c] / k[c] }' "$CSV" | sort -n
echo "Resultados em $CSV"
