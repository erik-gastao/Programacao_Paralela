/* _POSIX_C_SOURCE: libera clock_gettime/CLOCK_MONOTONIC e sysconf. */
#define _POSIX_C_SOURCE 200809L

/* Multiplicacao paralela C = A x B com Pthreads (threads POSIX).

   Os avisos no main mostram onde cada trecho comeca e termina:
     INICIO/FIM TRECHO SEQUENCIAL -> so a thread principal executa;
     INICIO/FIM TRECHO PARALELO   -> varias threads executam ao mesmo tempo.

   Ordem dos trechos no main:
     1. SEQUENCIAL: le A e B, valida, aloca C, calcula a divisao das linhas;
     2. PARALELO:   calculo (pthread_create de N threads + pthread_join);
     3. SEQUENCIAL: para o relogio e imprime o tempo;
     4. PARALELO:   escrita (N threads gravam arquivos de parte + join);
     5. SEQUENCIAL: concatena as partes e libera memoria.

   Diferenca para o fork: threads do mesmo processo ja compartilham TODA a
   memoria (A, B, C, vetores de tarefas). Nao precisa de mmap. Cada thread
   recebe um ponteiro para a SUA estrutura de tarefa (argumento void*).
   Como cada thread escreve em linhas distintas de C, nao ha condicao de
   corrida e nao precisa de mutex. */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <pthread.h>
#include "matriz.h"

/* Argumento de cada thread de calculo. Matriz e passada por valor, mas
   so copia {linhas, colunas, ponteiro}: os dados apontados sao os mesmos
   (compartilhados) em todas as threads. */
typedef struct {
    Matriz a;
    Matriz b;
    Matriz c;
    int linha_inicio;
    int linha_fim;
    int indice;   /* numero do worker, define o nucleo onde a thread trava */
} TarefaThread;

/* Argumento de cada thread de escrita. */
typedef struct {
    Matriz c;
    int linha_inicio;
    int linha_fim;
    char nome_arquivo[64];   /* "resultado_pthreads.csv.partT" */
} TarefaEscrita;

/* Funcao executada por CADA thread de calculo (em paralelo).
   Calcula as linhas [linha_inicio, linha_fim) de C = A x B.
   Cada thread escreve em linhas distintas de C: sem necessidade de lock. */
static void *multiplicar_bloco(void *arg) {
    /* pthread_create so passa void*: converte de volta para a tarefa. */
    TarefaThread *tarefa = (TarefaThread *)arg;
    Matriz a = tarefa->a, b = tarefa->b, c = tarefa->c;
    /* Trava esta thread no nucleo do worker 'indice'. */
    fixar_worker(tarefa->indice);

    for (int i = tarefa->linha_inicio; i < tarefa->linha_fim; i++) {
        /* C foi alocada com malloc (lixo): zera a linha antes de acumular.
           Feito aqui (e nao na main) para cada thread tocar so suas linhas. */
        for (int j = 0; j < c.colunas; j++) c.dados[i][j] = 0.0;
        /* Ordem i-k-j: c[i][*] += a[i][k] * b[k][*] */
        for (int k = 0; k < a.colunas; k++) {
            double valor_a = a.dados[i][k];
            for (int j = 0; j < c.colunas; j++) {
                c.dados[i][j] += valor_a * b.dados[k][j];
            }
        }
    }
    return NULL;   /* nada a devolver: o resultado ja esta em C */
}

/* Funcao executada por CADA thread de escrita (em paralelo).
   Cada thread grava suas linhas num arquivo de parte proprio (sem lock);
   as partes sao concatenadas depois na ordem certa. */
static void *escrever_bloco(void *arg) {
    TarefaEscrita *tarefa = (TarefaEscrita *)arg;
    escrever_bloco_csv(tarefa->nome_arquivo, tarefa->c, tarefa->linha_inicio, tarefa->linha_fim);
    return NULL;
}

/* Criacao de thread: a nova thread comeca a rodar funcao(arg)
   imediatamente, em paralelo com quem chamou.
   pthread_create/pthread_join devolvem o codigo de erro em vez de usar
   errno, entao perror() mostraria a mensagem errada: usa strerror(erro). */
static void criar_thread(pthread_t *thread, void *(*funcao)(void *), void *arg) {
    int erro = pthread_create(thread, NULL, funcao, arg);   /* NULL = atributos padrao */
    if (erro != 0) {
        fprintf(stderr, "pthread_create: %s\n", strerror(erro));
        exit(1);
    }
}

/* Join: bloqueia a thread principal ate a thread indicada terminar. */
static void esperar_thread(pthread_t thread) {
    int erro = pthread_join(thread, NULL);   /* NULL = ignora o valor de retorno */
    if (erro != 0) {
        fprintf(stderr, "pthread_join: %s\n", strerror(erro));
        exit(1);
    }
}

int main(int argc, char *argv[]) {
    /* >>>>>>>>>> INICIO TRECHO SEQUENCIAL <<<<<<<<<< */

    /* Numero de threads: pedido no terminal (ou primeiro argumento);
       Enter vazio usa uma por nucleo disponivel. */
    long nucleos = sysconf(_SC_NPROCESSORS_ONLN);
    int num_threads = ler_num_workers(argc, argv, "threads", (nucleos > 0) ? (int)nucleos : 4);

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

    /* Aloca C (linhas x colunas) em memoria comum: as threads ja a
       compartilham por estarem no mesmo processo. */
    Matriz c = {a.linhas, b.colunas, NULL};
    c.dados = malloc(c.linhas * sizeof(double *));
    for (int i = 0; i < c.linhas; i++) {
        c.dados[i] = malloc(c.colunas * sizeof(double));
    }

    /* Mais threads que linhas deixaria threads sem trabalho: limita. */
    if (num_threads > c.linhas) num_threads = c.linhas;

    /* Identificadores das threads e um argumento (tarefa) por thread. */
    pthread_t *threads = malloc(num_threads * sizeof(pthread_t));
    TarefaThread *tarefas = malloc(num_threads * sizeof(TarefaThread));

    /* Divisao em blocos contiguos: os 'resto' primeiros ganham +1 linha. */
    int linhas_por_thread = c.linhas / num_threads;
    int resto = c.linhas % num_threads;
    /* Le a topologia de CPU uma vez, fora da medicao de tempo. */
    preparar_afinidade();

    struct timespec inicio, fim;
    clock_gettime(CLOCK_MONOTONIC, &inicio);

    /* >>>>>>>>>> FIM TRECHO SEQUENCIAL <<<<<<<<<<<<< */

    /* >>>>>>>>>> INICIO TRECHO PARALELO <<<<<<<<<<<< */

    /* Calculo. Para cada thread t, preenche sua tarefa (bloco de linhas) e
       dispara a thread. Todas passam a calcular simultaneamente. */
    int linha_atual = 0;
    for (int t = 0; t < num_threads; t++) {
        int tamanho_bloco = linhas_por_thread + (t < resto ? 1 : 0);
        tarefas[t] = (TarefaThread){
            .a = a, .b = b, .c = c,
            .linha_inicio = linha_atual,
            .linha_fim = linha_atual + tamanho_bloco,
            .indice = t,
        };
        linha_atual += tamanho_bloco;

        /* &tarefas[t]: cada thread recebe ponteiro para a propria tarefa
           (o vetor continua vivo ate o join, entao o ponteiro e valido). */
        criar_thread(&threads[t], multiplicar_bloco, &tarefas[t]);
    }

    /* Espera todas as threads de calculo terminarem.
       Depois deste laco, C esta completa. */
    for (int t = 0; t < num_threads; t++) {
        esperar_thread(threads[t]);
    }

    /* >>>>>>>>>> FIM TRECHO PARALELO <<<<<<<<<<<<<<< */

    /* >>>>>>>>>> INICIO TRECHO SEQUENCIAL <<<<<<<<<< */

    clock_gettime(CLOCK_MONOTONIC, &fim);
    double tempo_segundos = (fim.tv_sec - inicio.tv_sec) +
                             (fim.tv_nsec - inicio.tv_nsec) / 1e9;

    printf("Pthreads (%d threads): %dx%d * %dx%d -> tempo de multiplicacao: %.6f s\n",
           num_threads, a.linhas, a.colunas, b.linhas, b.colunas, tempo_segundos);
    printf("Pthreads: escrevendo resultado em paralelo...\n");

    const char *arquivo_resultado = "resultado_pthreads.csv";
    TarefaEscrita *tarefas_escrita = malloc(num_threads * sizeof(TarefaEscrita));

    /* >>>>>>>>>> FIM TRECHO SEQUENCIAL <<<<<<<<<<<<< */

    /* >>>>>>>>>> INICIO TRECHO PARALELO <<<<<<<<<<<< */

    /* Escrita. Reaproveita a mesma divisao de linhas do calculo: a thread t
       grava as linhas que calculou em "resultado_pthreads.csv.partT". */
    for (int t = 0; t < num_threads; t++) {
        tarefas_escrita[t].c = c;
        tarefas_escrita[t].linha_inicio = tarefas[t].linha_inicio;
        tarefas_escrita[t].linha_fim = tarefas[t].linha_fim;
        snprintf(tarefas_escrita[t].nome_arquivo, sizeof(tarefas_escrita[t].nome_arquivo),
                 "%s.part%d", arquivo_resultado, t);

        /* Reusa o vetor 'threads': as anteriores ja terminaram (join). */
        criar_thread(&threads[t], escrever_bloco, &tarefas_escrita[t]);
    }
    /* Espera todas as partes serem gravadas antes de concatenar. */
    for (int t = 0; t < num_threads; t++) {
        esperar_thread(threads[t]);
    }

    /* >>>>>>>>>> FIM TRECHO PARALELO <<<<<<<<<<<<<<< */

    /* >>>>>>>>>> INICIO TRECHO SEQUENCIAL <<<<<<<<<< */

    /* Junta part0, part1, ... na ordem e apaga as partes. */
    concatenar_partes_csv(arquivo_resultado, arquivo_resultado, num_threads);

    printf("Pthreads: resultado escrito em '%s'\n", arquivo_resultado);

    free(threads);
    free(tarefas);
    free(tarefas_escrita);
    liberar_matriz(a);
    liberar_matriz(b);
    liberar_matriz(c);
    return 0;

    /* >>>>>>>>>> FIM TRECHO SEQUENCIAL <<<<<<<<<<<<< */
}
