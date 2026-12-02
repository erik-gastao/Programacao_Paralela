/* _POSIX_C_SOURCE: libera clock_gettime/CLOCK_MONOTONIC no <time.h>. */
#define _POSIX_C_SOURCE 200809L

/* Multiplicacao paralela C = A x B com OpenMP (diretivas de compilador).

   Os avisos no main mostram onde cada trecho comeca e termina:
     INICIO/FIM TRECHO SEQUENCIAL -> so a thread principal executa;
     INICIO/FIM TRECHO PARALELO   -> o time de threads executa ao mesmo
                                     tempo (blocos '#pragma omp parallel').

   Ordem dos trechos no main:
     1. SEQUENCIAL: le A e B, valida, aloca C, define numero de threads;
     2. PARALELO:   calculo ('#pragma omp parallel' + 'omp for');
     3. SEQUENCIAL: para o relogio, imprime o tempo, divide as partes;
     4. PARALELO:   escrita ('#pragma omp parallel for', uma parte por thread);
     5. SEQUENCIAL: concatena as partes e libera memoria.

   Diferenca para fork/pthreads: nao ha criacao, divisao nem join manuais.
   O compilador (gcc -fopenmp) e o runtime do OpenMP criam as threads,
   repartem as iteracoes e esperam todas no fim da regiao. Variaveis
   declaradas fora da regiao (a, b, c) sao COMPARTILHADAS por padrao;
   variaveis declaradas dentro (i, j, k, valor_a) sao PRIVADAS de cada
   thread. Cada thread escreve em linhas distintas de C: sem lock. */

#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <omp.h>
#include "matriz.h"

/* Faixa de linhas [inicio, fim) de uma parte do arquivo de saida. */
typedef struct {
    int inicio;
    int fim;
} Bloco;

/* Divide 'total_linhas' em 'num_blocos' blocos contiguos, distribuindo o
   resto entre os primeiros. Usada pra dar um arquivo de parte por thread na
   escrita. O schedule(static) do calculo tambem faz blocos contiguos, mas o
   padrao OpenMP deixa a distribuicao do resto a criterio da implementacao
   (no GCC coincide com esta); a escrita nao depende disso, so le C pronta. */
static void dividir_em_blocos(int total_linhas, int num_blocos, Bloco *blocos) {
    int linhas_por_bloco = total_linhas / num_blocos;
    int resto = total_linhas % num_blocos;
    int linha_atual = 0;
    for (int p = 0; p < num_blocos; p++) {
        int tamanho = linhas_por_bloco + (p < resto ? 1 : 0);
        blocos[p].inicio = linha_atual;
        blocos[p].fim = linha_atual + tamanho;
        linha_atual = blocos[p].fim;
    }
}

int main(int argc, char *argv[]) {
    /* >>>>>>>>>> INICIO TRECHO SEQUENCIAL <<<<<<<<<< */

    /* Numero de threads: pedido no terminal (ou primeiro argumento);
       Enter vazio usa o padrao do OpenMP (uma por nucleo). */
    int num_threads = ler_num_workers(argc, argv, "threads", omp_get_max_threads());

    /* Leitura das entradas (fora da medicao de tempo). */
    Matriz a = ler_matriz_csv("matriz_a.csv");
    Matriz b = ler_matriz_csv("matriz_b.csv");

    if (a.colunas != b.linhas) {
        fprintf(stderr,
                "Erro: matrizes incompativeis (A e %dx%d, B e %dx%d)\n",
                a.linhas, a.colunas, b.linhas, b.colunas);
        liberar_matriz(a);
        liberar_matriz(b);
        return 1;
    }

    /* Aloca C; e compartilhada por todas as threads do time. */
    Matriz c = {a.linhas, b.colunas, NULL};
    c.dados = malloc(c.linhas * sizeof(double *));
    for (int i = 0; i < c.linhas; i++) {
        c.dados[i] = malloc(c.colunas * sizeof(double));
    }

    /* Mais threads que linhas deixaria threads sem trabalho: limita. */
    if (num_threads > c.linhas) num_threads = c.linhas;
    /* Define quantas threads as proximas regioes 'parallel' vao criar. */
    omp_set_num_threads(num_threads);

    int threads_usadas = 1;
    /* Le a topologia de CPU uma vez, fora da medicao de tempo. */
    preparar_afinidade();

    struct timespec inicio, fim;
    clock_gettime(CLOCK_MONOTONIC, &inicio);

    /* >>>>>>>>>> FIM TRECHO SEQUENCIAL <<<<<<<<<<<<< */

    /* >>>>>>>>>> INICIO TRECHO PARALELO <<<<<<<<<<<< */

    /* Calculo. '#pragma omp parallel': o bloco { } abaixo e executado por
       TODAS as threads do time ao mesmo tempo. */
    #pragma omp parallel
    {
        /* Cada thread se trava no seu nucleo antes de calcular, como no
           pthreads e no fork. omp_get_thread_num() = id 0..N-1 da thread. */
        fixar_worker(omp_get_thread_num());

        /* '#pragma omp for' reparte as iteracoes do laco 'i' entre as
           threads do time (cada iteracao e executada por exatamente uma).
           schedule(static) sem chunk: divide as linhas em blocos contiguos,
           um por thread -- mesma estrategia de divisao usada no fork e no pthreads.
           No fim do 'for' ha barreira implicita: ninguem sai antes de todos. */
        #pragma omp for schedule(static)
        for (int i = 0; i < c.linhas; i++) {
            /* Numero real de threads do time (pode ser menor que o pedido se
               OMP_DYNAMIC/OMP_THREAD_LIMIT estiverem ativos). So a thread que
               pega a linha 0 escreve, e a leitura e depois da barreira. */
            if (i == 0) threads_usadas = omp_get_num_threads();

            /* C veio de malloc (lixo): zera a linha i antes de acumular. */
            for (int j = 0; j < c.colunas; j++) c.dados[i][j] = 0.0;
            /* Ordem i-k-j: c[i][*] += a[i][k] * b[k][*] */
            for (int k = 0; k < a.colunas; k++) {
                double valor_a = a.dados[i][k];
                for (int j = 0; j < c.colunas; j++) {
                    c.dados[i][j] += valor_a * b.dados[k][j];
                }
            }
        }
    }   /* fim da regiao paralela: so a thread principal continua daqui */

    /* >>>>>>>>>> FIM TRECHO PARALELO <<<<<<<<<<<<<<< */

    /* >>>>>>>>>> INICIO TRECHO SEQUENCIAL <<<<<<<<<< */

    clock_gettime(CLOCK_MONOTONIC, &fim);
    double tempo_segundos = (fim.tv_sec - inicio.tv_sec) +
                             (fim.tv_nsec - inicio.tv_nsec) / 1e9;

    printf("OpenMP (%d threads): %dx%d * %dx%d -> tempo de multiplicacao: %.6f s\n",
           threads_usadas, a.linhas, a.colunas, b.linhas, b.colunas, tempo_segundos);
    printf("OpenMP: escrevendo resultado em paralelo...\n");

    /* Divide as linhas em uma parte de arquivo por thread. */
    const char *arquivo_resultado = "resultado_openmp.csv";
    Bloco *blocos = malloc(num_threads * sizeof(Bloco));
    dividir_em_blocos(c.linhas, num_threads, blocos);

    /* >>>>>>>>>> FIM TRECHO SEQUENCIAL <<<<<<<<<<<<< */

    /* >>>>>>>>>> INICIO TRECHO PARALELO <<<<<<<<<<<< */

    /* Escrita. 'parallel for' = cria o time e divide o laco numa unica
       diretiva. O laco tem num_threads iteracoes e o time tem num_threads
       threads: com schedule(static), cada thread grava exatamente uma
       parte p. nome_parte e declarado dentro do laco -> privado de cada
       thread. Barreira implicita no fim: todas as partes gravadas. */
    #pragma omp parallel for schedule(static)
    for (int p = 0; p < num_threads; p++) {
        char nome_parte[64];
        snprintf(nome_parte, sizeof(nome_parte), "%s.part%d", arquivo_resultado, p);
        escrever_bloco_csv(nome_parte, c, blocos[p].inicio, blocos[p].fim);
    }

    /* >>>>>>>>>> FIM TRECHO PARALELO <<<<<<<<<<<<<<< */

    /* >>>>>>>>>> INICIO TRECHO SEQUENCIAL <<<<<<<<<< */

    /* Junta part0, part1, ... na ordem e apaga as partes. */
    concatenar_partes_csv(arquivo_resultado, arquivo_resultado, num_threads);

    printf("OpenMP: resultado escrito em '%s'\n", arquivo_resultado);

    free(blocos);
    liberar_matriz(a);
    liberar_matriz(b);
    liberar_matriz(c);
    return 0;

    /* >>>>>>>>>> FIM TRECHO SEQUENCIAL <<<<<<<<<<<<< */
}
