/* _GNU_SOURCE: libera sched_setaffinity/CPU_SET (afinidade de CPU). */
#define _GNU_SOURCE

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <sched.h>
#include <unistd.h>
#include "matriz.h"

/* Funcoes comuns a todas as versoes: leitura/escrita de CSV, pergunta do
   numero de workers e afinidade de CPU. Nenhuma funcao daqui cria
   paralelismo sozinha. Antes de cada funcao, um aviso diz quem a executa:
     FUNCAO EXECUTADA EM PARALELO -> chamada dentro de um TRECHO PARALELO,
                                     varias copias rodando ao mesmo tempo;
     FUNCAO SEQUENCIAL            -> chamada so pelo processo/thread principal. */

#define TAM_INICIAL_LINHA 256        /* buffer inicial de uma linha do CSV */
#define CAPACIDADE_INICIAL_LINHAS 8  /* vetor de linhas inicial; dobra quando enche */

/* Le uma linha do arquivo, de tamanho arbitrario, sem \n ou \r.
   Retorna NULL em EOF sem ter lido nada. */
static char *ler_linha(FILE *arquivo) {
    size_t capacidade = TAM_INICIAL_LINHA;
    size_t tamanho = 0;
    char *linha = malloc(capacidade);
    if (!linha) { perror("malloc"); exit(1); }

    int c;
    int leu_algo = 0;
    /* Le caractere a caractere ate \n ou EOF. */
    while ((c = fgetc(arquivo)) != EOF) {
        leu_algo = 1;
        if (c == '\n') break;
        /* Sem espaco (reserva 1 para o '\0'): dobra o buffer. */
        if (tamanho + 1 >= capacidade) {
            capacidade *= 2;
            char *nova = realloc(linha, capacidade);
            if (!nova) { perror("realloc"); free(linha); exit(1); }
            linha = nova;
        }
        /* Descarta \r (arquivos gerados no Windows: \r\n). */
        if (c != '\r') linha[tamanho++] = (char)c;
    }
    if (!leu_algo) { free(linha); return NULL; }
    linha[tamanho] = '\0';
    return linha;
}

/* Colunas = numero de virgulas + 1. */
static int contar_colunas(const char *linha) {
    int colunas = 1;
    for (const char *p = linha; *p; p++) if (*p == ',') colunas++;
    return colunas;
}

/* >>>>> FUNCAO SEQUENCIAL (so o processo/thread principal) <<<<<<<<<< */
/* Leitura das entradas, so no principal.
   Le um CSV de numeros para uma Matriz (vetor de ponteiros, uma linha
   alocada por vez). Aborta se o arquivo nao abre, se esta vazio ou se
   alguma linha tem numero de colunas diferente da primeira. */
Matriz ler_matriz_csv(const char *caminho) {
    FILE *arquivo = fopen(caminho, "r");
    if (!arquivo) {
        fprintf(stderr, "Erro ao abrir '%s': %s\n", caminho, strerror(errno));
        exit(1);
    }

    Matriz m = {0, 0, NULL};
    int capacidade_linhas = CAPACIDADE_INICIAL_LINHAS;
    m.dados = malloc(capacidade_linhas * sizeof(double *));
    if (!m.dados) { perror("malloc"); exit(1); }

    char *linha;
    while ((linha = ler_linha(arquivo)) != NULL) {
        /* Ignora linhas vazias (ex.: \n final duplicado). */
        if (linha[0] == '\0') { free(linha); continue; }

        /* A primeira linha define o numero de colunas; as demais precisam bater. */
        int colunas = contar_colunas(linha);
        if (m.linhas == 0) {
            m.colunas = colunas;
        } else if (colunas != m.colunas) {
            fprintf(stderr, "Erro: linha %d de '%s' tem %d colunas, esperado %d\n",
                    m.linhas + 1, caminho, colunas, m.colunas);
            exit(1);
        }

        /* Vetor de linhas cheio: dobra a capacidade (realloc amortizado). */
        if (m.linhas >= capacidade_linhas) {
            capacidade_linhas *= 2;
            double **novo = realloc(m.dados, capacidade_linhas * sizeof(double *));
            if (!novo) { perror("realloc"); exit(1); }
            m.dados = novo;
        }

        double *linha_valores = malloc(m.colunas * sizeof(double));
        if (!linha_valores) { perror("malloc"); exit(1); }

        /* Separa por virgula e converte cada campo com strtod. */
        char *token = strtok(linha, ",");
        for (int j = 0; j < m.colunas; j++) {
            if (!token) {
                fprintf(stderr, "Erro: linha %d de '%s' malformada\n", m.linhas + 1, caminho);
                exit(1);
            }
            /* Confere se o campo inteiro e um numero (so espacos depois);
               sem isso "abc" viraria 0 em silencio e o produto sairia errado. */
            char *fim;
            linha_valores[j] = strtod(token, &fim);
            while (*fim == ' ' || *fim == '\t') fim++;
            if (fim == token || *fim != '\0') {
                fprintf(stderr, "Erro: linha %d, coluna %d de '%s' nao e numero: '%s'\n",
                        m.linhas + 1, j + 1, caminho, token);
                exit(1);
            }
            token = strtok(NULL, ",");
        }
        m.dados[m.linhas++] = linha_valores;   /* guarda a linha convertida */
        free(linha);                           /* texto da linha nao e mais usado */
    }

    fclose(arquivo);

    if (m.linhas == 0) {
        fprintf(stderr, "Erro: '%s' esta vazio\n", caminho);
        exit(1);
    }
    return m;
}

/* >>>>> FUNCAO SEQUENCIAL (so o processo/thread principal) <<<<<<<<<< */
/* Grava a matriz inteira em CSV, %.10g por celula (usado pelo sequencial). */
void escrever_matriz_csv(const char *caminho, Matriz m) {
    FILE *arquivo = fopen(caminho, "w");
    if (!arquivo) {
        fprintf(stderr, "Erro ao criar '%s': %s\n", caminho, strerror(errno));
        exit(1);
    }
    for (int i = 0; i < m.linhas; i++) {
        for (int j = 0; j < m.colunas; j++) {
            fprintf(arquivo, "%.10g", m.dados[i][j]);
            if (j + 1 < m.colunas) fputc(',', arquivo);
        }
        fputc('\n', arquivo);
    }
    fclose(arquivo);
}

/* >>>>> FUNCAO EXECUTADA EM PARALELO (por cada processo/thread) <<<<< */
/* Chamada por cada processo/thread na fase de escrita.
   Escreve so as linhas [linha_inicio, linha_fim) de m num arquivo proprio.
   Usado pelas versoes paralelas: cada processo/thread grava sua parte num
   arquivo separado (sem disputa de lock), concatenados depois. */
void escrever_bloco_csv(const char *caminho, Matriz m, int linha_inicio, int linha_fim) {
    FILE *arquivo = fopen(caminho, "w");
    if (!arquivo) {
        fprintf(stderr, "Erro ao criar '%s': %s\n", caminho, strerror(errno));
        exit(1);
    }
    for (int i = linha_inicio; i < linha_fim; i++) {
        for (int j = 0; j < m.colunas; j++) {
            fprintf(arquivo, "%.10g", m.dados[i][j]);
            if (j + 1 < m.colunas) fputc(',', arquivo);
        }
        fputc('\n', arquivo);
    }
    fclose(arquivo);
}

/* >>>>> FUNCAO SEQUENCIAL (so o processo/thread principal) <<<<<<<<<< */
/* So o principal, depois do join da escrita paralela.
   Concatena 'quantidade' arquivos "<prefixo>.part0", "<prefixo>.part1", ...
   no arquivo final 'caminho', na ordem, e apaga as partes. */
void concatenar_partes_csv(const char *caminho, const char *prefixo, int quantidade) {
    FILE *destino = fopen(caminho, "w");
    if (!destino) {
        fprintf(stderr, "Erro ao criar '%s': %s\n", caminho, strerror(errno));
        exit(1);
    }

    char nome_parte[512];
    char buffer[65536];   /* copia em blocos de 64 KiB (sem interpretar o texto) */
    for (int p = 0; p < quantidade; p++) {
        snprintf(nome_parte, sizeof(nome_parte), "%s.part%d", prefixo, p);

        FILE *parte = fopen(nome_parte, "r");
        if (!parte) {
            fprintf(stderr, "Erro ao abrir '%s': %s\n", nome_parte, strerror(errno));
            exit(1);
        }

        size_t lidos;
        while ((lidos = fread(buffer, 1, sizeof(buffer), parte)) > 0) {
            fwrite(buffer, 1, lidos, destino);
        }
        fclose(parte);
        remove(nome_parte);
    }
    fclose(destino);
}

/* >>>>> FUNCAO SEQUENCIAL (so o processo/thread principal) <<<<<<<<<< */
/* Libera cada linha e depois o vetor de ponteiros. */
void liberar_matriz(Matriz m) {
    for (int i = 0; i < m.linhas; i++) free(m.dados[i]);
    free(m.dados);
}

#define MAX_WORKERS 1024   /* limite de processos/threads aceitos */

/* Converte texto em numero de workers valido (1..MAX_WORKERS), aceitando
   espacos/quebra de linha em volta. Retorna 0 se o texto for invalido. */
static int converter_workers(const char *texto) {
    while (*texto == ' ' || *texto == '\t') texto++;
    char *fim;
    long n = strtol(texto, &fim, 10);
    if (fim == texto) return 0;
    while (*fim == ' ' || *fim == '\t' || *fim == '\n' || *fim == '\r') fim++;
    if (*fim != '\0' || n < 1 || n > MAX_WORKERS) return 0;
    return (int)n;
}

/* >>>>> FUNCAO SEQUENCIAL (so o processo/thread principal) <<<<<<<<<< */
/* Define o grau de paralelismo (quantos workers).
   Numero de processos/threads ('nome' so aparece na pergunta).
   Se veio como argumento (ex.: ./cod_openmp 4), usa ele sem perguntar
   (valor invalido aborta); senao pergunta no terminal. Enter vazio (ou
   fim da entrada) usa 'padrao'.
   Os programas chamam isto antes de ler os CSVs, fora da medicao de tempo:
   a espera pela digitacao nao entra no tempo medido. */
int ler_num_workers(int argc, char *argv[], const char *nome, int padrao) {
    if (argc > 1) {
        /* Argumento invalido (ex.: "abc", "0") aborta em vez de virar 1 em
           silencio: um teste com valor errado mediria a configuracao errada. */
        int n = converter_workers(argv[1]);
        if (n == 0) {
            fprintf(stderr, "Erro: numero de %s invalido '%s' (use um inteiro entre 1 e %d)\n",
                    nome, argv[1], MAX_WORKERS);
            exit(1);
        }
        return n;
    }

    char entrada[64];
    for (;;) {
        printf("Numero de %s (Enter = %d): ", nome, padrao);
        fflush(stdout);
        if (!fgets(entrada, sizeof(entrada), stdin)) {
            printf("\n");
            return padrao;
        }

        /* Pula espacos iniciais; linha vazia = usa o padrao. */
        char *p = entrada;
        while (*p == ' ' || *p == '\t') p++;
        if (*p == '\n' || *p == '\r' || *p == '\0') return padrao;

        /* Converte e aceita so se o resto da linha for espaco/quebra. */
        int n = converter_workers(p);
        if (n > 0) return n;

        printf("Valor invalido: digite um inteiro entre 1 e %d.\n", MAX_WORKERS);
    }
}

/* ---- Afinidade: travar cada worker num nucleo fixo ----
   preparar_afinidade e sequencial; fixar_worker roda em paralelo.


   Sem isto, o escalonador do Linux pode mover threads/processos de um
   nucleo pro outro no meio do calculo (perdendo a cache L1/L2 daquele
   nucleo) ou colocar dois workers no mesmo nucleo fisico enquanto outro
   fica livre. Isso faz o tempo variar bastante entre execucoes.

   Ordem dos nucleos: primeiro uma CPU logica de cada nucleo fisico, depois
   as "irmas" de SMT (hyperthreading). Ex.: Ryzen 8 nucleos/16 threads,
   irmas (0,1), (2,3)... -> ordem 0,2,4,...,14, 1,3,...,15. Assim, com ate
   8 workers cada um fica sozinho num nucleo fisico. A topologia e lida de
   /sys; se nao der, usa a numeracao direta 0,1,2,... */

static int ordem_nucleos[MAX_WORKERS];   /* worker w -> CPU ordem_nucleos[w] */
static int total_nucleos = 0;            /* 0 = preparar_afinidade nao rodou */

/* Primeira CPU listada em thread_siblings_list (ex.: "2-3" -> 2), ou -1. */
static int primeira_irma(int cpu) {
    char caminho[96];
    snprintf(caminho, sizeof(caminho),
             "/sys/devices/system/cpu/cpu%d/topology/thread_siblings_list", cpu);
    FILE *arquivo = fopen(caminho, "r");
    if (!arquivo) return -1;
    int primeira = -1;
    if (fscanf(arquivo, "%d", &primeira) != 1) primeira = -1;
    fclose(arquivo);
    return primeira;
}

/* >>>>> FUNCAO SEQUENCIAL (so o processo/thread principal) <<<<<<<<<< */
/* Monta ordem_nucleos[]: chamada uma vez pelo processo principal, antes
   de criar os workers (que herdam/compartilham a tabela). */
void preparar_afinidade(void) {
    long n = sysconf(_SC_NPROCESSORS_ONLN);
    if (n < 1) n = 1;
    if (n > MAX_WORKERS) n = MAX_WORKERS;

    /* principal[cpu] = 1 se cpu e a primeira CPU logica do seu nucleo fisico. */
    int principal[MAX_WORKERS];
    int topologia_ok = 1;
    for (int cpu = 0; cpu < n; cpu++) {
        int irma = primeira_irma(cpu);
        if (irma < 0) topologia_ok = 0;
        principal[cpu] = (irma == cpu);
    }

    total_nucleos = 0;
    if (topologia_ok) {
        /* Primeiro as CPUs principais, depois as irmas SMT. */
        for (int cpu = 0; cpu < n; cpu++) if (principal[cpu]) ordem_nucleos[total_nucleos++] = cpu;
        for (int cpu = 0; cpu < n; cpu++) if (!principal[cpu]) ordem_nucleos[total_nucleos++] = cpu;
    } else {
        for (int cpu = 0; cpu < n; cpu++) ordem_nucleos[total_nucleos++] = cpu;
    }
}

/* >>>>> FUNCAO EXECUTADA EM PARALELO (por cada processo/thread) <<<<< */
/* Chamada DENTRO de cada processo filho / thread (inicio do trabalho). */
void fixar_worker(int worker) {
    if (total_nucleos == 0) return;   /* preparar_afinidade nao foi chamada */
    /* Mascara com uma unica CPU; % evita estourar se workers > CPUs. */
    cpu_set_t conjunto;
    CPU_ZERO(&conjunto);
    CPU_SET(ordem_nucleos[worker % total_nucleos], &conjunto);
    /* pid 0 = a thread/processo que chamou. Se falhar, segue sem travar. */
    sched_setaffinity(0, sizeof(conjunto), &conjunto);
}
