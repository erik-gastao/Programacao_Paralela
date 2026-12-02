/* _POSIX_C_SOURCE: libera clock_gettime/CLOCK_MONOTONIC no <time.h>. */
#define _POSIX_C_SOURCE 200809L

/* Multiplicacao sequencial C = A x B (baseline).

   PROGRAMA TODO SEQUENCIAL: um unico processo, uma unica thread, percorre
   todas as linhas de C. Nao ha nenhum trecho paralelo aqui.

   Os avisos "TRECHO PARALELIZADO NAS OUTRAS VERSOES" marcam o que
   cod_fork.c, cod_pthreads.c e cod_openmp.c executam em paralelo
   (calculo e escrita). O resto e sequencial em todas as versoes.

   Serve de referencia de tempo (speedup = tempo_sequencial /
   tempo_paralelo) e de referencia de resultado para o comparador
   (resultado_sequencial.csv).

   Fluxo:
     1. le matriz_a.csv e matriz_b.csv (fora da medicao de tempo);
     2. confere se A.colunas == B.linhas;
     3. trava o processo no nucleo 0 (afinidade);
     4. mede so o tempo de multiplicar();
     5. grava o resultado em resultado_sequencial.csv (fora da medicao). */

#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include "matriz.h"

/* Nucleo do calculo: um unico laco 'i' percorre TODAS as linhas de C.
   E exatamente este laco que as versoes paralelas dividem em blocos de
   linhas, um bloco por processo/thread.

   Ordem de laco i-k-j: percorre b.dados[k] e c.dados[i] sequencialmente
   na memoria, o que e mais eficiente em cache que o i-j-k classico. */
static Matriz multiplicar(Matriz a, Matriz b) {
    /* C tem as linhas de A e as colunas de B. */
    Matriz c = {a.linhas, b.colunas, NULL};
    /* Vetor de ponteiros: uma entrada por linha de C. */
    c.dados = malloc(c.linhas * sizeof(double *));
    for (int i = 0; i < c.linhas; i++) {
        /* calloc ja zera a linha: c[i][j] comeca em 0 para o acumulo. */
        c.dados[i] = calloc(c.colunas, sizeof(double));
        for (int k = 0; k < a.colunas; k++) {
            /* a[i][k] fica fixo no laco interno: le uma vez so. */
            double valor_a = a.dados[i][k];
            /* Soma a contribuicao a[i][k] * (linha k de B) na linha i de C.
               Ao fim dos k, c[i][j] = soma_k a[i][k] * b[k][j]. */
            for (int j = 0; j < c.colunas; j++) {
                c.dados[i][j] += valor_a * b.dados[k][j];
            }
        }
    }
    return c;
}

int main(void) {
    /* Leitura das entradas (I/O, fora do tempo medido). */
    Matriz a = ler_matriz_csv("matriz_a.csv");
    Matriz b = ler_matriz_csv("matriz_b.csv");

    /* Produto so existe se colunas de A == linhas de B. */
    if (a.colunas != b.linhas) {
        fprintf(stderr,
                "Erro: matrizes incompativeis (A e %dx%d, B e %dx%d)\n",
                a.linhas, a.colunas, b.linhas, b.colunas);
        liberar_matriz(a);
        liberar_matriz(b);
        return 1;
    }

    /* Trava no primeiro nucleo, igual ao worker 0 das versoes paralelas,
       pra o escalonador nao migrar o calculo entre nucleos. */
    preparar_afinidade();
    fixar_worker(0);

    /* Medicao de tempo: CLOCK_MONOTONIC nao sofre ajuste de relogio do
       sistema; mede so a multiplicacao. */
    struct timespec inicio, fim;
    clock_gettime(CLOCK_MONOTONIC, &inicio);

    /* >>>>> INICIO TRECHO PARALELIZADO NAS OUTRAS VERSOES (calculo) <<<<< */
    Matriz c = multiplicar(a, b);
    /* >>>>> FIM TRECHO PARALELIZADO NAS OUTRAS VERSOES (calculo) <<<<<<<< */

    clock_gettime(CLOCK_MONOTONIC, &fim);

    /* Diferenca em segundos (parte inteira + nanossegundos / 1e9). */
    double tempo_segundos = (fim.tv_sec - inicio.tv_sec) +
                             (fim.tv_nsec - inicio.tv_nsec) / 1e9;

    printf("Sequencial: %dx%d * %dx%d -> tempo de multiplicacao: %.6f s\n",
           a.linhas, a.colunas, b.linhas, b.colunas, tempo_segundos);
    printf("Sequencial: escrevendo resultado...\n");

    /* >>>>> INICIO TRECHO PARALELIZADO NAS OUTRAS VERSOES (escrita) <<<<< */
    /* Escrita do resultado inteiro num unico arquivo. */
    escrever_matriz_csv("resultado_sequencial.csv", c);
    /* >>>>> FIM TRECHO PARALELIZADO NAS OUTRAS VERSOES (escrita) <<<<<<<< */

    printf("Sequencial: resultado escrito em 'resultado_sequencial.csv'\n");

    /* Libera as tres matrizes (cada linha + vetor de ponteiros). */
    liberar_matriz(a);
    liberar_matriz(b);
    liberar_matriz(c);
    return 0;
}
