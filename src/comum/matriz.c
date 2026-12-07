/* _GNU_SOURCE: libera sched_setaffinity/CPU_SET (afinidade de CPU). */
#define _GNU_SOURCE

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <fcntl.h>
#include <sched.h>
#include <stdint.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>
#include "matriz.h"

/* Funcoes comuns a todas as versoes: leitura/escrita de matrizes (binario
   e CSV), pergunta do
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

/* ---- Formato binario ----
   Bem mais rapido que CSV: ler e gravar viram copias de bytes (fread/
   fwrite), sem converter texto <-> numero. Layout do arquivo:
     bytes 0-7   assinatura "MATRIZB1"
     bytes 8-11  linhas  (int32)
     bytes 12-15 colunas (int32)
     bytes 16-   linhas*colunas doubles, linha por linha (row-major)
   Inteiros e doubles na ordem de bytes da maquina (little-endian no x86).
   Com N = 10000 o arquivo tem ~800 MB (o CSV tem ~300 MB, mas leva dezenas
   de segundos para ser convertido; o binario sai na velocidade do disco). */

#define ASSINATURA_BIN "MATRIZB1"
#define TAM_ASSINATURA 8
#define TAM_CABECALHO (TAM_ASSINATURA + 2 * (long)sizeof(int32_t))

static int termina_com(const char *texto, const char *sufixo) {
    size_t t = strlen(texto), s = strlen(sufixo);
    return t >= s && strcmp(texto + t - s, sufixo) == 0;
}

/* Grava o cabecalho e reserva o tamanho final do arquivo (com zeros), para
   que varios workers possam depois gravar cada um o seu bloco de linhas na
   posicao certa, ao mesmo tempo (escrever_bloco_bin). */
static void gravar_cabecalho(FILE *arquivo, const char *caminho, int linhas, int colunas) {
    int32_t dims[2] = {linhas, colunas};
    if (fwrite(ASSINATURA_BIN, 1, TAM_ASSINATURA, arquivo) != TAM_ASSINATURA ||
        fwrite(dims, sizeof(int32_t), 2, arquivo) != 2) {
        fprintf(stderr, "Erro ao gravar '%s': %s\n", caminho, strerror(errno));
        exit(1);
    }
}

/* >>>>> FUNCAO SEQUENCIAL (so o processo/thread principal) <<<<<<<<<< */
/* Le um arquivo binario (formato acima) para uma Matriz. Aborta se o
   arquivo nao abre, nao tem a assinatura ou esta truncado. */
Matriz ler_matriz_bin(const char *caminho) {
    FILE *arquivo = fopen(caminho, "rb");
    if (!arquivo) {
        fprintf(stderr, "Erro ao abrir '%s': %s\n", caminho, strerror(errno));
        exit(1);
    }
    char assinatura[TAM_ASSINATURA];
    int32_t dims[2];
    if (fread(assinatura, 1, TAM_ASSINATURA, arquivo) != TAM_ASSINATURA ||
        memcmp(assinatura, ASSINATURA_BIN, TAM_ASSINATURA) != 0 ||
        fread(dims, sizeof(int32_t), 2, arquivo) != 2 || dims[0] < 1 || dims[1] < 1) {
        fprintf(stderr, "Erro: '%s' nao e uma matriz binaria valida\n", caminho);
        exit(1);
    }
    Matriz m = {dims[0], dims[1], malloc((size_t)dims[0] * sizeof(double *))};
    if (!m.dados) { perror("malloc"); exit(1); }
    for (int i = 0; i < m.linhas; i++) {
        m.dados[i] = malloc((size_t)m.colunas * sizeof(double));
        if (!m.dados[i]) { perror("malloc"); exit(1); }
        if (fread(m.dados[i], sizeof(double), (size_t)m.colunas, arquivo) != (size_t)m.colunas) {
            fprintf(stderr, "Erro: '%s' truncado (linha %d de %d)\n", caminho, i + 1, m.linhas);
            exit(1);
        }
    }
    fclose(arquivo);
    return m;
}

/* >>>>> FUNCAO SEQUENCIAL (so o processo/thread principal) <<<<<<<<<< */
/* Grava um vetor row-major de linhas*colunas doubles em binario (usado
   pelos geradores e pelo CUDA, que ja tem a matriz contigua). */
void escrever_contiguo_bin(const char *caminho, const double *v, int linhas, int colunas) {
    FILE *arquivo = fopen(caminho, "wb");
    if (!arquivo) {
        fprintf(stderr, "Erro ao criar '%s': %s\n", caminho, strerror(errno));
        exit(1);
    }
    gravar_cabecalho(arquivo, caminho, linhas, colunas);
    size_t total = (size_t)linhas * colunas;
    if (fwrite(v, sizeof(double), total, arquivo) != total) {
        fprintf(stderr, "Erro ao gravar '%s': %s\n", caminho, strerror(errno));
        exit(1);
    }
    fclose(arquivo);
}

/* >>>>> FUNCAO SEQUENCIAL (so o processo/thread principal) <<<<<<<<<< */
/* Grava a matriz inteira em binario. */
void escrever_matriz_bin(const char *caminho, Matriz m) {
    FILE *arquivo = fopen(caminho, "wb");
    if (!arquivo) {
        fprintf(stderr, "Erro ao criar '%s': %s\n", caminho, strerror(errno));
        exit(1);
    }
    gravar_cabecalho(arquivo, caminho, m.linhas, m.colunas);
    for (int i = 0; i < m.linhas; i++) {
        if (fwrite(m.dados[i], sizeof(double), (size_t)m.colunas, arquivo) != (size_t)m.colunas) {
            fprintf(stderr, "Erro ao gravar '%s': %s\n", caminho, strerror(errno));
            exit(1);
        }
    }
    fclose(arquivo);
}

/* >>>>> FUNCAO SEQUENCIAL (so o processo/thread principal) <<<<<<<<<< */
/* Antes da escrita paralela: cria o arquivo com o cabecalho e ja no
   tamanho final. Depois cada worker grava o seu bloco com escrever_bloco_bin. */
void criar_matriz_bin(const char *caminho, int linhas, int colunas) {
    FILE *arquivo = fopen(caminho, "wb");
    if (!arquivo) {
        fprintf(stderr, "Erro ao criar '%s': %s\n", caminho, strerror(errno));
        exit(1);
    }
    gravar_cabecalho(arquivo, caminho, linhas, colunas);
    fflush(arquivo);
    off_t tamanho = TAM_CABECALHO + (off_t)linhas * colunas * (off_t)sizeof(double);
    if (ftruncate(fileno(arquivo), tamanho) != 0) {
        fprintf(stderr, "Erro ao reservar '%s': %s\n", caminho, strerror(errno));
        exit(1);
    }
    fclose(arquivo);
}

/* >>>>> FUNCAO EXECUTADA EM PARALELO (por cada processo/thread) <<<<< */
/* Chamada por cada processo/thread na fase de escrita.
   Grava as linhas [linha_inicio, linha_fim) de m DIRETO no arquivo final
   (criado antes por criar_matriz_bin), na posicao de cada linha. Cada
   worker abre o arquivo por conta propria e usa pwrite (escrita numa
   posicao fixa, sem mover um cursor compartilhado), entao os workers nao
   disputam nada e nao ha partes para juntar depois. */
void escrever_bloco_bin(const char *caminho, Matriz m, int linha_inicio, int linha_fim) {
    int fd = open(caminho, O_WRONLY);
    if (fd < 0) {
        fprintf(stderr, "Erro ao abrir '%s': %s\n", caminho, strerror(errno));
        exit(1);
    }
    size_t bytes_linha = (size_t)m.colunas * sizeof(double);
    for (int i = linha_inicio; i < linha_fim; i++) {
        off_t posicao = TAM_CABECALHO + (off_t)i * (off_t)bytes_linha;
        const char *dados = (const char *)m.dados[i];
        size_t gravado = 0;
        while (gravado < bytes_linha) {   /* pwrite pode gravar menos que o pedido */
            ssize_t n = pwrite(fd, dados + gravado, bytes_linha - gravado, posicao + (off_t)gravado);
            if (n < 0) {
                if (errno == EINTR) continue;
                fprintf(stderr, "Erro ao gravar '%s': %s\n", caminho, strerror(errno));
                exit(1);
            }
            gravado += (size_t)n;
        }
    }
    close(fd);
}

/* ---- Escolha do formato pela extensao ---- */

/* >>>>> FUNCAO SEQUENCIAL (so o processo/thread principal) <<<<<<<<<< */
/* .bin -> binario; qualquer outra extensao -> CSV. */
Matriz ler_matriz(const char *caminho) {
    return termina_com(caminho, ".bin") ? ler_matriz_bin(caminho) : ler_matriz_csv(caminho);
}

/* >>>>> FUNCAO SEQUENCIAL (so o processo/thread principal) <<<<<<<<<< */
void escrever_matriz(const char *caminho, Matriz m) {
    if (termina_com(caminho, ".bin")) escrever_matriz_bin(caminho, m);
    else escrever_matriz_csv(caminho, m);
}

/* >>>>> FUNCAO SEQUENCIAL (so o processo/thread principal) <<<<<<<<<< */
/* Entrada dos programas: "matriz_a" -> le matriz_a.bin ou matriz_a.csv.
   Se os dois existirem, vale o MAIS RECENTE (ex.: a interface acabou de
   gravar um CSV editado a mao por cima de um .bin antigo). Empate: .bin. */
Matriz ler_entrada(const char *nome_base) {
    char bin[512], csv[512];
    snprintf(bin, sizeof(bin), "%s.bin", nome_base);
    snprintf(csv, sizeof(csv), "%s.csv", nome_base);
    struct stat info_bin, info_csv;
    int tem_bin = stat(bin, &info_bin) == 0, tem_csv = stat(csv, &info_csv) == 0;
    if (!tem_bin && !tem_csv) {
        fprintf(stderr, "Erro: nem '%s' nem '%s' existem (gere as matrizes antes)\n", bin, csv);
        exit(1);
    }
    if (tem_bin && tem_csv) {
        int csv_mais_novo =
            info_csv.st_mtim.tv_sec > info_bin.st_mtim.tv_sec ||
            (info_csv.st_mtim.tv_sec == info_bin.st_mtim.tv_sec &&
             info_csv.st_mtim.tv_nsec > info_bin.st_mtim.tv_nsec);
        return csv_mais_novo ? ler_matriz_csv(csv) : ler_matriz_bin(bin);
    }
    return tem_bin ? ler_matriz_bin(bin) : ler_matriz_csv(csv);
}

/* >>>>> FUNCAO SEQUENCIAL (so o processo/thread principal) <<<<<<<<<< */
/* Libera cada linha e depois o vetor de ponteiros. */
void liberar_matriz(Matriz m) {
    for (int i = 0; i < m.linhas; i++) free(m.dados[i]);
    free(m.dados);
}

/* >>>>> FUNCAO SEQUENCIAL (so o processo/thread principal) <<<<<<<<<< */
/* Achata a matriz num vetor unico row-major (linha i comeca em i*colunas). */
double *matriz_para_contiguo(Matriz m) {
    double *v = malloc((size_t)m.linhas * m.colunas * sizeof(double));
    if (!v) {
        fprintf(stderr, "Erro: sem memoria para %dx%d\n", m.linhas, m.colunas);
        exit(1);
    }
    for (int i = 0; i < m.linhas; i++) {
        memcpy(v + (size_t)i * m.colunas, m.dados[i], (size_t)m.colunas * sizeof(double));
    }
    return v;
}

/* >>>>> FUNCAO SEQUENCIAL (so o processo/thread principal) <<<<<<<<<< */
/* Operacao inversa: copia o vetor row-major para uma Matriz com uma
   alocacao por linha (formato esperado por escrever_matriz_csv). */
Matriz matriz_de_contiguo(const double *v, int linhas, int colunas) {
    Matriz m = {linhas, colunas, malloc((size_t)linhas * sizeof(double *))};
    if (!m.dados) {
        fprintf(stderr, "Erro: sem memoria para %dx%d\n", linhas, colunas);
        exit(1);
    }
    for (int i = 0; i < linhas; i++) {
        m.dados[i] = malloc((size_t)colunas * sizeof(double));
        if (!m.dados[i]) {
            fprintf(stderr, "Erro: sem memoria para %dx%d\n", linhas, colunas);
            exit(1);
        }
        memcpy(m.dados[i], v + (size_t)i * colunas, (size_t)colunas * sizeof(double));
    }
    return m;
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
