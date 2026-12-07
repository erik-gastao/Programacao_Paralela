#define _POSIX_C_SOURCE 200809L

/* Comparador sequencial (baseline do comparador).

   PROGRAMA TODO SEQUENCIAL: um unico processo/thread compara todas as
   linhas. Nao ha nenhum trecho paralelo aqui. O aviso "TRECHO
   PARALELIZADO NAS OUTRAS VERSOES" marca a comparacao, que
   comp_fork/comp_pthreads/comp_openmp executam em paralelo.

   Mesma tarefa de comp_fork/comp_pthreads/comp_openmp: toma
   resultado_sequencial.bin como referencia e compara os outros resultados
   contra ele, celula a celula, com o mesmo criterio e o mesmo relatorio
   (comparador.c). A diferenca e que aqui nao ha divisao em blocos: uma
   unica chamada a comparar_linhas percorre todas as linhas. Serve de
   referencia de tempo para os comparadores paralelos, assim como
   cod_sequencial.c serve para a multiplicacao. */

#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include "comparador.h"

int main(void) {
    /* Le referencia + resultados dos 5 metodos (fora da medicao de tempo). */
    Resultado resultados[NUM_METODOS];
    Matriz referencia = carregar_resultados(resultados);

    Contagem total[NUM_METODOS];

    /* Mede so a comparacao: um "bloco" unico = linhas [0, total). */
    struct timespec inicio, fim;
    clock_gettime(CLOCK_MONOTONIC, &inicio);

    /* >>>>> INICIO TRECHO PARALELIZADO NAS OUTRAS VERSOES (comparacao) <<<<< */
    comparar_linhas(referencia, resultados, 0, referencia.linhas, total);
    /* >>>>> FIM TRECHO PARALELIZADO NAS OUTRAS VERSOES (comparacao) <<<<<<<< */

    clock_gettime(CLOCK_MONOTONIC, &fim);

    double tempo_segundos = (fim.tv_sec - inicio.tv_sec) +
                             (fim.tv_nsec - inicio.tv_nsec) / 1e9;

    printf("Comparador sequencial: %d resultados %dx%d vs sequencial -> tempo de comparacao: %.6f s\n",
           NUM_METODOS, referencia.linhas, referencia.colunas, tempo_segundos);
    /* Imprime veredito por metodo; codigo 0 = tudo consistente. */
    int codigo = reportar(referencia, resultados, total);

    liberar_resultados(referencia, resultados);
    return codigo;
}
