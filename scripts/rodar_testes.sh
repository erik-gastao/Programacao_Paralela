#!/usr/bin/env bash
# Bateria de testes: gera as matrizes, roda as multiplicacoes (sequencial,
# fork, pthreads, openmp, mpi e cuda) e depois os comparadores, guardando o
# comando ("prompt") e a saida de cada execucao. MPI e CUDA so entram se os
# binarios existirem (make pula quando mpicc/nvcc nao estao instalados).
#
# Uso (da raiz do projeto, pelo Windows):
#   wsl bash scripts/rodar_testes.sh                 -> N = 1000 2000 3000 4000
#   wsl bash scripts/rodar_testes.sh 1000 2000       -> so os tamanhos indicados
#   wsl env REPETICOES=3 bash scripts/rodar_testes.sh -> outra quantidade de repeticoes
#
# Cada configuracao (programa + config + N) roda $REPETICOES vezes (padrao 5).
# O resumo traz MEDIA e desvio padrao (o relatorio usa a media) e tambem a
# mediana, min e max (no WSL2 a variacao passa de 15% nas versoes paralelas).
# Configuracoes: CPU/MPI = nº de workers (2 4 6 8 16); CUDA = bloco x kernel
# (8|16|32 x ingenuo|tiling).
#
# Saida (pasta testes/ do projeto):
#   testes-matriz-1k.txt ...      multiplicacoes (sequencial, fork, pthreads, openmp)
#   testes-comparador-1k.txt ...  comparadores (sequencial, fork, pthreads, openmp)
#   resumo.csv                    uma linha por configuracao: media, desvio, mediana, min, max
#   execucoes.csv                 uma linha por execucao (com tempos extras: copias CUDA, comunicacao MPI)
#
# As matrizes sao sorteadas na GPU (bin/gerar_matriz_gpu; sem GPU, bin/gerar_matriz
# na CPU, que gera as mesmas matrizes) com semente = N, em formato binario
# (matriz_a.bin, matriz_b.bin; resultados em resultado_<metodo>.bin). Ficam em
# $DIR_TRABALHO/N<tamanho>, fora do projeto: as matrizes de dados/ nao sao
# tocadas, e o disco do WSL e bem mais rapido que /mnt/c (4000x4000 tem ~128 MB
# por matriz em binario).

set -u

PROJETO="$(cd "$(dirname "$0")/.." && pwd)"
DIR_TRABALHO="${DIR_TRABALHO:-$HOME/programacao_paralela/testes}"
DIR_LOGS="${DIR_LOGS:-$PROJETO/testes}"
TAMANHOS=("$@")
[ ${#TAMANHOS[@]} -eq 0 ] && TAMANHOS=(1000 2000 3000 4000)
THREADS=(2 4 6 8 16)
METODOS=(fork pthreads openmp)
MPIRUN=(mpirun --oversubscribe)
BLOCOS_CUDA=(8 16 32)
KERNELS_CUDA=(ingenuo tiling)
REPETICOES="${REPETICOES:-5}"   # execucoes por configuracao (media e desvio)
CFLAGS="-std=c11 -Wall -Wextra -O2"

mkdir -p "$DIR_TRABALHO" "$DIR_LOGS"
RESUMO="$DIR_LOGS/resumo.csv"
EXECUCOES="$DIR_LOGS/execucoes.csv"
echo "fase,n,programa,config,workers,execucoes,media_tempo_medido_s,desvio_tempo_medido_s,mediana_tempo_medido_s,min_tempo_medido_s,max_tempo_medido_s,mediana_tempo_total_processo_s,execucoes_com_erro,tempos_medidos_s" > "$RESUMO"
echo "fase,n,programa,config,workers,execucao,tempo_medido_s,tempo_total_processo_s,codigo_saida,extras" > "$EXECUCOES"

# 1000 -> 1k, 2500 -> 2500
rotulo() {
    if [ $(( $1 % 1000 )) -eq 0 ]; then echo "$(( $1 / 1000 ))k"; else echo "$1"; fi
}

cabecalho() {   # cabecalho <arquivo> <titulo> <n>
    {
        echo "################################################################"
        echo "# $2"
        echo "# Matriz: $3 x $3"
        echo "# Data: $(date '+%Y-%m-%d %H:%M:%S')"
        echo "# CPU: $(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2 | sed 's/^ //'), $(nproc) CPUs logicas"
        echo "# GPU: $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null || echo ausente)"
        echo "# Compilacao: gcc $CFLAGS (+ -pthread / -fopenmp); $(mpirun --version 2>/dev/null | head -1 || echo "MPI ausente"); $( (nvcc --version || /usr/local/cuda/bin/nvcc --version) 2>/dev/null | tail -1)"
        echo "# Pasta de execucao: $DIR_TRABALHO/N$3"
        echo "################################################################"
        echo
    } > "$1"
}

# Mediana de uma lista de numeros (argumentos). Vazia -> nada.
mediana() {
    [ $# -eq 0 ] && return
    printf '%s\n' "$@" | sort -g | awk '{ v[NR] = $1 }
        END { if (NR == 0) exit;
              if (NR % 2) printf "%.6f", v[(NR + 1) / 2];
              else        printf "%.6f", (v[NR / 2] + v[NR / 2 + 1]) / 2 }'
}

# Media e desvio padrao amostral (n-1; 0 com um so valor) de uma lista de numeros.
# Imprime "media desvio"; lista vazia -> nada.
estatisticas() {
    [ $# -eq 0 ] && return
    printf '%s\n' "$@" | awk '{ s += $1; q += $1 * $1; n++ }
        END { m = s / n; v = (n > 1) ? (q - n * m * m) / (n - 1) : 0;
              if (v < 0) v = 0; printf "%.6f %.6f", m, sqrt(v) }'
}

# executar <log> <fase> <n> <programa> <config> <workers> <repeticoes> <prompt> <comando...>
# config: texto da configuracao ("4", "16-tiling", "-" se nao ha); workers: nº de
# threads/processos (1 para sequencial e CUDA).
# Roda o comando <repeticoes> vezes. Cada execucao vai pro log com o prompt
# (como seria digitado na pasta do teste) e a saida; no fim vai um resumo
# com a mediana. Cada execucao vira uma linha em execucoes.csv e a
# configuracao inteira uma linha em resumo.csv.
executar() {
    local log="$1" fase="$2" n="$3" programa="$4" config="$5" workers="$6" repeticoes="$7" prompt="$8"
    shift 8

    local medidos=() totais=() falhas=0
    local r
    for (( r = 1; r <= repeticoes; r++ )); do
        echo ">> [N=$n] $prompt   (execucao $r/$repeticoes)"
        {
            echo "================================================================"
            echo "PROMPT: \$ $prompt   [execucao $r de $repeticoes]"
            echo "----------------------------------------------------------------"
        } >> "$log"

        local inicio fim saida codigo total medido extras
        inicio=$(date +%s.%N)
        saida=$("$@" < /dev/null 2>&1)
        codigo=$?
        fim=$(date +%s.%N)
        total=$(awk -v a="$inicio" -v b="$fim" 'BEGIN { printf "%.3f", b - a }')

        {
            echo "$saida"
            echo "----------------------------------------------------------------"
            echo "[codigo de saida: $codigo | tempo total do processo (leitura + calculo + escrita): ${total} s]"
            echo
        } >> "$log"

        # Tempo que o proprio programa mede ("multiplicacao: X s" ou "comparacao: X s").
        medido=$(echo "$saida" | grep -oE '(multiplicacao|comparacao): [0-9.]+' | head -1 | awk '{print $2}')
        # Tempos extras impressos como "| nome: X s" -> "nome=X;nome2=Y".
        extras=$(echo "$saida" | grep -oE '\| [a-z0-9_]+: [0-9.]+ s' | sed -E 's/^\| ([a-z0-9_]+): ([0-9.]+) s$/\1=\2/' | paste -sd';' -)
        echo "$fase,$n,$programa,$config,$workers,$r,${medido:-},$total,$codigo,$extras" >> "$EXECUCOES"

        [ -n "$medido" ] && medidos+=("$medido")
        totais+=("$total")
        if [ $codigo -ne 0 ]; then
            falhas=$(( falhas + 1 ))
            echo "   !! codigo de saida $codigo (ver $log)"
        fi
    done

    local med_medido med_total minimo maximo lista estat media desvio
    estat=$(estatisticas "${medidos[@]}")
    media=${estat% *}; desvio=${estat#* }
    med_medido=$(mediana "${medidos[@]}")
    med_total=$(mediana "${totais[@]}")
    minimo=$( [ ${#medidos[@]} -gt 0 ] && printf '%s\n' "${medidos[@]}" | sort -g | head -1)
    maximo=$( [ ${#medidos[@]} -gt 0 ] && printf '%s\n' "${medidos[@]}" | sort -g | tail -1)
    lista="${medidos[*]}"

    {
        echo "****************************************************************"
        echo "RESUMO: \$ $prompt   ($repeticoes execucoes, $falhas com erro)"
        [ -n "$lista" ] && echo "  tempos medidos (s): $lista"
        [ -n "$media" ] && echo "  MEDIA tempo medido: $media s   (desvio padrao $desvio)"
        [ -n "$med_medido" ] && echo "  mediana tempo medido: $med_medido s   (min $minimo | max $maximo)"
        echo "  mediana tempo total do processo: $med_total s"
        echo "****************************************************************"
        echo
    } >> "$log"

    echo "$fase,$n,$programa,$config,$workers,$repeticoes,${media:-},${desvio:-},${med_medido:-},${minimo:-},${maximo:-},$med_total,$falhas,${lista// /;}" >> "$RESUMO"
}

# ---------------------------------------------------------------- compilacao
# Mesmo Makefile da compilacao manual, com binarios fora do projeto.
echo "== Compilando (make, gcc $CFLAGS) =="
BIN="$DIR_TRABALHO/bin"
make -C "$PROJETO" --no-print-directory BIN="$BIN" all || exit 1
GERADOR=gerar_matriz
[ -x "$BIN/gerar_matriz_gpu" ] && GERADOR=gerar_matriz_gpu

# ------------------------------------------------- fase 1: multiplicacoes
for n in "${TAMANHOS[@]}"; do
    pasta="$DIR_TRABALHO/N$n"
    mkdir -p "$pasta"
    cd "$pasta" || exit 1
    log="$DIR_LOGS/testes-matriz-$(rotulo "$n").txt"
    cabecalho "$log" "Multiplicacao de matrizes" "$n"

    echo "== N=$n: gerando matrizes ($GERADOR) =="
    # Apaga entradas antigas nos dois formatos (um CSV velho mais novo que o
    # .bin seria o escolhido pelos programas).
    rm -f matriz_a.* matriz_b.*
    executar "$log" geracao "$n" "$GERADOR" - 1 1 "./$GERADOR $n $n" "$BIN/$GERADOR" "$n" "$n"
    # Matrizes novas: resultados de rodadas anteriores nao valem mais. Sem
    # isso, um metodo pulado nesta rodada (ex.: sem nvcc) deixaria o resultado
    # velho na pasta e o comparador acusaria divergencia.
    rm -f resultado_*

    echo "== N=$n: multiplicacoes =="
    executar "$log" multiplicacao "$n" cod_sequencial - 1 "$REPETICOES" "./cod_sequencial" "$BIN/cod_sequencial"
    for metodo in "${METODOS[@]}"; do
        for t in "${THREADS[@]}"; do
            executar "$log" multiplicacao "$n" "cod_$metodo" "$t" "$t" "$REPETICOES" "./cod_$metodo $t" "$BIN/cod_$metodo" "$t"
        done
    done
    if [ -x "$BIN/cod_mpi" ] && command -v "${MPIRUN[0]}" > /dev/null; then
        for t in "${THREADS[@]}"; do
            executar "$log" multiplicacao "$n" cod_mpi "$t" "$t" "$REPETICOES" "mpirun --oversubscribe -np $t ./cod_mpi" "${MPIRUN[@]}" -np "$t" "$BIN/cod_mpi"
        done
    else
        echo "!! cod_mpi ou mpirun nao encontrado: MPI pulado"
    fi
    if [ -x "$BIN/cod_cuda" ]; then
        for b in "${BLOCOS_CUDA[@]}"; do
            for k in "${KERNELS_CUDA[@]}"; do
                executar "$log" multiplicacao "$n" cod_cuda "$b-$k" 1 "$REPETICOES" "./cod_cuda $b $k" "$BIN/cod_cuda" "$b" "$k"
            done
        done
    else
        echo "!! cod_cuda nao encontrado: CUDA pulado"
    fi
done

# ------------------------------------------------- fase 2: comparadores
# Comparam os resultado_*.bin que ficaram na pasta de cada N, ou seja, os da
# ultima execucao de cada metodo (16 workers; CUDA: bloco 32 tiling).
for n in "${TAMANHOS[@]}"; do
    cd "$DIR_TRABALHO/N$n" || exit 1
    log="$DIR_LOGS/testes-comparador-$(rotulo "$n").txt"
    cabecalho "$log" "Comparadores (resultado_sequencial.bin vs fork/pthreads/openmp/mpi/cuda da ultima execucao)" "$n"

    echo "== N=$n: comparadores =="
    executar "$log" comparacao "$n" comp_sequencial - 1 "$REPETICOES" "./comp_sequencial" "$BIN/comp_sequencial"
    for metodo in "${METODOS[@]}"; do
        for t in "${THREADS[@]}"; do
            executar "$log" comparacao "$n" "comp_$metodo" "$t" "$t" "$REPETICOES" "./comp_$metodo $t" "$BIN/comp_$metodo" "$t"
        done
    done
done

echo
echo "Pronto. Logs em: $DIR_LOGS"
echo "Matrizes/resultados em: $DIR_TRABALHO (podem ser apagados: rm -rf $DIR_TRABALHO)"
