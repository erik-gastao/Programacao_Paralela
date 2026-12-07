#ifndef ALEATORIO_H
#define ALEATORIO_H

/* Sorteio dos elementos das matrizes de teste, igual na CPU e na GPU.

   Em vez de um gerador com estado (rand(), que precisa ser chamado em
   sequencia), cada elemento e calculado so a partir de (semente, matriz,
   indice) por uma funcao de "hash" (splitmix64). Assim:
     - na GPU, cada thread calcula o seu elemento sozinha, sem depender das
       outras (milhoes de elementos em paralelo);
     - a CPU (gerar_matriz) e a GPU (gerar_matriz_gpu) produzem EXATAMENTE
       as mesmas matrizes para a mesma semente.
   Valores inteiros de 'minimo' a 'maximo' (padrao 0 a 99). */

#ifdef __CUDACC__
#define HOST_DEVICE __host__ __device__
#else
#define HOST_DEVICE
#endif

#define VALOR_MINIMO_PADRAO 0
#define VALOR_MAXIMO_PADRAO 99

/* matriz = 0 para A, 1 para B; indice = i * colunas + j. */
static inline HOST_DEVICE double valor_aleatorio(unsigned long long semente, int matriz,
                                                 unsigned long long indice,
                                                 long long minimo, long long maximo) {
    unsigned long long x = semente ^ ((unsigned long long)matriz << 56);
    x += (indice + 1) * 0x9E3779B97F4A7C15ULL;
    x = (x ^ (x >> 30)) * 0xBF58476D1CE4E5B9ULL;
    x = (x ^ (x >> 27)) * 0x94D049BB133111EBULL;
    x ^= x >> 31;
    return (double)(minimo + (long long)(x % (unsigned long long)(maximo - minimo + 1)));
}

#endif
