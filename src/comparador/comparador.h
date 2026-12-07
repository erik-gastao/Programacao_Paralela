#ifndef COMPARADOR_H
#define COMPARADOR_H

/* Parte comum do comparador paralelo de resultados (comp_fork.c,
   comp_pthreads.c, comp_openmp.c, e a versao sem paralelismo
   comp_sequencial.c).

   Ideia: o resultado do sequencial e a referencia. Os outros resultados
   (fork, pthreads, openmp, mpi, cuda) sao comparados celula a celula contra ele.
   As linhas da matriz sao divididas em blocos contiguos entre os workers,
   igual a multiplicacao; cada worker conta quantas celulas divergem no
   seu bloco e onde esta a primeira divergencia. No fim, as contagens
   parciais sao juntadas (soma das divergencias, minimo da posicao).

   So a parte "dividir + comparar + juntar" muda entre fork, pthreads e
   openmp; leitura dos arquivos, criterio de divergencia e relatorio ficam
   aqui para as tres versoes usarem exatamente a mesma regra. */

#include <limits.h>
#include "matriz.h"

#define ARQUIVO_REFERENCIA "resultado_sequencial.bin"
#define NUM_METODOS 5                 /* fork, pthreads, openmp, mpi, cuda */
#define TOLERANCIA 1e-9               /* relativa ao valor de referencia */
#define SEM_DIVERGENCIA LONG_MAX      /* "nenhuma divergencia encontrada" */

typedef struct {
    int inicio;
    int fim;      /* exclusivo: linhas [inicio, fim) */
} Bloco;

/* Um resultado a ser verificado (resultado_fork.bin, etc.). */
typedef struct {
    const char *nome;
    const char *arquivo;
    int presente;       /* o arquivo existe? */
    int dimensao_ok;    /* mesmas linhas/colunas da referencia? */
    Matriz m;
} Resultado;

/* O que cada worker produz para um metodo, no seu bloco de linhas.
   'primeira' e a posicao linear (i * colunas + j) da primeira celula
   divergente, ou SEM_DIVERGENCIA. Usar posicao linear permite juntar
   as contagens de varios workers com um simples minimo. */
typedef struct {
    long divergencias;
    long primeira;
} Contagem;

/* Criterio de "inconsistencia": |obtido - esperado| > TOLERANCIA * (1 + |esperado|).
   Mistura tolerancia absoluta (valores perto de 0) e relativa (valores
   grandes). As versoes de CPU somam na mesma ordem (i-k-j); MPI tambem. A GPU pode
   usar outra ordem de soma/FMA, mas com entradas inteiras (0 a 99) todas
   as somas parciais sao exatas em double, entao o esperado continua sendo
   diferenca zero. A tolerancia cobre arredondamento se as entradas deixarem
   de ser inteiras.
   Escrito como !(dif <= limite) para que NaN tambem conte como divergente
   (qualquer comparacao com NaN da falso). */
static inline int valores_divergem(double esperado, double obtido) {
    double dif = obtido - esperado;
    if (dif < 0) dif = -dif;
    double abs_esperado = esperado < 0 ? -esperado : esperado;
    return !(dif <= TOLERANCIA * (1.0 + abs_esperado));
}

/* Le a referencia e os resultados dos 5 metodos. Arquivo de metodo ausente
   (metodo que nao foi rodado) ou com dimensao diferente nao aborta: fica
   marcado e aparece no relatorio; ausente NAO conta como divergencia.
   Sem a referencia nao ha o que comparar, entao ai aborta. */
Matriz carregar_resultados(Resultado resultados[NUM_METODOS]);

/* Mesma divisao da multiplicacao: blocos contiguos, resto nos primeiros. */
void dividir_em_blocos(int total_linhas, int num_blocos, Bloco *blocos);

/* Nucleo usado por fork e pthreads: compara as linhas [linha_inicio,
   linha_fim) de cada metodo contra a referencia e grava o resultado em
   'saida' (um Contagem por metodo). */
void comparar_linhas(Matriz referencia, const Resultado resultados[NUM_METODOS],
                     int linha_inicio, int linha_fim, Contagem saida[NUM_METODOS]);

void zerar_contagens(Contagem contagens[NUM_METODOS]);

/* Junta uma contagem parcial no total: soma divergencias, minimo da posicao. */
void acumular_contagens(Contagem total[NUM_METODOS], const Contagem parcial[NUM_METODOS]);

/* Imprime o veredito de cada metodo. Retorna 0 se pelo menos um metodo
   foi verificado e todos os presentes batem com a referencia; 1 caso
   contrario (serve como codigo de saida do programa). */
int reportar(Matriz referencia, const Resultado resultados[NUM_METODOS],
             const Contagem total[NUM_METODOS]);

void liberar_resultados(Matriz referencia, Resultado resultados[NUM_METODOS]);

#endif
