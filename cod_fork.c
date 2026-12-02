/* _POSIX_C_SOURCE: libera clock_gettime, fork/wait e mmap nos headers. */
#define _POSIX_C_SOURCE 200809L

/* Multiplicacao paralela C = A x B com fork (processos).

   Os avisos no main mostram onde cada trecho comeca e termina:
     INICIO/FIM TRECHO SEQUENCIAL -> so o processo pai executa;
     INICIO/FIM TRECHO PARALELO   -> varios processos filhos executam ao
                                     mesmo tempo.

   Ordem dos trechos no main:
     1. SEQUENCIAL: le A e B, valida, aloca C compartilhada, divide blocos;
     2. PARALELO:   calculo (um filho por bloco de linhas) + espera;
     3. SEQUENCIAL: para o relogio, imprime o tempo, prepara a escrita;
     4. PARALELO:   escrita (cada filho grava um arquivo de parte) + espera;
     5. SEQUENCIAL: concatena as partes e libera memoria.

   Problema do fork: processos NAO compartilham memoria. Depois do fork()
   o filho tem uma COPIA (copy-on-write) do espaco de enderecos do pai.
     - Ler A e B funciona: foram carregadas antes do fork e o filho ve a
       copia (sem copia fisica enquanto ninguem escreve nelas).
     - Escrever C NAO funcionaria numa matriz comum: o filho escreveria so
       na copia dele e o pai nunca veria. Por isso C vive num buffer criado
       com mmap(MAP_SHARED | MAP_ANONYMOUS) ANTES dos fork()s: essa regiao e
       a mesma memoria fisica no pai e em todos os filhos.
   Cada filho escreve em linhas diferentes de C, entao nao ha disputa e nao
   precisa de lock. A sincronizacao e so o wait() do pai (espera todos). */

#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <sys/mman.h>
#include "matriz.h"

/* Faixa de linhas [inicio, fim) atribuida a um processo. */
typedef struct {
    int inicio;
    int fim;
} Bloco;

/* Divide 'total_linhas' em 'num_blocos' blocos contiguos, distribuindo o
   resto entre os primeiros. Mesma divisao usada tanto pro calculo quanto
   pra escrita, entao cada processo cuida sempre das mesmas linhas.
   Ex.: 10 linhas, 3 blocos -> tamanhos 4,3,3 -> [0,4) [4,7) [7,10). */
static void dividir_em_blocos(int total_linhas, int num_blocos, Bloco *blocos) {
    int linhas_por_bloco = total_linhas / num_blocos;   /* parte inteira */
    int resto = total_linhas % num_blocos;              /* linhas que sobram */
    int linha_atual = 0;
    for (int p = 0; p < num_blocos; p++) {
        /* Os 'resto' primeiros blocos ganham 1 linha extra. */
        int tamanho = linhas_por_bloco + (p < resto ? 1 : 0);
        blocos[p].inicio = linha_atual;
        blocos[p].fim = linha_atual + tamanho;
        linha_atual = blocos[p].fim;   /* proximo bloco comeca onde este acaba */
    }
}

/* Ponto de sincronizacao (equivalente a um join): o pai fica parado aqui
   ate todos os filhos terminarem.
   Espera todos os filhos e aborta se algum nao terminou normalmente
   (sinal, falta de memoria, exit != 0): as linhas daquele filho ficariam
   zeradas/faltando e o resultado sairia errado sem nenhum aviso. */
static void esperar_filhos(int quantidade) {
    int algum_falhou = 0;
    for (int p = 0; p < quantidade; p++) {
        int status;
        /* wait() bloqueia ate QUALQUER filho terminar (ordem nao importa);
           chamado 'quantidade' vezes = espera todos.
           WIFEXITED: saiu por exit/_exit (nao por sinal).
           WEXITSTATUS: codigo de saida. */
        if (wait(&status) < 0 || !WIFEXITED(status) || WEXITSTATUS(status) != 0) {
            algum_falhou = 1;
        }
    }
    if (algum_falhou) {
        fprintf(stderr, "Erro: algum processo filho falhou; resultado invalido\n");
        exit(1);
    }
}

/* Aloca um buffer de doubles em memoria compartilhada (visivel entre pai e
   filhos apos o fork). E o que permite os filhos devolverem C ao pai.
   mmap anonimo ja vem zerado pelo kernel.
     PROT_READ | PROT_WRITE : pode ler e escrever;
     MAP_SHARED             : escritas de um processo aparecem nos outros;
     MAP_ANONYMOUS, fd = -1 : nao e arquivo, so memoria. */
static double *alocar_buffer_compartilhado(size_t total_elementos) {
    size_t tamanho_bytes = total_elementos * sizeof(double);
    void *ptr = mmap(NULL, tamanho_bytes, PROT_READ | PROT_WRITE,
                      MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    if (ptr == MAP_FAILED) {
        perror("mmap");
        exit(1);
    }
    return (double *)ptr;
}

/* Trabalho de UM filho (roda em paralelo com os outros filhos): calcula as
   linhas [linha_inicio, linha_fim) de C = A x B, escrevendo direto no
   buffer compartilhado. Ordem i-k-j por localidade de cache. C e um bloco
   unico linha-a-linha: o elemento c[i][j] fica em buffer_c[i * colunas_c + j]. */
static void multiplicar_bloco(Matriz a, Matriz b, double *buffer_c,
                               int linha_inicio, int linha_fim, int colunas_c) {
    for (int i = linha_inicio; i < linha_fim; i++) {
        /* Inicio da linha i de C no buffer (ja zerada pelo mmap). */
        double *linha_c = buffer_c + (size_t)i * colunas_c;
        for (int k = 0; k < a.colunas; k++) {
            double valor_a = a.dados[i][k];
            /* linha_c += a[i][k] * (linha k de B) */
            for (int j = 0; j < colunas_c; j++) {
                linha_c[j] += valor_a * b.dados[k][j];
            }
        }
    }
}

int main(int argc, char *argv[]) {
    /* >>>>>>>>>> INICIO TRECHO SEQUENCIAL <<<<<<<<<< */

    /* Numero de processos: pedido no terminal (ou primeiro argumento);
       Enter vazio usa um por nucleo disponivel. */
    long nucleos = sysconf(_SC_NPROCESSORS_ONLN);
    int num_processos = ler_num_workers(argc, argv, "processos", (nucleos > 0) ? (int)nucleos : 4);

    /* A e B carregadas no pai ANTES do fork: os filhos herdam (copy-on-write). */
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

    int linhas_c = a.linhas;
    int colunas_c = b.colunas;

    /* Mais processos que linhas deixaria filhos sem trabalho: limita. */
    if (num_processos > linhas_c) num_processos = linhas_c;

    /* C em memoria compartilhada, criada ANTES dos fork()s. */
    double *buffer_c = alocar_buffer_compartilhado((size_t)linhas_c * colunas_c);

    /* Decomposicao de dominio: cada processo recebe um bloco de linhas. */
    Bloco *blocos = malloc(num_processos * sizeof(Bloco));
    dividir_em_blocos(linhas_c, num_processos, blocos);
    /* Le a topologia de CPU uma vez, fora da medicao de tempo. */
    preparar_afinidade();

    /* Esvazia o buffer do stdout antes de duplicar o processo; senao cada
       filho herdaria texto pendente e poderia imprimi-lo de novo. */
    fflush(stdout);

    struct timespec inicio, fim;
    clock_gettime(CLOCK_MONOTONIC, &inicio);

    /* >>>>>>>>>> FIM TRECHO SEQUENCIAL <<<<<<<<<<<<< */

    /* >>>>>>>>>> INICIO TRECHO PARALELO <<<<<<<<<<<< */

    /* Calculo. O pai faz fork() N vezes. fork() retorna:
         < 0 -> erro;
         = 0 -> estamos no FILHO: calcula o bloco p e termina;
         > 0 -> estamos no PAI (valor = pid do filho): segue o laco e cria
                o proximo filho.
       Assim os N filhos rodam simultaneamente, cada um em seu nucleo. */
    for (int p = 0; p < num_processos; p++) {
        pid_t pid = fork();
        if (pid < 0) {
            perror("fork");
            exit(1);
        }
        if (pid == 0) {
            /* --- codigo executado so pelo filho p --- */
            fixar_worker(p);   /* cada filho trava no seu nucleo */
            multiplicar_bloco(a, b, buffer_c, blocos[p].inicio, blocos[p].fim, colunas_c);
            /* _exit: sai sem rodar atexit/flush de stdio herdados do pai. */
            _exit(0);
        }
    }
    /* Pai espera os N filhos; depois disso C esta completa. */
    esperar_filhos(num_processos);

    /* >>>>>>>>>> FIM TRECHO PARALELO <<<<<<<<<<<<<<< */

    /* >>>>>>>>>> INICIO TRECHO SEQUENCIAL <<<<<<<<<< */

    clock_gettime(CLOCK_MONOTONIC, &fim);
    double tempo_segundos = (fim.tv_sec - inicio.tv_sec) +
                             (fim.tv_nsec - inicio.tv_nsec) / 1e9;

    printf("Fork (%d processos): %dx%d * %dx%d -> tempo de multiplicacao: %.6f s\n",
           num_processos, a.linhas, a.colunas, b.linhas, b.colunas, tempo_segundos);
    printf("Fork: escrevendo resultado em paralelo...\n");

    /* Monta uma Matriz "visao" sobre o buffer: c.dados[i] aponta para a
       linha i dentro do buffer compartilhado (nao copia dados). Permite
       usar escrever_bloco_csv, que espera o formato Matriz. */
    Matriz c = {linhas_c, colunas_c, malloc(linhas_c * sizeof(double *))};
    for (int i = 0; i < linhas_c; i++) {
        c.dados[i] = buffer_c + (size_t)i * colunas_c;
    }

    const char *arquivo_resultado = "resultado_fork.csv";
    fflush(stdout);   /* de novo: nao duplicar texto pendente nos filhos */

    /* >>>>>>>>>> FIM TRECHO SEQUENCIAL <<<<<<<<<<<<< */

    /* >>>>>>>>>> INICIO TRECHO PARALELO <<<<<<<<<<<< */

    /* Escrita. Cada filho grava sua faixa de linhas num arquivo de parte
       proprio; o pai so concatena no final, sem disputa de escrita entre
       eles. (Aqui o filho so LE C, entao nem precisaria de memoria
       compartilhada, mas o buffer ja e compartilhado de qualquer forma.) */
    for (int p = 0; p < num_processos; p++) {
        pid_t pid = fork();
        if (pid < 0) {
            perror("fork");
            exit(1);
        }
        if (pid == 0) {
            /* --- filho p: grava "resultado_fork.csv.partP" --- */
            char nome_parte[64];
            snprintf(nome_parte, sizeof(nome_parte), "%s.part%d", arquivo_resultado, p);
            escrever_bloco_csv(nome_parte, c, blocos[p].inicio, blocos[p].fim);
            _exit(0);
        }
    }
    /* Pai espera todas as partes serem gravadas antes de concatenar. */
    esperar_filhos(num_processos);

    /* >>>>>>>>>> FIM TRECHO PARALELO <<<<<<<<<<<<<<< */

    /* >>>>>>>>>> INICIO TRECHO SEQUENCIAL <<<<<<<<<< */

    /* Junta part0, part1, ... na ordem e apaga as partes. */
    concatenar_partes_csv(arquivo_resultado, arquivo_resultado, num_processos);

    printf("Fork: resultado escrito em '%s'\n", arquivo_resultado);

    /* Limpeza: c.dados e so o vetor de ponteiros (as linhas sao do buffer,
       liberado com munmap, nao com free). */
    free(c.dados);
    free(blocos);
    munmap(buffer_c, (size_t)linhas_c * colunas_c * sizeof(double));
    liberar_matriz(a);
    liberar_matriz(b);
    return 0;

    /* >>>>>>>>>> FIM TRECHO SEQUENCIAL <<<<<<<<<<<<< */
}
