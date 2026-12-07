/* Converte uma matriz entre binario (.bin) e CSV (qualquer outra extensao).

   Uso: converter_matriz <entrada> <saida>
     converter_matriz resultado_sequencial.bin resultado_sequencial.csv  -> abrir no Excel
     converter_matriz minha_matriz.csv matriz_a.bin                      -> usar como entrada

   O formato de cada lado vem da extensao (ver ler_matriz/escrever_matriz
   em matriz.h). */

#include <stdio.h>
#include "matriz.h"

int main(int argc, char *argv[]) {
    if (argc != 3) {
        fprintf(stderr, "Uso: %s <entrada> <saida>   (.bin = binario, outra extensao = CSV)\n",
                argv[0]);
        return 1;
    }
    Matriz m = ler_matriz(argv[1]);
    escrever_matriz(argv[2], m);
    printf("%s -> %s (%dx%d)\n", argv[1], argv[2], m.linhas, m.colunas);
    liberar_matriz(m);
    return 0;
}
