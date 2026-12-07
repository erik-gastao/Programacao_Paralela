# Manual — como rodar

Duas formas: pela **interface** (seção 1, sem digitar comandos) ou pelo **terminal** (seções 2 a 6). Todos os comandos são dados da raiz do projeto, no PowerShell ou no Bash do Windows, via WSL.

## 0. Pré-requisitos

Windows não tem gcc nativo. Usar o WSL (Ubuntu). Um script instala tudo o que falta (gcc, make, venv do Python e OpenMPI); rode **num PowerShell normal** (ele pede a senha do `sudo`):

```
wsl bash scripts/instalar_dependencias.sh          # gcc, make, venv, OpenMPI
wsl bash scripts/instalar_dependencias.sh --cuda   # + CUDA Toolkit (download grande)
```

É idempotente: só instala o que falta. O CUDA exige uma placa NVIDIA com o driver instalado **no Windows** (o script nunca instala driver dentro do WSL) e escolhe a versão do toolkit que o driver aceita. MPI e CUDA são opcionais: sem `mpicc`/`nvcc` o `make` pula `cod_mpi`/`cod_cuda` com um aviso e a interface esconde esses métodos.

Atenção nos comandos: no PowerShell use **barra normal** (`scripts/x.sh`); com `\` o bash do WSL come a barra (`.scriptsx.sh: No such file`).

Os binários são ELF: só rodam dentro do WSL (não dá duplo-clique no Windows).

## 1. Interface (Streamlit)

```
wsl bash scripts/rodar_interface.sh
```

Depois abrir **http://localhost:8501** no navegador do Windows (Ctrl+C no terminal encerra). Na primeira vez o script cria o ambiente virtual em `~/programacao_paralela/venv` (no WSL) e instala as dependências de `interface/requirements.txt`; nas próximas, só abre. Os binários são compilados sozinhos (`make`) quando algum `.c`/`.h` muda.

Três abas:
1. **Matrizes**: gera matrizes aleatórias N×N ou deixa digitar uma pequena (até 10×10); mostra uma prévia de A, B e do resultado.
2. **Executar**: escolhe o sequencial, os métodos de CPU (Fork, Pthreads, OpenMP, MPI) com as quantidades de threads/processos, o CUDA (bloco 8/16/32 × kernel ingênuo/tiling) e as repetições; roda com barra de progresso e, no fim, confere a corretude com o comparador.
3. **Métricas e comparações** de todos os modelos: hardware; visão geral (melhor tempo e speedup de cada método); seção CPU (tempo com desvio padrão, speedup com o ideal, eficiência, Karp-Flatt e, no MPI, comunicação × cálculo); seção CUDA (cópias CPU↔GPU × kernel, speedup total × só do kernel); comparação entre tamanhos de N; tabela completa. No topo escolhe-se a fonte dos dados: a bateria oficial salva em `relatorio/dados/`, o CUDA com N grandes ou as execuções feitas na própria interface. O histórico e as métricas podem ser baixados em CSV; o histórico da interface pode ser apagado.
4. **N grandes e projeções**: CUDA com N = 5000 a 20000 em double × float (tempo, kernel, cópias e GFLOPS) e a projeção ("regra de 3" sobre N³) de quanto cada método levaria com N maior, com o erro da regra conferido nos próprios dados e as medições do CUDA ao lado da projeção.

Matrizes, resultados e histórico ficam em `~/programacao_paralela/interface/` no WSL, fora do projeto; as matrizes de `dados/` não são tocadas. As matrizes aleatórias são sorteadas na GPU (`gerar_matriz_gpu`; sem GPU, `gerar_matriz` na CPU) e gravadas em binário.

## 2. Preencher as matrizes de entrada

As matrizes de entrada do terminal ficam em `dados/`: `matriz_a.bin`/`matriz_b.bin` (binário, o padrão, rápido de ler) ou `matriz_a.csv`/`matriz_b.csv` (texto). Se existirem os dois formatos, vale o arquivo mais recente. No CSV, uma linha do arquivo por linha da matriz, valores separados por vírgula, sem cabeçalho. Ex. matriz 3×3:

```
1,6,4
2,5,1
4,8,2
```

Matrizes precisam ser quadradas (N×N) e A.colunas == B.linhas. Célula que não é número ou linha com número de colunas diferente aborta a leitura com erro.

Pra gerar aleatórias (N×N, inteiros de 0 a 99) em binário, sorteadas na GPU, de dentro de `dados/` (depois do `make`):

```
wsl bash -c "cd dados && ../bin/gerar_matriz_gpu 2000"        # sem GPU: ../bin/gerar_matriz 2000
```

Os resultados (`resultado_<metodo>.bin`) também são binários; `bin/converter_matriz entrada saida` converte entre `.bin` e `.csv`. Ver `docs/manual-criar-matriz.md` pra detalhes (semente, intervalo de valores, formato do arquivo).

## 3. Compilar

```
wsl make                  # todos os binários em bin/, com -O2 (comparação oficial)
wsl make multiplicacao    # só cod_sequencial, cod_fork, cod_pthreads, cod_openmp, cod_mpi, cod_cuda
wsl make comparador       # só comp_sequencial, comp_fork, comp_pthreads, comp_openmp
wsl make geradores        # só gerar_matriz, gerar_matriz_gpu (com nvcc) e converter_matriz
wsl make clean            # apaga bin/
```

O `Makefile` compila com `gcc -std=c11 -Wall -Wextra -O2` (+ `-pthread` no pthreads, `-fopenmp` no openmp), `mpicc` no MPI e `nvcc -O2 -arch=sm_75` no CUDA (`sm_75` = RTX 2060; outra GPU: `make ARCH_CUDA=sm_86`), e só recompila o que mudou. Pros testes de desempenho "oficiais", todas as versões usam **o mesmo nível de otimização** (`-O2`).

Organização do código:
- `src/comum/matriz.c`/`.h`: leitura/escrita das matrizes (binário e CSV), número de workers, afinidade de CPU (usado por tudo);
- `src/comum/aleatorio.h`: sorteio dos elementos, igual na CPU e na GPU;
- `src/gerador/`: `gerar_matriz.c` (CPU), `gerar_matriz_gpu.cu` (GPU) e `converter_matriz.c` → `bin/`;
- `src/multiplicacao/<metodo>.c` (`cuda.cu` no CUDA): as seis versões da multiplicação → binários `bin/cod_<metodo>`;
- `src/comparador/<metodo>.c` + `comparador.c`/`.h` (parte comum): as quatro versões do comparador → binários `bin/comp_<metodo>`.

### Bônus pra apresentação: com/sem otimização

Pra mostrar que o ganho de desempenho não vem só do paralelismo, mas também do compilador, compilar uma segunda leva **sem otimização**, que vai pra `bin/O0/`:

```
wsl make OTIM=-O0 multiplicacao
```

Rodar cada versão nas duas variantes (`bin/O0/cod_*` e `bin/cod_*`) com o mesmo N e anotar os 8 tempos (4 métodos × 2 níveis) numa tabela. Serve pra discutir na apresentação: otimização do compilador vs paralelismo, o que pesa mais.

## 4. Executar

Os programas leem `matriz_a.csv`/`matriz_b.csv` e gravam os resultados na pasta atual; por isso rodam de dentro de `dados/`:

```
wsl bash -c "cd dados && ../bin/cod_sequencial"
```

Troca `cod_sequencial` pelo binário desejado (`cod_fork`, `cod_pthreads`, `cod_openmp`).

**MPI** roda pelo `mpirun` (o número de processos vem do `-np`, sem pergunta; `--oversubscribe` permite mais processos que núcleos):

```
wsl bash -c "cd dados && mpirun --oversubscribe -np 4 ../bin/cod_mpi"
```

Além do tempo total (que **inclui** a comunicação), imprime três parcelas que somam o total: `calculo` (o processo mais lento), `comunicacao` (Bcast + Scatterv + Gatherv) e `espera` (tempo parado aguardando o processo mais lento). Matriz com mais de 2³¹−1 elementos (N ≥ 46341) é recusada: as contagens do MPI são `int`.

**CUDA** recebe o lado do bloco (8, 16 ou 32; padrão 16) e o kernel (`ingenuo` ou `tiling`; padrão `tiling`):

```
wsl bash -c "cd dados && ../bin/cod_cuda 16 tiling"
```

O tempo total é cópia CPU→GPU + kernel + cópia GPU→CPU, e as três parcelas são impressas separadas. Leitura/escrita dos CSVs e a alocação na GPU ficam fora da medição.

Cada execução:
- lê `matriz_a.csv` e `matriz_b.csv`
- imprime no terminal o tempo de execução só da multiplicação
- avisa quando termina o cálculo e quando começa/termina a escrita do resultado
- grava o resultado em `resultado_<metodo>.csv` (ex.: `resultado_sequencial.csv`), escrito em paralelo pelo próprio método (fork escreve com fork, pthreads com pthreads, openmp com openmp; sequencial escreve sequencial)

Os 4 `cod_*` travam cada worker num núcleo fixo (afinidade de CPU, `preparar_afinidade`/`fixar_worker` em `src/comum/matriz.c`): primeiro um por núcleo físico (CPUs 0, 2, 4, …), depois as irmãs de SMT. O sequencial fica na CPU 0. Isso tira a migração entre núcleos dentro do Linux, mas no WSL2 o Windows ainda escalona as CPUs virtuais, então o tempo continua variando entre execuções: rodar cada caso várias vezes e anotar a mediana (ou o mínimo), com o notebook na tomada e em modo de alto desempenho.

Os binários paralelos (`cod_fork`, `cod_pthreads`, `cod_openmp`, `comp_fork`, `comp_pthreads`, `comp_openmp`) perguntam ao iniciar `Numero de threads (Enter = N):` (ou `Numero de processos` no fork), onde N é o número de CPUs lógicas (16 nesta máquina). Digitar o número (1 a 1024; testes: 2, 4, 8, 16) e Enter; Enter vazio usa o N mostrado. `cod_sequencial` e `comp_sequencial` não perguntam. A pergunta acontece antes da leitura dos CSVs, fora do tempo medido. Também dá pra passar direto como argumento, sem pergunta (ex.: `../bin/cod_openmp 4`), útil pra rodar em sequência num script; argumento inválido (`0`, `abc`, `4x`, > 1024) aborta com erro em vez de rodar com outro valor.

## 5. Verificar corretude (comparador paralelo)

Depois de rodar as versões com o mesmo N, rodar um dos comparadores (qualquer um; dá pra rodar os quatro e comparar o tempo deles também). Compara os resultados de fork, pthreads, openmp, mpi e cuda; o que não foi rodado aparece como `NAO EXECUTADO` e não conta como erro:

```
wsl bash -c "cd dados && ../bin/comp_openmp"
```

Troca por `comp_sequencial`, `comp_fork` ou `comp_pthreads`. O `comp_sequencial` não pergunta número de threads: faz a mesma comparação numa passada só, e serve de baseline pro tempo dos três paralelos. Toma `resultado_sequencial.csv` como referência e compara os outros três contra ele, célula a célula. Saída esperada:

```
Comparador OpenMP (16 threads): 5 resultados 1000x1000 vs sequencial -> tempo de comparacao: 0.007246 s
  fork      OK (igual ao sequencial)
  pthreads  OK (igual ao sequencial)
  openmp    OK (igual ao sequencial)
  mpi       OK (igual ao sequencial)
  cuda      OK (igual ao sequencial)
Veredito: 5 resultado(s) presente(s) consistente(s) com o sequencial
```

Se algum método divergir, aparece `DIVERGENTE` (quantas células e a primeira posição) ou `DIMENSAO ERRADA`, e o programa sai com código 1 (também sai com 1 se nenhum resultado existir). Só considerar válidos os tempos de um N se o veredito for "consistente".

### Teste automático de corretude

```
wsl bash scripts/testar_corretude.sh              # todos os métodos com binário em bin/
wsl bash scripts/testar_corretude.sh mpi cuda     # só alguns
```

Roda cada método em várias configurações (CPU: 2/4/6 workers; MPI: 1/4/6 processos; CUDA: blocos 8/16/32 × 2 kernels) sobre três casos: uma 2×2 com resultado conhecido, N=3 (menos linhas que workers) e N=257 (não múltiplo de nenhum bloco). Sai com código 0 se tudo bate com o sequencial. A interface tem testes próprios: `cd interface && ~/programacao_paralela/venv/bin/python -m pytest -q`.

## 6. Testes de desempenho

Pela interface (seção 1) ou manualmente: gerar matrizes N×N (N = 1000, 2000, 3000, 4000 — ver ADR), rodar cada uma das 6 versões (seção 4), conferir com o comparador (seção 5) e anotar o tempo impresso. Ou usar a bateria automática abaixo. Opcionalmente, repetir com os binários de `bin/O0/` (seção "Bônus").

### Bateria automática (`scripts/rodar_testes.sh`)

Roda tudo de uma vez e guarda o comando e a saída de cada execução:

```
wsl bash scripts/rodar_testes.sh              # N = 1000, 2000, 3000, 4000
wsl bash scripts/rodar_testes.sh 1000 2000    # só os tamanhos indicados
wsl env REPETICOES=3 bash scripts/rodar_testes.sh  # outra quantidade de repetições (padrão 5)
```

Cada configuração (programa + configuração + N) roda `$REPETICOES` vezes (padrão 5). O resumo traz a **média** e o desvio padrão (o relatório usa a média), além de mediana, mínimo e máximo, pra mostrar a variação entre execuções.

Pra cada N: gera as matrizes em binário com `bin/gerar_matriz_gpu` (sem GPU, `bin/gerar_matriz`), roda `cod_sequencial`, depois `cod_fork`, `cod_pthreads`, `cod_openmp` e `cod_mpi` com 2, 4, 6, 8 e 16 workers (6 = núcleos físicos; 8 e 16 passam dos núcleos) e `cod_cuda` com bloco 8/16/32 × kernel ingênuo/tiling (MPI e CUDA são pulados, com aviso, se o binário não existir). Quando as multiplicações de todos os N terminam, roda os comparadores sobre os resultados de cada N. Eles conferem os `resultado_*.bin` da última execução de cada método (16 workers; CUDA: bloco 32 tiling).

Saída em `testes/`:
- `testes-matriz-1k.txt`, `-2k`, `-3k`, `-4k`: multiplicações
- `testes-comparador-1k.txt`, …: comparadores
- `resumo.csv`: uma linha por configuração (fase, N, programa, config, workers, média e desvio do tempo medido pelo programa, mediana/mín/máx, mediana do tempo total do processo, execuções com erro, lista dos tempos), pra abrir numa planilha
- `execucoes.csv`: uma linha por execução individual, com os tempos extras (`comunicacao`/`calculo`/`espera` no MPI; `copia_h2d`/`kernel`/`copia_d2h` no CUDA)
- nos `.txt`, cada execução aparece com `PROMPT: $ ./cod_fork 4   [execucao 3 de 5]` e a saída; depois das repetições vem um bloco `RESUMO` com os tempos, a média e o desvio padrão

Os binários (compilados pelo mesmo `Makefile`), as matrizes e os resultados ficam em `~/programacao_paralela/testes/` dentro do WSL, fora do projeto. As matrizes de `dados/` não são tocadas. N = 4000 ocupa uns 400 MB (A, B e cada resultado têm ~128 MB em binário) e é o mais demorado (o sequencial sozinho leva perto de 1 min). Depois dá pra apagar com `wsl rm -rf ~/programacao_paralela/testes`.

### Gráficos e tabelas do relatório

Depois da bateria, gera as figuras (PNG) e tabelas (CSV e Markdown) com os mesmos cálculos da interface:

```
wsl ~/programacao_paralela/venv/bin/python scripts/gerar_graficos.py
```

Lê `testes/execucoes.csv` (ou o arquivo passado como argumento) e grava em `relatorio/figuras/` e `relatorio/tabelas/`: tempo por método, speedup, eficiência e Karp-Flatt (CPU/MPI), tempo por etapa no CUDA (cópias × kernel) e speedup × N.

A bateria usada no relatório fica salva em `relatorio/dados/bateria-<data>/` (cópia de `testes/`, que o git ignora); a interface lê de lá.

### CUDA com N grandes e projeção

```
wsl bash scripts/cuda_grande.sh                       # N = 5000 10000 15000 20000, double e float, 3x cada
wsl ~/programacao_paralela/venv/bin/python scripts/projetar_tempos.py
```

`cuda_grande.sh` gera as matrizes na GPU (binário), mede o CUDA (bloco 16×16, tiling) em double e float e grava `relatorio/dados/cuda-grande/execucoes.csv` (mesmo formato da bateria) e `log.txt`. As matrizes de cada N são apagadas no fim. Com N = 20000 o `cod_cuda` usa ~19 GB de RAM: o WSL precisa de mais memória que o padrão (metade do PC), definida em `memory=` no arquivo `%UserProfile%\.wslconfig`, seguido de `wsl --shutdown`.

`projetar_tempos.py` aplica a regra de 3 sobre N³ (T(N) = T(4000) × (N/4000)³; no CUDA, kernel × fator³ + cópias × fator²) à melhor configuração de cada método, confere a regra prevendo N = 4000 a partir de N = 3000 e grava `relatorio/tabelas/projecao_tempos.md` e `.csv`. A interface mostra o mesmo na aba 4.
