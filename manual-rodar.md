# Manual — como rodar

## 0. Pré-requisitos

Windows não tem gcc nativo. Usar WSL (já tem Ubuntu instalado):

```
wsl gcc --version
```

## 1. Preencher as matrizes de entrada

### Manual

Editar `matriz_a.csv` e `matriz_b.csv` na raiz do projeto: uma linha por linha da matriz, valores separados por vírgula, sem cabeçalho. Ex. matriz 3×3:

```
1,6,4
2,5,1
4,8,2
```

Matrizes precisam ser quadradas (N×N) e A.colunas == B.linhas (no caso quadrado, mesmo N nas duas).

### Gerar aleatório (recomendado pros testes de desempenho)

`gerar_matriz.py` gera as duas matrizes (`matriz_a.csv` e `matriz_b.csv`) numa única execução, N×N, valores inteiros aleatórios de 0 a 99:

```
wsl python3 gerar_matriz.py
```

Pergunta só `Tamanho das matrizes:` (digitar N). As duas saem com o mesmo tamanho automaticamente, mas com conteúdo distinto entre si. Ver `manual-criar-matriz.md` pra detalhes.

## 2. Compilar

Da raiz do projeto (PowerShell ou Bash), via WSL.

Pros testes de desempenho "oficiais" (comparação justa entre as 4 versões), compilar todas com **o mesmo nível de otimização**, `-O2`:

```
wsl gcc -std=c11 -Wall -Wextra -O2 -o cod_sequencial cod_sequencial.c matriz.c
```

Compilar as outras versões também com `-O2` (openmp precisa de `-fopenmp`, pthreads de `-pthread`):

```
wsl gcc -std=c11 -Wall -Wextra -O2 -o cod_fork cod_fork.c matriz.c
wsl gcc -std=c11 -Wall -Wextra -O2 -o cod_pthreads cod_pthreads.c matriz.c -pthread
wsl gcc -std=c11 -Wall -Wextra -O2 -fopenmp -o cod_openmp cod_openmp.c matriz.c
```

Comparador paralelo (verificação de corretude, seção 4), uma versão por ferramenta. Todos precisam de `comparador.c` e `matriz.c`:

```
wsl gcc -std=c11 -Wall -Wextra -O2 -o comp_fork comp_fork.c comparador.c matriz.c
wsl gcc -std=c11 -Wall -Wextra -O2 -pthread -o comp_pthreads comp_pthreads.c comparador.c matriz.c
wsl gcc -std=c11 -Wall -Wextra -O2 -fopenmp -o comp_openmp comp_openmp.c comparador.c matriz.c
```

Comparador sequencial (mesma comparação, sem paralelismo; baseline de tempo dos comparadores):

```
wsl gcc -std=c11 -Wall -Wextra -O2 -o comp_sequencial comp_sequencial.c comparador.c matriz.c
```

Os arquivos de código-fonte usam o prefixo `cod_` (`cod_sequencial.c`, `cod_fork.c`, `cod_pthreads.c`, `cod_openmp.c`) pra ficarem visivelmente agrupados no `ls`, separados de `matriz.c`/`matriz.h` (módulo de I/O compartilhado) e do script Python (`gerar_matriz.py`). O comparador usa o prefixo `comp_` (`comp_sequencial.c`, `comp_fork.c`, `comp_pthreads.c`, `comp_openmp.c`), com a parte comum em `comparador.c`/`comparador.h`. Os binários compilados mantêm o mesmo prefixo. Gera binários ELF, só rodam dentro do WSL (não dá duplo-clique no Windows).

### Bônus pra apresentação: com/sem otimização

Pra mostrar que o ganho de desempenho não vem só do paralelismo, mas também do compilador, compilar uma segunda leva **sem otimização** (`-O0`, binário com sufixo `_o0`) e comparar contra a leva `-O2` acima:

```
wsl gcc -std=c11 -Wall -Wextra -O0 -o cod_sequencial_o0 cod_sequencial.c matriz.c
wsl gcc -std=c11 -Wall -Wextra -O0 -o cod_fork_o0 cod_fork.c matriz.c
wsl gcc -std=c11 -Wall -Wextra -O0 -o cod_pthreads_o0 cod_pthreads.c matriz.c -pthread
wsl gcc -std=c11 -Wall -Wextra -O0 -fopenmp -o cod_openmp_o0 cod_openmp.c matriz.c
```

Rodar cada versão nas duas variantes (`-O0` e `-O2`) com o mesmo N e anotar os 8 tempos (4 métodos × 2 níveis) numa tabela. Serve pra discutir na apresentação: otimização do compilador vs paralelismo, o que pesa mais.

## 3. Executar

```
wsl bash -c "cd /mnt/c/Trabalho1_Programacao_Paralela && ./cod_sequencial"
```

Troca `./cod_sequencial` pelo binário desejado (`./cod_fork`, `./cod_pthreads`, `./cod_openmp`).

Cada execução:
- lê `matriz_a.csv` e `matriz_b.csv`
- imprime no terminal o tempo de execução só da multiplicação
- avisa quando termina o cálculo e quando começa/termina a escrita do resultado
- grava o resultado em `resultado_<metodo>.csv` (ex.: `resultado_sequencial.csv`), escrito em paralelo pelo próprio método (fork escreve com fork, pthreads com pthreads, openmp com openmp; sequencial escreve sequencial)

Os 4 `cod_*` travam cada worker num núcleo fixo (afinidade de CPU, `preparar_afinidade`/`fixar_worker` em `matriz.c`): primeiro um por núcleo físico (CPUs 0, 2, 4, …), depois as irmãs de SMT. O sequencial fica na CPU 0. Isso tira a migração entre núcleos dentro do Linux, mas no WSL2 o Windows ainda escalona as CPUs virtuais, então o tempo continua variando entre execuções: rodar cada caso várias vezes e anotar a mediana (ou o mínimo), com o notebook na tomada e em modo de alto desempenho.

Os binários paralelos (`cod_fork`, `cod_pthreads`, `cod_openmp`, `comp_fork`, `comp_pthreads`, `comp_openmp`) perguntam ao iniciar `Numero de threads (Enter = N):` (ou `Numero de processos` no fork), onde N é o número de CPUs lógicas (16 nesta máquina). Digitar o número (1 a 1024; testes: 2, 4, 8, 16) e Enter; Enter vazio usa o N mostrado. `cod_sequencial` e `comp_sequencial` não perguntam. A pergunta acontece antes da leitura dos CSVs, fora do tempo medido. Também dá pra passar direto como argumento, sem pergunta (ex.: `./cod_openmp 4`), útil pra rodar em sequência num script; argumento inválido (`0`, `abc`, `4x`, > 1024) aborta com erro em vez de rodar com outro valor.

## 4. Verificar corretude (comparador paralelo)

Depois de rodar as 4 versões com o mesmo N, rodar um dos comparadores (qualquer um; dá pra rodar os quatro e comparar o tempo deles também):

```
wsl bash -c "cd /mnt/c/Trabalho1_Programacao_Paralela && ./comp_openmp"
```

Troca por `./comp_sequencial`, `./comp_fork` ou `./comp_pthreads`. O `comp_sequencial` não pergunta número de threads: faz a mesma comparação numa passada só, e serve de baseline pro tempo dos três paralelos. Toma `resultado_sequencial.csv` como referência e compara os outros três contra ele, célula a célula. Saída esperada:

```
Comparador OpenMP (16 threads): 3 resultados 1000x1000 vs sequencial -> tempo de comparacao: 0.007246 s
  fork      OK (igual ao sequencial)
  pthreads  OK (igual ao sequencial)
  openmp    OK (igual ao sequencial)
Veredito: os 4 resultados sao consistentes
```

Se algum método divergir, aparece `DIVERGENTE` (quantas células e a primeira posição), `DIMENSAO ERRADA` ou `NAO VERIFICADO` (arquivo não existe), e o programa sai com código 1. Só considerar válidos os tempos de um N se o veredito for "consistentes".

## 5. Testes de desempenho

Preencher `matriz_a.csv`/`matriz_b.csv` com matrizes N×N geradas (N = 1000, 2000, 3000, 4000 — ver ADR), rodar cada uma das 4 versões (compiladas com `-O2`, seção 2), conferir com o comparador (seção 4), anotar o tempo impresso no terminal (ou usar a bateria automática abaixo). A análise e as métricas de comparação são montadas à mão, numa tabela à parte pra apresentação. Opcionalmente, repetir com os binários `_o0` (seção "Bônus") pra comparar também o efeito da otimização do compilador.

### Bateria automática (`rodar_testes.sh`)

Roda tudo de uma vez e guarda o comando e a saída de cada execução:

```
wsl bash rodar_testes.sh              # N = 1000, 2000, 3000, 4000
wsl bash rodar_testes.sh 1000 2000    # só os tamanhos indicados
wsl env REPETICOES=3 bash rodar_testes.sh  # outra quantidade de repetições (padrão 5)
```

Cada configuração (programa + threads + N) roda `$REPETICOES` vezes (padrão 5), e o tempo considerado é a **mediana**, pra diminuir o efeito da variação entre execuções.

Pra cada N: gera as matrizes com `gerar_matriz.py`, roda `cod_sequencial` e depois `cod_fork`, `cod_pthreads` e `cod_openmp` com 2, 4, 8 e 16 threads. Quando as multiplicações de todos os N terminam, roda `comp_sequencial` e depois `comp_fork`, `comp_pthreads` e `comp_openmp` com 2, 4, 8 e 16 threads, sobre os resultados de cada N. Os comparadores conferem os `resultado_*.csv` da última execução de cada método, a de 16 threads (última repetição).

Saída em `testes/`:
- `testes-matriz-1k.txt`, `-2k`, `-3k`, `-4k`: multiplicações
- `testes-comparador-1k.txt`, …: comparadores
- `resumo.csv`: uma linha por configuração (fase, N, programa, threads, mediana/mín/máx do tempo medido pelo programa, mediana do tempo total do processo, execuções com erro, lista dos 5 tempos), pra abrir numa planilha
- `execucoes.csv`: uma linha por execução individual
- nos `.txt`, cada execução aparece com `PROMPT: $ ./cod_fork 4   [execucao 3 de 5]` e a saída; depois das 5 vem um bloco `RESUMO` com os tempos e a mediana

As matrizes e os resultados ficam em `~/trabalho1_testes/N<n>` dentro do WSL, fora do projeto. Os `matriz_a.csv`/`matriz_b.csv` da raiz não são tocados. N = 4000 ocupa uns 700 MB e é o mais demorado (o sequencial sozinho leva perto de 1 min). Depois dá pra apagar com `wsl rm -rf ~/trabalho1_testes`.
