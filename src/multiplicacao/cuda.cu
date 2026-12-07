/* Multiplicacao paralela C = A x B na GPU com CUDA.

   Modelo de execucao (diferente de fork/pthreads/OpenMP/MPI, que usam
   poucas dezenas de workers): a GPU executa MILHARES de threads de uma vez.
   Aqui ha UMA THREAD POR ELEMENTO de C, ou seja, N*N threads (16 milhoes
   com N = 4000). Elas ficam agrupadas em BLOCOS de b x b threads (b = 8, 16
   ou 32 -> 64, 256 ou 1024 threads por bloco) e os blocos formam uma GRADE
   que cobre a matriz inteira. A GPU distribui os blocos pelos seus SMs
   (34 na RTX 2060 12 GB, 64 CUDA cores cada = 2176 cores) e, quando um bloco
   termina, outro entra no lugar. O tamanho do bloco nao muda o total de
   threads; muda a ocupacao dos SMs e o reuso da memoria compartilhada.

   Dois kernels:
     ingenuo -> cada thread le a linha de A e a coluna de B direto da memoria
                global (lenta); cada elemento e lido N vezes por threads
                diferentes;
     tiling  -> o bloco carrega "ladrilhos" b x b de A e de B na memoria
                COMPARTILHADA (rapida, dividida pelo bloco) e cada elemento
                carregado e reaproveitado por b threads.

   Tempo medido (cudaEvent): copia host->device + kernel + copia
   device->host. As copias contam porque a CPU precisa enviar A e B e
   receber C; sao o custo que a GPU "paga" para ser usada, e ficam
   impressas separadas para a analise de gargalo. Fora do tempo: leitura e
   escrita dos arquivos, alocacao na GPU e o "aquecimento" (a primeira chamada de
   um kernel carrega o modulo na GPU; um lancamento de 1 bloco antes de
   medir tira esse custo unico da medicao).

   Precisao: double (padrao, a mesma das outras versoes, resultado em
   resultado_cuda.bin e conferido pelo comparador) ou float. A RTX 2060 faz
   conta em float 32x mais rapido que em double (64 unidades FP32 por SM
   contra 2 FP64), entao o float mostra o que a GPU consegue quando o FP64
   nao e o gargalo. Custo: float tem 24 bits de mantissa e so representa
   inteiros exatos ate 2^24 (~16,7 milhoes); com entradas 0..99 isso vale
   ate N ~ 1700, acima disso o resultado tem arredondamento. Por isso o
   float grava em resultado_cuda_float.bin, que o comparador NAO confere.
   A conversao double <-> float fica fora do tempo, como a leitura do arquivo.

   Uso: cod_cuda [bloco] [kernel] [precisao]
        bloco = 8|16|32 (padrao 16), kernel = ingenuo|tiling (padrao tiling),
        precisao = double|float (padrao double) */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

extern "C" {
#include "matriz.h"
}

/* Aborta com a mensagem do CUDA se uma chamada falhar. */
#define CHECAR(chamada)                                                        \
    do {                                                                       \
        cudaError_t erro_ = (chamada);                                         \
        if (erro_ != cudaSuccess) {                                            \
            fprintf(stderr, "Erro CUDA em %s:%d: %s\n", __FILE__, __LINE__,    \
                    cudaGetErrorString(erro_));                                \
            exit(1);                                                           \
        }                                                                      \
    } while (0)

/* >>>>>>>>>> KERNEL (roda na GPU, uma thread por elemento de C) <<<<<<<<<< */

/* Kernel ingenuo. A, B e C sao vetores row-major (elemento [i][j] em
   i * colunas + j). A thread (blockIdx, threadIdx) calcula c[i][j]; threads
   da borda (quando N nao e multiplo do bloco) sobram e saem sem fazer nada. */
template <typename T>
__global__ void kernel_ingenuo(const T *A, const T *B, T *C,
                               int n_linhas, int n_meio, int n_colunas) {
    int i = blockIdx.y * blockDim.y + threadIdx.y;
    int j = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n_linhas && j < n_colunas) {
        T soma = 0;
        for (int k = 0; k < n_meio; k++) {
            soma += A[(size_t)i * n_meio + k] * B[(size_t)k * n_colunas + j];
        }
        C[(size_t)i * n_colunas + j] = soma;
    }
}

/* Kernel com memoria compartilhada (tiling). A memoria compartilhada
   dinamica tem 2 * b * b elementos do tipo T: um ladrilho de A e um de B. O laco 't'
   percorre os ladrilhos ao longo de k; cada thread carrega UM elemento de
   cada ladrilho (0 fora da matriz, para a borda nao quebrar a soma),
   espera o bloco todo (__syncthreads) e so entao calcula. A 2a barreira
   impede que alguem sobrescreva o ladrilho antes de todos terminarem de
   usa-lo. A soma percorre k em ordem crescente, como o sequencial. */
template <typename T>
__global__ void kernel_tiling(const T *A, const T *B, T *C,
                              int n_linhas, int n_meio, int n_colunas) {
    /* extern __shared__ nao pode ser template: declara em bytes e converte. */
    extern __shared__ unsigned char memoria_bruta[];
    T *memoria = reinterpret_cast<T *>(memoria_bruta);
    const int b = blockDim.x;                  /* bloco quadrado b x b */
    T *ladrilho_a = memoria;
    T *ladrilho_b = memoria + b * b;

    int i = blockIdx.y * b + threadIdx.y;
    int j = blockIdx.x * b + threadIdx.x;
    T soma = 0;

    int ladrilhos = (n_meio + b - 1) / b;
    for (int t = 0; t < ladrilhos; t++) {
        int col_a = t * b + threadIdx.x;       /* coluna de A que esta thread carrega */
        int lin_b = t * b + threadIdx.y;       /* linha de B que esta thread carrega */
        ladrilho_a[threadIdx.y * b + threadIdx.x] =
            (i < n_linhas && col_a < n_meio) ? A[(size_t)i * n_meio + col_a] : T(0);
        ladrilho_b[threadIdx.y * b + threadIdx.x] =
            (lin_b < n_meio && j < n_colunas) ? B[(size_t)lin_b * n_colunas + j] : T(0);
        __syncthreads();

        for (int k = 0; k < b; k++) {
            soma += ladrilho_a[threadIdx.y * b + k] * ladrilho_b[k * b + threadIdx.x];
        }
        __syncthreads();
    }
    if (i < n_linhas && j < n_colunas) C[(size_t)i * n_colunas + j] = soma;
}

/* >>>>>>>>>> FIM KERNEL <<<<<<<<<< */

template <typename T>
static void lancar(int tiling, dim3 grade, dim3 bloco, const T *A, const T *B,
                   T *C, int n_linhas, int n_meio, int n_colunas) {
    if (tiling) {
        size_t compartilhada = 2 * (size_t)bloco.x * bloco.x * sizeof(T);
        kernel_tiling<T><<<grade, bloco, compartilhada>>>(A, B, C, n_linhas, n_meio, n_colunas);
    } else {
        kernel_ingenuo<T><<<grade, bloco>>>(A, B, C, n_linhas, n_meio, n_colunas);
    }
    CHECAR(cudaGetLastError());   /* erro de configuracao do lancamento */
}

/* Matriz (vetor de ponteiros, double) -> vetor contiguo do tipo T. */
template <typename T>
static T *para_tipo(Matriz m) {
    T *v = (T *)malloc((size_t)m.linhas * m.colunas * sizeof(T));
    if (!v) return NULL;
    for (int i = 0; i < m.linhas; i++)
        for (int j = 0; j < m.colunas; j++)
            v[(size_t)i * m.colunas + j] = (T)m.dados[i][j];
    return v;
}

/* Copia, calcula e mede na precisao T (double ou float); grava 'arquivo'. */
template <typename T>
static void multiplicar_na_gpu(Matriz a, Matriz b_mat, int b, int tiling,
                               const char *nome_kernel, const char *nome_precisao,
                               const char *arquivo) {
    const int n_linhas = a.linhas, n_meio = a.colunas, n_colunas = b_mat.colunas;

    /* >>>>>>>>>> INICIO TRECHO SEQUENCIAL (CPU, fora da medicao) <<<<<<<<<< */

    /* A GPU recebe vetores contiguos, nao vetores de ponteiros. Em float, a
       conversao double -> float acontece aqui. */
    T *a_host = para_tipo<T>(a), *b_host = para_tipo<T>(b_mat);
    T *c_host = (T *)malloc((size_t)n_linhas * n_colunas * sizeof(T));
    if (!a_host || !b_host || !c_host) { fprintf(stderr, "Erro: sem memoria\n"); exit(1); }

    /* Cria o contexto CUDA e aloca na GPU (fora da medicao). */
    CHECAR(cudaFree(0));
    T *a_gpu, *b_gpu, *c_gpu;
    CHECAR(cudaMalloc(&a_gpu, (size_t)n_linhas * n_meio * sizeof(T)));
    CHECAR(cudaMalloc(&b_gpu, (size_t)n_meio * n_colunas * sizeof(T)));
    CHECAR(cudaMalloc(&c_gpu, (size_t)n_linhas * n_colunas * sizeof(T)));

    /* Grade: blocos suficientes para cobrir C (arredonda para cima). */
    dim3 bloco(b, b);
    dim3 grade((n_colunas + b - 1) / b, (n_linhas + b - 1) / b);
    long long total_threads = (long long)grade.x * grade.y * b * b;

    /* Aquecimento: lanca 1 bloco para carregar o modulo do kernel na GPU. */
    lancar(tiling, dim3(1, 1), bloco, a_gpu, b_gpu, c_gpu, n_linhas, n_meio, n_colunas);
    CHECAR(cudaDeviceSynchronize());

    cudaEvent_t e0, e1, e2, e3;
    CHECAR(cudaEventCreate(&e0)); CHECAR(cudaEventCreate(&e1));
    CHECAR(cudaEventCreate(&e2)); CHECAR(cudaEventCreate(&e3));

    /* >>>>>>>>>> FIM TRECHO SEQUENCIAL <<<<<<<<<<<<< */

    /* >>>>>>>>>> INICIO TRECHO MEDIDO (CPU <-> GPU + calculo na GPU) <<<<<<<<<< */

    CHECAR(cudaEventRecord(e0));
    CHECAR(cudaMemcpy(a_gpu, a_host, (size_t)n_linhas * n_meio * sizeof(T), cudaMemcpyHostToDevice));
    CHECAR(cudaMemcpy(b_gpu, b_host, (size_t)n_meio * n_colunas * sizeof(T), cudaMemcpyHostToDevice));
    CHECAR(cudaEventRecord(e1));

    /* >>>>> TRECHO PARALELO NA GPU: milhares de threads <<<<< */
    lancar(tiling, grade, bloco, a_gpu, b_gpu, c_gpu, n_linhas, n_meio, n_colunas);
    CHECAR(cudaEventRecord(e2));
    /* >>>>> FIM TRECHO PARALELO <<<<< */

    CHECAR(cudaMemcpy(c_host, c_gpu, (size_t)n_linhas * n_colunas * sizeof(T), cudaMemcpyDeviceToHost));
    CHECAR(cudaEventRecord(e3));
    CHECAR(cudaEventSynchronize(e3));

    /* >>>>>>>>>> FIM TRECHO MEDIDO <<<<<<<<<<<<< */

    float ms_h2d, ms_kernel, ms_d2h;
    CHECAR(cudaEventElapsedTime(&ms_h2d, e0, e1));
    CHECAR(cudaEventElapsedTime(&ms_kernel, e1, e2));
    CHECAR(cudaEventElapsedTime(&ms_d2h, e2, e3));
    double h2d = ms_h2d / 1e3, kernel = ms_kernel / 1e3, d2h = ms_d2h / 1e3;

    printf("CUDA: %dx%d * %dx%d (bloco %dx%d, kernel %s, precisao %s, grade %ux%u, %lld threads) "
           "-> tempo de multiplicacao: %.6f s | copia_h2d: %.6f s | kernel: %.6f s "
           "| copia_d2h: %.6f s\n",
           n_linhas, n_meio, n_meio, n_colunas, b, b, nome_kernel, nome_precisao, grade.x, grade.y,
           total_threads, h2d + kernel + d2h, h2d, kernel, d2h);
    printf("CUDA: escrevendo resultado...\n");

    /* C volta para double so para gravar o arquivo (fora da medicao). */
    double *c_double = (double *)malloc((size_t)n_linhas * n_colunas * sizeof(double));
    if (!c_double) { fprintf(stderr, "Erro: sem memoria\n"); exit(1); }
    for (size_t x = 0; x < (size_t)n_linhas * n_colunas; x++) c_double[x] = (double)c_host[x];
    escrever_contiguo_bin(arquivo, c_double, n_linhas, n_colunas);
    printf("CUDA: resultado escrito em '%s'\n", arquivo);
    free(c_double);
    free(a_host); free(b_host); free(c_host);
    CHECAR(cudaFree(a_gpu)); CHECAR(cudaFree(b_gpu)); CHECAR(cudaFree(c_gpu));
}

int main(int argc, char *argv[]) {
    int b = 16;
    const char *nome_kernel = "tiling";
    if (argc > 1) {
        b = atoi(argv[1]);
        if (b != 8 && b != 16 && b != 32) {
            fprintf(stderr, "Erro: bloco invalido '%s' (use 8, 16 ou 32)\n", argv[1]);
            return 1;
        }
    }
    if (argc > 2) {
        nome_kernel = argv[2];
        if (strcmp(nome_kernel, "ingenuo") != 0 && strcmp(nome_kernel, "tiling") != 0) {
            fprintf(stderr, "Erro: kernel invalido '%s' (use ingenuo ou tiling)\n", nome_kernel);
            return 1;
        }
    }
    const char *nome_precisao = "double";
    if (argc > 3) {
        nome_precisao = argv[3];
        if (strcmp(nome_precisao, "double") != 0 && strcmp(nome_precisao, "float") != 0) {
            fprintf(stderr, "Erro: precisao invalida '%s' (use double ou float)\n", nome_precisao);
            return 1;
        }
    }
    int tiling = strcmp(nome_kernel, "tiling") == 0;
    int em_float = strcmp(nome_precisao, "float") == 0;

    /* Leitura das entradas (fora da medicao de tempo). */
    Matriz a = ler_entrada("matriz_a");
    Matriz b_mat = ler_entrada("matriz_b");
    if (a.colunas != b_mat.linhas) {
        fprintf(stderr, "Erro: matrizes incompativeis (A e %dx%d, B e %dx%d)\n",
                a.linhas, a.colunas, b_mat.linhas, b_mat.colunas);
        liberar_matriz(a);
        liberar_matriz(b_mat);
        return 1;
    }

    if (em_float)
        multiplicar_na_gpu<float>(a, b_mat, b, tiling, nome_kernel, nome_precisao,
                                  "resultado_cuda_float.bin");
    else
        multiplicar_na_gpu<double>(a, b_mat, b, tiling, nome_kernel, nome_precisao,
                                   "resultado_cuda.bin");

    liberar_matriz(a);
    liberar_matriz(b_mat);
    return 0;
}
