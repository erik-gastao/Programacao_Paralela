#!/usr/bin/env bash
# Demonstracao: CUDA em double x float numa matriz grande (padrao N = 10000).
#
# Mostra o efeito do FP64 lento da RTX 2060: a mesma multiplicacao em float
# usa as 64 unidades FP32 de cada SM (em vez de 2 FP64) e fica muitas vezes
# mais rapida, mesmo com N = 10000 (1 trilhao de multiplicacoes).
#
# Uso (da raiz do projeto, pelo Windows):
#   wsl bash scripts/demo_float.sh                 -> N = 10000, 3 execucoes de cada
#   wsl bash scripts/demo_float.sh 6000            -> outro N
#   wsl env REPETICOES=5 BLOCO=32 KERNEL=ingenuo bash scripts/demo_float.sh
#
# As matrizes sao sorteadas NA GPU (gerar_matriz_gpu) e gravadas em binario
# (~800 MB cada com N = 10000), em ~/programacao_paralela/float/N<n>, e
# reaproveitadas entre rodadas (semente fixa). O sequencial NAO roda (com
# N = 10000 levaria ~15 min); a comparacao aqui e GPU double x GPU float.
#
# Precisao: float so guarda inteiros exatos ate 2^24 (~16,7 milhoes). Com
# entradas 0..99 e N = 10000, C chega a ~98 milhoes, entao o float arredonda.
# O script mostra o erro relativo maximo do float em relacao ao double.

set -u

PROJETO="$(cd "$(dirname "$0")/.." && pwd)"
N="${1:-10000}"
REPETICOES="${REPETICOES:-3}"
BLOCO="${BLOCO:-16}"
KERNEL="${KERNEL:-tiling}"
SEMENTE="${SEMENTE:-2026}"
DIR="${DIR_TRABALHO:-$HOME/programacao_paralela/float}/N$N"
BIN="$PROJETO/bin"
PYTHON="$HOME/programacao_paralela/venv/bin/python"
[ -x "$PYTHON" ] || PYTHON=python3

make -C "$PROJETO" --no-print-directory > /dev/null || exit 1
[ -x "$BIN/cod_cuda" ] || { echo "Erro: bin/cod_cuda nao existe (precisa do nvcc)"; exit 1; }
GERADOR="$BIN/gerar_matriz_gpu"
[ -x "$GERADOR" ] || GERADOR="$BIN/gerar_matriz"

mkdir -p "$DIR"
cd "$DIR" || exit 1
if [ ! -f matriz_a.bin ] || [ ! -f matriz_b.bin ]; then
    echo "== Gerando matrizes ${N}x${N} ($(basename "$GERADOR")) =="
    "$GERADOR" "$N" "$SEMENTE" || exit 1
fi

# rodar <precisao>: roda REPETICOES vezes e imprime "media kernel copias"
rodar() {
    local precisao="$1" r saida
    for (( r = 1; r <= REPETICOES; r++ )); do
        saida=$("$BIN/cod_cuda" "$BLOCO" "$KERNEL" "$precisao" < /dev/null 2>&1) || {
            echo "Erro ao rodar cod_cuda $BLOCO $KERNEL $precisao:" >&2
            echo "$saida" >&2
            exit 1
        }
        echo "$saida" | head -1 >&2
        echo "$saida" | head -1
    done | awk '{
            for (i = 1; i <= NF; i++) {
                if ($i == "multiplicacao:") t += $(i+1)
                if ($i == "kernel:")        k += $(i+1)
                if ($i == "copia_h2d:" || $i == "copia_d2h:") c += $(i+1)
            }
            n++ }
        END { if (n == 0) exit 1; printf "%.4f %.4f %.4f", t / n, k / n, c / n }'
}

echo "== N = $N, bloco ${BLOCO}x${BLOCO}, kernel $KERNEL, $REPETICOES execucoes de cada =="
TEMPOS_D=$(rodar double) || exit 1
TEMPOS_F=$(rodar float) || exit 1
read -r T_D K_D C_D <<< "$TEMPOS_D"
read -r T_F K_F C_F <<< "$TEMPOS_F"

# Maior erro relativo do float em relacao ao double (le os dois .bin com numpy).
ERRO=$("$PYTHON" - resultado_cuda.bin resultado_cuda_float.bin <<'FIM'
import sys
import numpy as np
d = np.fromfile(sys.argv[1], dtype=np.float64, offset=16)
f = np.fromfile(sys.argv[2], dtype=np.float64, offset=16)
dif = np.abs(d - f)
rel = np.divide(dif, np.abs(d), out=np.zeros_like(dif), where=d != 0)
print(f"{rel.max():.2e} {int((dif > 0).sum())} {d.size}")
FIM
) || ERRO="? ? ?"
read -r ERRO_MAX DIFERENTES TOTAL <<< "$ERRO"

echo
echo "                         double        float"
printf "tempo total (s)      %10.4f   %10.4f\n" "$T_D" "$T_F"
printf "  so o kernel (s)    %10.4f   %10.4f\n" "$K_D" "$K_F"
printf "  copias CPU<->GPU   %10.4f   %10.4f\n" "$C_D" "$C_F"
awk -v td="$T_D" -v tf="$T_F" -v kd="$K_D" -v kf="$K_F" -v n="$N" 'BEGIN {
    printf "\nfloat e %.1fx mais rapido no total e %.1fx so no kernel\n", td / tf, kd / kf
    g = 2 * n * n * n / 1e9
    printf "desempenho do kernel: double %.0f GFLOPS, float %.0f GFLOPS\n", g / kd, g / kf }'
echo "erro relativo maximo do float: $ERRO_MAX ($DIFERENTES de $TOTAL elementos diferentes do double)"
