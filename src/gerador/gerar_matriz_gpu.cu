/* Gera matriz_a.bin e matriz_b.bin (N x N, inteiros aleatorios) na GPU.

   Uma thread por elemento: com N = 10000 sao 100 milhoes de threads por
   matriz, cada uma calculando o seu valor sozinha a partir de (semente,
   matriz, indice) (ver aleatorio.h). O sorteio leva milissegundos; o que
   sobra e copiar para a CPU e gravar o arquivo binario.

   A versao gerar_matriz (CPU) usa a mesma funcao de sorteio: mesma semente,
   mesmas matrizes, com ou sem GPU.

   Uso: gerar_matriz_gpu <N> [semente] [minimo maximo]
        sem semente (ou "-"), usa o relogio e imprime a semente usada, para
        repetir; valores inteiros de minimo a maximo (padrao 0 a 99).
   Grava no formato binario (matriz.h) e apaga matriz_a.csv/matriz_b.csv
   antigos da pasta. */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

extern "C" {
#include "matriz.h"
}
#include "aleatorio.h"

#define CHECAR(chamada)                                                        \
    do {                                                                       \
        cudaError_t erro_ = (chamada);                                         \
        if (erro_ != cudaSuccess) {                                            \
            fprintf(stderr, "Erro CUDA em %s:%d: %s\n", __FILE__, __LINE__,    \
                    cudaGetErrorString(erro_));                                \
            exit(1);                                                           \
        }                                                                      \
    } while (0)

/* Blocos de 256 threads em uma dimensao: a matriz e vista como um vetor de
   N*N posicoes (row-major), e a thread x sorteia a posicao x. */
#define THREADS_POR_BLOCO 256

/* >>>>>>>>>> KERNEL (uma thread por elemento) <<<<<<<<<< */
/* Cada thread calcula o indice global x do seu elemento (bloco * tamanho do
   bloco + posicao no bloco) e sorteia so ele. Nao ha comunicacao nem
   sincronizacao entre threads: o valor depende so de (semente, matriz, x).
   Threads que sobram no ultimo bloco (x >= total) nao fazem nada. */
__global__ void sortear(double *v, size_t total, unsigned long long semente, int matriz,
                        long long minimo, long long maximo) {
    size_t x = (size_t)blockIdx.x * blockDim.x + threadIdx.x;
    if (x < total) v[x] = valor_aleatorio(semente, matriz, x, minimo, maximo);
}

int main(int argc, char *argv[]) {
    /* >>>>>>>>>> TRECHO SEQUENCIAL (CPU): argumentos e alocacao <<<<<<<<<< */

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

    /* Um vetor na CPU e um na GPU, reaproveitados para A e depois para B
       (uma matriz por vez: metade da memoria). */
    size_t total = (size_t)n * (size_t)n;
    double *v_host = (double *)malloc(total * sizeof(double));
    if (!v_host) { fprintf(stderr, "Erro: sem memoria para %ldx%ld\n", n, n); return 1; }
    double *v_gpu;
    CHECAR(cudaMalloc(&v_gpu, total * sizeof(double)));

    /* Eventos CUDA medem o tempo na propria GPU: e0 -> e1 = sorteio,
       e1 -> e2 = copia GPU -> CPU. Grade 1D com blocos suficientes para
       cobrir os N*N elementos (arredonda para cima). */
    cudaEvent_t e0, e1, e2;
    CHECAR(cudaEventCreate(&e0)); CHECAR(cudaEventCreate(&e1)); CHECAR(cudaEventCreate(&e2));
    unsigned int blocos = (unsigned int)((total + THREADS_POR_BLOCO - 1) / THREADS_POR_BLOCO);

    const char *nomes[2] = {"matriz_a.bin", "matriz_b.bin"};
    double t_geracao = 0, t_copia = 0, t_escrita = 0;
    for (int m = 0; m < 2; m++) {          /* m = 0: matriz A, m = 1: matriz B */
        /* >>>>> TRECHO PARALELO NA GPU: N*N threads sorteando ao mesmo tempo <<<<< */
        CHECAR(cudaEventRecord(e0));
        sortear<<<blocos, THREADS_POR_BLOCO>>>(v_gpu, total, semente, m, minimo, maximo);
        CHECAR(cudaGetLastError());
        CHECAR(cudaEventRecord(e1));
        /* >>>>> FIM TRECHO PARALELO <<<<< */
        /* Traz a matriz para a CPU (cudaMemcpy espera o kernel terminar). */
        CHECAR(cudaMemcpy(v_host, v_gpu, total * sizeof(double), cudaMemcpyDeviceToHost));
        CHECAR(cudaEventRecord(e2));
        CHECAR(cudaEventSynchronize(e2));
        float ms_geracao, ms_copia;
        CHECAR(cudaEventElapsedTime(&ms_geracao, e0, e1));
        CHECAR(cudaEventElapsedTime(&ms_copia, e1, e2));
        t_geracao += ms_geracao / 1e3;
        t_copia += ms_copia / 1e3;

        /* Gravacao em binario: um fwrite do vetor inteiro (ver matriz.c). */
        struct timespec t0, t1;
        clock_gettime(CLOCK_MONOTONIC, &t0);
        escrever_contiguo_bin(nomes[m], v_host, (int)n, (int)n);
        clock_gettime(CLOCK_MONOTONIC, &t1);
        t_escrita += (t1.tv_sec - t0.tv_sec) + (t1.tv_nsec - t0.tv_nsec) / 1e9;
    }
    CHECAR(cudaFree(v_gpu));
    free(v_host);
    /* CSVs antigos sairiam vencedores se fossem mais novos que os .bin
       (ler_entrada usa o mais recente): apaga para nao haver duvida. */
    remove("matriz_a.csv");
    remove("matriz_b.csv");

    printf("Gerador (GPU): matriz_a.bin e matriz_b.bin %ldx%ld, valores %lld a %lld, semente %llu "
           "| geracao: %.6f s | copia_d2h: %.6f s | escrita: %.6f s\n",
           n, n, minimo, maximo, semente, t_geracao, t_copia, t_escrita);
    return 0;
}
