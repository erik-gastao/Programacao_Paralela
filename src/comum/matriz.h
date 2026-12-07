#ifndef MATRIZ_H
#define MATRIZ_H

typedef struct {
    int linhas;
    int colunas;
    double **dados;
} Matriz;

/* Entrada e saida. O formato padrao e o BINARIO (.bin: cabecalho
   "MATRIZB1" + linhas + colunas + doubles row-major), bem mais rapido que
   CSV; CSV continua aceito (para editar/abrir num editor ou no Excel).
     ler_entrada("matriz_a")  -> matriz_a.bin ou matriz_a.csv (o mais recente)
     ler_matriz / escrever_matriz -> formato pela extensao (.bin ou outra = CSV)
   Escrita paralela: criar_matriz_bin (principal, uma vez) e depois cada
   worker chama escrever_bloco_bin com as suas linhas, direto no arquivo
   final (pwrite em posicoes diferentes, sem disputa). */
Matriz ler_entrada(const char *nome_base);
Matriz ler_matriz(const char *caminho);
void escrever_matriz(const char *caminho, Matriz m);
Matriz ler_matriz_bin(const char *caminho);
void escrever_matriz_bin(const char *caminho, Matriz m);
void escrever_contiguo_bin(const char *caminho, const double *v, int linhas, int colunas);
void criar_matriz_bin(const char *caminho, int linhas, int colunas);
void escrever_bloco_bin(const char *caminho, Matriz m, int linha_inicio, int linha_fim);
Matriz ler_matriz_csv(const char *caminho);
void escrever_matriz_csv(const char *caminho, Matriz m);
void liberar_matriz(Matriz m);

/* Conversao entre Matriz (vetor de ponteiros) e um unico vetor row-major
   de linhas*colunas doubles, o formato que MPI (Scatterv/Gatherv) e CUDA
   (cudaMemcpy) precisam. matriz_para_contiguo faz malloc (liberar com
   free); matriz_de_contiguo copia 'v' para uma Matriz nova (liberar com
   liberar_matriz). */
double *matriz_para_contiguo(Matriz m);
Matriz matriz_de_contiguo(const double *v, int linhas, int colunas);
int ler_num_workers(int argc, char *argv[], const char *nome, int padrao);

/* Afinidade de CPU: preparar_afinidade() le a topologia uma vez (chamar
   antes da medicao de tempo); fixar_worker(w) trava a thread/processo que
   chama no nucleo do worker w. */
void preparar_afinidade(void);
void fixar_worker(int worker);

#endif
