/* Multiplicacao paralela C = A x B com MPI (memoria DISTRIBUIDA).

   Diferenca para fork/pthreads/OpenMP: aqui cada processo tem a sua propria
   memoria e nao enxerga a dos outros. Todo dado que o processo precisa tem
   que chegar por MENSAGEM, e o resultado volta por mensagem. Os avisos no
   main marcam:
     INICIO/FIM TRECHO SEQUENCIAL -> so o rank 0 executa;
     INICIO/FIM TRECHO PARALELO   -> todos os ranks executam ao mesmo tempo.

   Estrategia (a mesma divisao por linhas das outras versoes):
     1. SEQUENCIAL: rank 0 le A e B e avisa as dimensoes (Bcast);
     2. PARALELO:   Bcast de B inteira (todos precisam de B toda);
     3. PARALELO:   Scatterv de A: cada rank recebe um bloco contiguo de linhas;
     4. PARALELO:   cada rank calcula as suas linhas de C (sem comunicacao);
     5. PARALELO:   Gatherv: o rank 0 junta os blocos de C;
     6. SEQUENCIAL: rank 0 imprime o tempo e grava resultado_mpi.bin.

   Tempo medido: de depois da leitura ate o rank 0 ter C pronta, ou seja,
   INCLUI a comunicacao (passos 2, 3 e 5). O total e dividido em tres
   parcelas que somam o total:
     calculo     -> o calculo do rank mais lento (e ele que o resto espera);
     comunicacao -> Bcast + Scatterv + Gatherv, medidos no rank 0; uma
                    barreira antes do Gatherv garante que ele nao inclui
                    espera por quem ainda calcula;
     espera      -> o resto: tempo parado esperando o rank mais lento
                    (desbalanceamento de carga + escalonamento do SO).

   Uso: mpirun --oversubscribe -np P bin/cod_mpi    (P vem do mpirun) */

#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <mpi.h>
#include "matriz.h"

/* Linhas de C que o rank 'r' calcula: divisao em blocos contiguos, com o
   resto (total % P) distribuido entre os primeiros ranks. Um rank pode
   ficar com 0 linhas se P > total; Scatterv/Gatherv aceitam contagem 0. */
static int linhas_do_rank(int total_linhas, int ranks, int r) {
    return total_linhas / ranks + (r < total_linhas % ranks ? 1 : 0);
}

int main(int argc, char *argv[]) {
    MPI_Init(&argc, &argv);
    int rank, ranks;
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Comm_size(MPI_COMM_WORLD, &ranks);

    /* >>>>>>>>>> INICIO TRECHO SEQUENCIAL (so o rank 0) <<<<<<<<<< */

    /* dims = {linhas de A, colunas de A (= linhas de B), colunas de B};
       dims[0] = -1 sinaliza erro para todos os ranks. */
    int dims[3] = {0, 0, 0};
    Matriz a = {0, 0, NULL}, b = {0, 0, NULL};
    double *a_plana = NULL, *b_plana = NULL;
    if (rank == 0) {
        a = ler_entrada("matriz_a");
        b = ler_entrada("matriz_b");
        if (a.colunas != b.linhas) {
            fprintf(stderr,
                    "Erro: matrizes incompativeis (A e %dx%d, B e %dx%d)\n",
                    a.linhas, a.colunas, b.linhas, b.colunas);
            dims[0] = -1;
        } else if ((long long)a.linhas * a.colunas > INT_MAX ||
                   (long long)b.linhas * b.colunas > INT_MAX ||
                   (long long)a.linhas * b.colunas > INT_MAX) {
            /* Scatterv/Gatherv/Bcast contam elementos em int: acima de
               INT_MAX elementos (N >= 46341 numa matriz quadrada) a conta
               estouraria. Recusa em vez de calcular errado. */
            fprintf(stderr,
                    "Erro: matriz grande demais para as contagens int do MPI "
                    "(A %dx%d, B %dx%d; limite %d elementos por matriz)\n",
                    a.linhas, a.colunas, b.linhas, b.colunas, INT_MAX);
            dims[0] = -1;
        } else {
            dims[0] = a.linhas;
            dims[1] = a.colunas;
            dims[2] = b.colunas;
            /* MPI envia vetores contiguos, nao vetores de ponteiros. */
            a_plana = matriz_para_contiguo(a);
            b_plana = matriz_para_contiguo(b);
        }
    }
    MPI_Bcast(dims, 3, MPI_INT, 0, MPI_COMM_WORLD);
    if (dims[0] < 0) {
        if (rank == 0) { liberar_matriz(a); liberar_matriz(b); }
        MPI_Finalize();
        return 1;
    }
    const int n_linhas = dims[0], n_meio = dims[1], n_colunas = dims[2];

    /* Quantos elementos cada rank recebe de A / devolve de C, e onde o
       bloco comeca no vetor do rank 0 (so o rank 0 usa, mas todos montam:
       e barato). */
    int *cont_a = malloc(ranks * sizeof(int)), *desl_a = malloc(ranks * sizeof(int));
    int *cont_c = malloc(ranks * sizeof(int)), *desl_c = malloc(ranks * sizeof(int));
    int inicio_a = 0, inicio_c = 0;
    for (int r = 0; r < ranks; r++) {
        int l = linhas_do_rank(n_linhas, ranks, r);
        cont_a[r] = l * n_meio;     desl_a[r] = inicio_a;  inicio_a += cont_a[r];
        cont_c[r] = l * n_colunas;  desl_c[r] = inicio_c;  inicio_c += cont_c[r];
    }
    const int minhas_linhas = linhas_do_rank(n_linhas, ranks, rank);

    /* Buffers de cada rank. O rank 0 ja tem B; os outros alocam para receber.
       max(1, ...) evita malloc(0) quando o rank fica sem linhas. */
    if (rank != 0) b_plana = malloc((size_t)n_meio * n_colunas * sizeof(double));
    double *a_local = malloc((size_t)(minhas_linhas ? minhas_linhas * n_meio : 1) * sizeof(double));
    double *c_local = malloc((size_t)(minhas_linhas ? minhas_linhas * n_colunas : 1) * sizeof(double));
    double *c_plana = (rank == 0) ? malloc((size_t)n_linhas * n_colunas * sizeof(double)) : NULL;
    if (!b_plana || !a_local || !c_local || (rank == 0 && !c_plana)) {
        fprintf(stderr, "Erro: sem memoria no rank %d\n", rank);
        MPI_Abort(MPI_COMM_WORLD, 1);
    }

    /* >>>>>>>>>> FIM TRECHO SEQUENCIAL <<<<<<<<<<<<< */

    /* >>>>>>>>>> INICIO TRECHO PARALELO (todos os ranks) <<<<<<<<<< */

    /* Barreira: todos comecam o relogio juntos. */
    MPI_Barrier(MPI_COMM_WORLD);
    double t_inicio = MPI_Wtime();

    /* B inteira para todos. */
    MPI_Bcast(b_plana, n_meio * n_colunas, MPI_DOUBLE, 0, MPI_COMM_WORLD);
    /* Cada rank recebe o seu bloco de linhas de A. */
    MPI_Scatterv(a_plana, cont_a, desl_a, MPI_DOUBLE,
                 a_local, minhas_linhas * n_meio, MPI_DOUBLE, 0, MPI_COMM_WORLD);

    /* Calculo local, sem nenhuma comunicacao: mesma ordem i-k-j do
       sequencial, so que sobre as 'minhas_linhas' linhas deste rank. */
    double t_calculo_inicio = MPI_Wtime();
    for (int i = 0; i < minhas_linhas; i++) {
        double *linha_c = c_local + (size_t)i * n_colunas;
        for (int j = 0; j < n_colunas; j++) linha_c[j] = 0.0;
        for (int k = 0; k < n_meio; k++) {
            double valor_a = a_local[(size_t)i * n_meio + k];
            const double *linha_b = b_plana + (size_t)k * n_colunas;
            for (int j = 0; j < n_colunas; j++) {
                linha_c[j] += valor_a * linha_b[j];
            }
        }
    }
    double t_calculo_local = MPI_Wtime() - t_calculo_inicio;

    /* Barreira: todos terminaram de calcular. Quem acabou antes fica
       parado aqui (isso e "espera", nao comunicacao). */
    MPI_Barrier(MPI_COMM_WORLD);
    double t_gather_inicio = MPI_Wtime();

    /* O rank 0 junta os blocos de C. */
    MPI_Gatherv(c_local, minhas_linhas * n_colunas, MPI_DOUBLE,
                c_plana, cont_c, desl_c, MPI_DOUBLE, 0, MPI_COMM_WORLD);

    MPI_Barrier(MPI_COMM_WORLD);
    double t_fim = MPI_Wtime();
    double t_total = t_fim - t_inicio;
    /* Comunicacao vista pelo rank 0: envio de B e A + recebimento de C. */
    double t_comunicacao = (t_calculo_inicio - t_inicio) + (t_fim - t_gather_inicio);

    /* Tempo de calculo = o do rank mais lento (e ele que o resto espera). */
    double t_calculo = 0.0;
    MPI_Reduce(&t_calculo_local, &t_calculo, 1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);

    /* >>>>>>>>>> FIM TRECHO PARALELO <<<<<<<<<<<<<<< */

    /* >>>>>>>>>> INICIO TRECHO SEQUENCIAL (so o rank 0) <<<<<<<<<< */
    if (rank == 0) {
        /* espera = o que sobra; >= 0 salvo arredondamento do relogio. */
        double t_espera = t_total - t_comunicacao - t_calculo;
        if (t_espera < 0) {
            t_espera = 0;
            t_comunicacao = t_total - t_calculo;
        }
        printf("MPI: %dx%d * %dx%d (%d processos) -> tempo de multiplicacao: %.6f s "
               "| comunicacao: %.6f s | calculo: %.6f s | espera: %.6f s\n",
               n_linhas, n_meio, n_meio, n_colunas, ranks,
               t_total, t_comunicacao, t_calculo, t_espera);
        printf("MPI: escrevendo resultado...\n");
        Matriz c = matriz_de_contiguo(c_plana, n_linhas, n_colunas);
        escrever_matriz_bin("resultado_mpi.bin", c);
        printf("MPI: resultado escrito em 'resultado_mpi.bin'\n");
        liberar_matriz(c);
        liberar_matriz(a);
        liberar_matriz(b);
        free(a_plana);
        free(c_plana);
    }
    /* No rank 0, b_plana foi alocada por matriz_para_contiguo; nos demais, por malloc. */
    free(b_plana);
    free(a_local);
    free(c_local);
    free(cont_a); free(desl_a); free(cont_c); free(desl_c);

    MPI_Finalize();
    return 0;
}
