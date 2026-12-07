#!/usr/bin/env bash
# Teste de corretude: cada metodo paralelo tem que dar o mesmo resultado do
# sequencial. Roda cada metodo (e cada configuracao dele) em matrizes pequenas
# e confere com o comparador.
#
# Uso (da raiz do projeto, pelo Windows):
#   wsl bash scripts/testar_corretude.sh                   -> metodos com binario em bin/
#   wsl bash scripts/testar_corretude.sh fork mpi cuda     -> so os indicados
#
# Casos: 2x2 fixo (conta feita a mao, entrada em CSV), N=3 (menos linhas que
# workers) e N=257 (nao multiplo de nenhum nº de workers nem de bloco CUDA),
# os dois gerados em binario. Tambem confere que os geradores de CPU e GPU
# produzem as mesmas matrizes.
# Saida: codigo 0 se tudo passou.

set -u

PROJETO="$(cd "$(dirname "$0")/.." && pwd)"
BIN="${BIN:-$PROJETO/bin}"
# Comando do mpirun como lista de palavras (pode vir do ambiente como texto).
read -ra MPIRUN <<< "${MPIRUN:-mpirun --oversubscribe}"

# Gerador das matrizes: GPU se existir, senao CPU (as duas dao o mesmo resultado).
GERADOR="$BIN/gerar_matriz"
[ -x "$BIN/gerar_matriz_gpu" ] && GERADOR="$BIN/gerar_matriz_gpu"

METODOS=("$@")
if [ ${#METODOS[@]} -eq 0 ]; then
    for m in fork pthreads openmp mpi cuda; do
        [ -x "$BIN/cod_$m" ] && METODOS+=("$m")
    done
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
FALHAS=0
TESTES=0

# verificar <caso> <metodo> <rotulo> <comando...>
# O comando vem como palavras separadas ("$@"), entao caminhos com espaco funcionam.
verificar() {
    local caso="$1" metodo="$2" rotulo="$3"
    shift 3
    TESTES=$((TESTES + 1))
    rm -f resultado_"$metodo".bin
    if ! "$@" < /dev/null > saida_metodo.txt 2>&1; then
        echo "FALHA [$caso] $metodo ($rotulo): programa saiu com erro"
        sed 's/^/    /' saida_metodo.txt | head -5
        FALHAS=$((FALHAS + 1)); return
    fi
    "$BIN/comp_sequencial" > saida_comp.txt 2>&1
    local codigo=$?
    if [ $codigo -ne 0 ] || ! grep -qE "^  $metodo +OK" saida_comp.txt; then
        echo "FALHA [$caso] $metodo ($rotulo): comparador codigo $codigo"
        sed 's/^/    /' saida_comp.txt | head -8
        FALHAS=$((FALHAS + 1))
    else
        echo "ok    [$caso] $metodo ($rotulo)"
    fi
    rm -f resultado_"$metodo".bin
}

# verificar_float <caso> <rotulo> <comando...>
# CUDA em float grava resultado_cuda_float.bin (o comparador nao o confere).
# Nestes casos o maior valor de C e 257 * 99 * 99 ~ 2,5 milhoes < 2^24, entao
# o float e exato e o arquivo tem que ser identico ao do sequencial.
verificar_float() {
    local caso="$1" rotulo="$2"
    shift 2
    TESTES=$((TESTES + 1))
    rm -f resultado_cuda_float.bin
    if ! "$@" < /dev/null > saida_metodo.txt 2>&1; then
        echo "FALHA [$caso] cuda ($rotulo): programa saiu com erro"
        sed 's/^/    /' saida_metodo.txt | head -5
        FALHAS=$((FALHAS + 1)); return
    fi
    if [ -f resultado_cuda_float.bin ] && cmp -s resultado_sequencial.bin resultado_cuda_float.bin; then
        echo "ok    [$caso] cuda ($rotulo)"
    else
        echo "FALHA [$caso] cuda ($rotulo): resultado_cuda_float.bin difere do sequencial"
        FALHAS=$((FALHAS + 1))
    fi
    rm -f resultado_cuda_float.bin
}

# rodar_caso <nome>   (matriz_a e matriz_b, .bin ou .csv, ja estao na pasta atual)
rodar_caso() {
    local caso="$1"
    "$BIN/cod_sequencial" > /dev/null 2>&1 || { echo "FALHA [$caso] sequencial"; FALHAS=$((FALHAS + 1)); return; }
    local m w p b k
    for m in "${METODOS[@]}"; do
        case "$m" in
            fork|pthreads|openmp)
                for w in 2 4 6; do verificar "$caso" "$m" "$w workers" "$BIN/cod_$m" "$w"; done ;;
            mpi)
                for p in 1 4 6; do
                    verificar "$caso" mpi "$p processos" "${MPIRUN[@]}" -np "$p" "$BIN/cod_mpi"
                done ;;
            cuda)
                for b in 8 16 32; do for k in ingenuo tiling; do
                    verificar "$caso" cuda "bloco $b $k" "$BIN/cod_cuda" "$b" "$k"
                    verificar_float "$caso" "bloco $b $k float" "$BIN/cod_cuda" "$b" "$k" float
                done; done ;;
            *) echo "FALHA metodo desconhecido: $m"; FALHAS=$((FALHAS + 1)) ;;
        esac
    done
}

novo_caso() { rm -rf "$TMP/$1"; mkdir -p "$TMP/$1"; cd "$TMP/$1" || exit 1; }

# --- caso 1: 2x2 fixo, resultado conhecido
novo_caso fixo2
printf '1,2\n3,4\n' > matriz_a.csv
printf '5,6\n7,8\n' > matriz_b.csv
"$BIN/cod_sequencial" > /dev/null 2>&1
ESPERADO=$'19,22\n43,50'
"$BIN/converter_matriz" resultado_sequencial.bin resultado_sequencial.csv > /dev/null
OBTIDO="$(tr -d '\r' < resultado_sequencial.csv)"
TESTES=$((TESTES + 1))
if [ "$OBTIDO" = "$ESPERADO" ]; then
    echo "ok    [fixo2] sequencial = 19,22 / 43,50"
else
    echo "FALHA [fixo2] sequencial deu '$OBTIDO', esperado '$ESPERADO'"
    FALHAS=$((FALHAS + 1))
fi
rodar_caso fixo2

# --- geradores: CPU e GPU tem que gerar exatamente as mesmas matrizes
if [ -x "$BIN/gerar_matriz_gpu" ]; then
    novo_caso geradores
    mkdir cpu gpu
    (cd cpu && "$BIN/gerar_matriz" 300 7 > /dev/null)
    (cd gpu && "$BIN/gerar_matriz_gpu" 300 7 > /dev/null)
    TESTES=$((TESTES + 1))
    if cmp -s cpu/matriz_a.bin gpu/matriz_a.bin && cmp -s cpu/matriz_b.bin gpu/matriz_b.bin; then
        echo "ok    [geradores] CPU e GPU geram as mesmas matrizes (N=300, semente 7)"
    else
        echo "FALHA [geradores] gerar_matriz e gerar_matriz_gpu deram matrizes diferentes"
        FALHAS=$((FALHAS + 1))
    fi
fi

# --- casos 2 e 3: aleatorios
for n in 3 257; do
    novo_caso "n$n"
    "$GERADOR" "$n" 42 > /dev/null
    rodar_caso "n$n"
done

# --- casos so do MPI: tempos e matriz grande demais para as contagens int do MPI
if printf '%s\n' "${METODOS[@]}" | grep -qx mpi; then
    novo_caso mpi_tempos
    "$GERADOR" 200 42 > /dev/null
    SAIDA="$("${MPIRUN[@]}" -np 4 "$BIN/cod_mpi" < /dev/null 2>&1 | head -1)"
    TESTES=$((TESTES + 1))
    # total = comunicacao + calculo + espera (cada parcela impressa com 6 casas)
    if echo "$SAIDA" | awk '{
            for (i = 1; i <= NF; i++) {
                if ($i == "multiplicacao:") t = $(i+1); if ($i == "comunicacao:") c = $(i+1)
                if ($i == "calculo:") k = $(i+1);       if ($i == "espera:") e = $(i+1)
            }
            d = t - c - k - e; if (d < 0) d = -d
            exit !(e != "" && d < 1e-5) }'; then
        echo "ok    [mpi_tempos] total = comunicacao + calculo + espera"
    else
        echo "FALHA [mpi_tempos] saida sem espera ou parcelas nao somam o total: $SAIDA"
        FALHAS=$((FALHAS + 1))
    fi

    novo_caso mpi_grande
    # A 46341x1 e B 1x46341: C teria 46341^2 > INT_MAX elementos.
    python3 -c "
n = 46341
open('matriz_a.csv', 'w').write('1\n' * n)
open('matriz_b.csv', 'w').write(','.join(['1'] * n) + '\n')"
    TESTES=$((TESTES + 1))
    if timeout 60 "${MPIRUN[@]}" -np 2 "$BIN/cod_mpi" < /dev/null > saida.txt 2>&1; then
        echo "FALHA [mpi_grande] deveria recusar a matriz (contagens int do MPI)"
        FALHAS=$((FALHAS + 1))
    elif grep -q "grande demais" saida.txt; then
        echo "ok    [mpi_grande] recusa matriz grande demais com erro claro"
    else
        echo "FALHA [mpi_grande] saiu com erro, mas sem a mensagem esperada:"
        head -3 saida.txt | sed 's/^/    /'
        FALHAS=$((FALHAS + 1))
    fi
fi

echo
if [ $FALHAS -eq 0 ]; then
    echo "TUDO OK: $TESTES verificacoes (${METODOS[*]:-nenhum metodo})"
    exit 0
fi
echo "$FALHAS de $TESTES verificacoes falharam"
exit 1
