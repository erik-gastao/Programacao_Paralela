/* Gera matriz_a.bin e matriz_b.bin (N x N, inteiros aleatorios) na CPU.

   Versao para maquinas sem GPU NVIDIA. A versao gerar_matriz_gpu (CUDA)
   faz o mesmo na GPU; as duas usam a mesma funcao de sorteio
   (aleatorio.h), entao a mesma semente gera exatamente as mesmas matrizes.

   Uso: gerar_matriz <N> [semente] [minimo maximo]
        sem semente (ou "-"), usa o relogio e imprime a semente usada, para
        repetir; valores inteiros de minimo a maximo (padrao 0 a 99).
   Grava no formato binario (matriz.h) e apaga matriz_a.csv/matriz_b.csv
   antigos da pasta, para nao haver duvida sobre qual entrada vale. */

#define _POSIX_C_SOURCE 200809L

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "matriz.h"
#include "aleatorio.h"

/* Relogio monotonico (nao volta para tras se o horario do sistema mudar). */
static double agora(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec / 1e9;
}

int main(int argc, char *argv[]) {
    /* N limitado a 46340 porque N*N tem de caber num int32 do cabecalho. */
    if (argc < 2) {
        fprintf(stderr, "Uso: %s <N> [semente] [minimo maximo]\n", argv[0]);
        return 1;
    }
    char *fim;
    long n = strtol(argv[1], &fim, 10);
    if (*fim != '\0' || n < 1 || n > 46340) {
        fprintf(stderr, "Erro: N invalido '%s' (use um inteiro de 1 a 46340)\n", argv[1]);
        return 1;
    }
    unsigned long long semente = (argc > 2 && strcmp(argv[2], "-") != 0)
                                     ? strtoull(argv[2], NULL, 10)
                                     : (unsigned long long)time(NULL);
    long long minimo = VALOR_MINIMO_PADRAO, maximo = VALOR_MAXIMO_PADRAO;
    if (argc > 4) {
        minimo = strtoll(argv[3], NULL, 10);
        maximo = strtoll(argv[4], NULL, 10);
    }
    if (maximo < minimo) {
        fprintf(stderr, "Erro: maximo (%lld) menor que minimo (%lld)\n", maximo, minimo);
        return 1;
    }

    /* Um vetor so, reaproveitado para A e depois para B. */
    size_t total = (size_t)n * (size_t)n;
    double *v = malloc(total * sizeof(double));
    if (!v) { fprintf(stderr, "Erro: sem memoria para %ldx%ld\n", n, n); return 1; }

    const char *nomes[2] = {"matriz_a.bin", "matriz_b.bin"};
    double t_geracao = 0, t_escrita = 0;
    for (int m = 0; m < 2; m++) {          /* m = 0: matriz A, m = 1: matriz B */
        double t0 = agora();
        /* Mesmo calculo que cada thread do kernel da GPU faz, aqui num laco:
           por isso as duas versoes geram matrizes identicas. */
        for (size_t x = 0; x < total; x++) v[x] = valor_aleatorio(semente, m, x, minimo, maximo);
        double t1 = agora();
        escrever_contiguo_bin(nomes[m], v, (int)n, (int)n);
        t_geracao += t1 - t0;
        t_escrita += agora() - t1;
    }
    free(v);
    /* CSVs antigos sairiam vencedores se fossem mais novos que os .bin
       (ler_entrada usa o mais recente): apaga para nao haver duvida. */
    remove("matriz_a.csv");
    remove("matriz_b.csv");

    printf("Gerador (CPU): matriz_a.bin e matriz_b.bin %ldx%ld, valores %lld a %lld, semente %llu "
           "| geracao: %.6f s | escrita: %.6f s\n",
           n, n, minimo, maximo, semente, t_geracao, t_escrita);
    return 0;
}
