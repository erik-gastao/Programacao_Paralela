# Programação Paralela — Multiplicação de matrizes (memória compartilhada, MPI e CUDA)

C = A × B em seis versões (Sequencial, Fork, Pthreads, OpenMP, **MPI** e **CUDA**), com
comparador de corretude, bateria de testes de desempenho, geração de gráficos para o
relatório e interface gráfica que compara as métricas de todos os modelos.

## Início rápido (pelo Windows, via WSL)

No PowerShell, da raiz do projeto. **Use barra normal** (`scripts/x.sh`); com `\` o bash do WSL come a barra.

```
wsl bash scripts/instalar_dependencias.sh --cuda   # uma vez: gcc, make, venv, OpenMPI e CUDA Toolkit
wsl make                                           # compila tudo em bin/ (inclui os geradores)
wsl bash scripts/testar_corretude.sh               # confere cada método contra o sequencial
wsl bash scripts/rodar_interface.sh                # interface em http://localhost:8501
```

O `--cuda` é opcional (download grande, exige GPU NVIDIA com driver no Windows). Sem `mpicc`/`nvcc`
o `make` pula `cod_mpi`/`cod_cuda` com um aviso e a interface esconde esses métodos.

Detalhes em [`docs/manual-rodar.md`](docs/manual-rodar.md). Decisões de projeto em
[`docs/ADR.txt`](docs/ADR.txt) (Trabalho 1) e [`docs/ADR-trabalho2.txt`](docs/ADR-trabalho2.txt) (MPI e CUDA).
O enunciado do Trabalho 2 está em [`docs/enunciado-trabalho2.md`](docs/enunciado-trabalho2.md).

Para usar pelo terminal, gere as matrizes (sorteadas na GPU, gravadas em binário) e rode um método:

```
wsl bash -c "cd dados && ../bin/gerar_matriz_gpu 2000 && ../bin/cod_openmp 6"
```

As matrizes e os resultados usam um **formato binário** (`.bin`), bem mais rápido de ler e gravar que
CSV; CSV continua aceito como entrada, e `bin/converter_matriz` converte entre os dois. Detalhes em
[`docs/manual-criar-matriz.md`](docs/manual-criar-matriz.md).

## Os seis métodos

| Método | Modelo | Como divide o trabalho |
|---|---|---|
| Sequencial | 1 thread | referência de tempo e de resultado |
| Fork | processos, memória compartilhada (`mmap`) | blocos de linhas, 1 processo por bloco |
| Pthreads | threads POSIX | blocos de linhas, 1 thread por bloco |
| OpenMP | diretivas de compilador | `omp for` sobre as linhas |
| **MPI** | processos, memória **distribuída** | `Bcast` de B, `Scatterv` das linhas de A, cálculo local, `Gatherv` de C |
| **CUDA** | GPU | 1 thread por elemento de C (ver abaixo) |

## CUDA: milhares de threads

Na GPU não se pensa em "16 threads" como na CPU. O `cod_cuda` lança **uma thread por elemento de
C**, ou seja, **N² threads** de uma vez: **16 milhões com N = 4000**. Elas rodam nos **2176 CUDA
cores** da RTX 2060 12 GB (34 SMs × 64 cores), e a GPU vai trocando de bloco quando um termina.

- As threads são agrupadas em **blocos** b×b; a grade de blocos cobre a matriz inteira.
- **8, 16 e 32 é o lado do bloco** (64, 256 ou 1024 threads *por bloco*), não o total de threads.
  O total é sempre N²; o bloco muda a ocupação dos SMs e o reuso da memória compartilhada.
- Dois kernels: `ingenuo` (cada thread lê da memória global) e `tiling` (o bloco carrega
  ladrilhos na memória compartilhada e os reaproveita). Ver [abaixo](#kernels-ingênuo-e-tiling).
- Precisão: `double` por padrão (igual às outras versões). Com `cod_cuda <bloco> <kernel> float`
  a conta é feita em `float`, que na RTX 2060 é até 32× mais rápido, mas só é exato até 2²⁴.
  `scripts/demo_float.sh` compara double × float numa matriz 10000×10000.
- O tempo medido inclui as cópias CPU→GPU e GPU→CPU, e as três parcelas (cópia, kernel, cópia)
  são impressas separadas para a análise de gargalo.
- Por isso a **eficiência E = S/p só é calculada para CPU e MPI**: dividir o speedup da GPU por
  2176 (ou por 16 milhões) não diz nada útil. Para o CUDA o relatório compara blocos, kernels e
  o peso das cópias.

### Kernels ingênuo e tiling

Os dois fazem a mesma conta: cada thread calcula um elemento `C[i][j] = Σ A[i][k] · B[k][j]`,
somando k em ordem crescente, e por isso dão exatamente o mesmo resultado. A diferença é **de onde
cada thread lê os dados** (`src/multiplicacao/cuda.cu`).

**Ingênuo** (`kernel_ingenuo`): cada thread lê a linha i de A e a coluna j de B direto da
**memória global** (grande e lenta). Há muita leitura repetida: `A[i][k]` é lido pelas N threads
da linha i e `B[k][j]` pelas N threads da coluna j, ou seja, cada valor sai da memória global
N vezes.

**Tiling** (`kernel_tiling`): o bloco b×b trabalha junto. A cada passo, as threads copiam um
**ladrilho** b×b de A e um de B para a **memória compartilhada** (pequena e muito rápida, dentro
do SM, dividida pelo bloco). Cada thread copia **um** elemento de cada ladrilho, espera o bloco
todo (`__syncthreads`) e faz b multiplicações lendo só da memória compartilhada. Cada valor trazido
da memória global é reaproveitado por b threads (com b=16, cerca de 16× menos leitura na memória
global). O custo são as barreiras de sincronização e os zeros que completam os ladrilhos da borda.

```
Ingênuo:  thread(i,j) ──lê N vezes──> memória global (A e B)

Tiling:   bloco ──carrega ladrilho──> memória compartilhada ──b leituras rápidas──> threads
          (repete N/b vezes, avançando ao longo de k)
```

Por que, na RTX 2060, os dois kernels levam quase o mesmo tempo, e como melhorar isso:
[`OBTENCAO_METRICAS.md`](OBTENCAO_METRICAS.md#por-que-o-ganho-do-tiling-é-pequeno-na-rtx-2060).

## MPI: por que não compensa neste PC, e para que ele serve

O MPI roda **na CPU**, não na GPU, e foi feito para **memória distribuída**: cada processo tem a
sua própria memória e não enxerga a dos outros, então tudo o que ele precisa chega por mensagem.
Neste trabalho os processos estão todos no mesmo PC, dividindo os mesmos 6 núcleos e a mesma RAM.
Fork, Pthreads e OpenMP também usam esses 6 núcleos, mas compartilham a memória. Por isso o MPI
não tem vantagem nenhuma sobre eles aqui, e fica atrás.

**Por que ele fica atrás.** A comunicação em si (enviar B e as linhas de A, recolher C) é uma
parte pequena do tempo: numa máquina só, as "mensagens" viram cópias de memória rápidas. O que
não escala é o **cálculo**:

- **Cada processo tem a sua cópia de B.** No OpenMP as threads leem a mesma B: quando uma thread
  traz um trecho de B da RAM para o cache L3, as outras aproveitam. No MPI cada processo puxa a
  sua própria cópia da RAM. B (128 MB com N = 4000) é muito maior que o cache L3 do i5-9400F
  (9 MB), e cada linha de A percorre B inteira. Então o tráfego de memória cresce com o número de
  processos e o barramento satura cedo: acima de uns 4 processos, mais processos não deixam a
  conta mais rápida. (É a explicação mais provável para o que a bateria mostra; o tráfego de
  memória não foi medido diretamente.)
- **Memória repetida.** Com P processos há P cópias de B na RAM. Com N = 10000 cada cópia tem
  800 MB, e 16 processos precisariam de ~13 GB só de cópias de B.
- **Mais processos que núcleos** (8 e 16) só disputam os mesmos 6 núcleos, como nas outras versões.

O MPI foi incluído para comparar os modelos (o enunciado pede MPI ou CUDA); o resultado mostra
justamente que o modelo precisa combinar com o hardware.

**Onde o MPI é a escolha certa:**

- **Vários computadores (clusters e supercomputadores).** É o padrão para juntar centenas ou
  milhares de máquinas ligadas em rede. Threads e OpenMP não passam dos limites de um computador;
  o MPI passa.
- **Problemas que não cabem na memória de uma máquina.** Uma matriz 100000×100000 em `double` tem
  80 GB. Dividida entre 32 máquinas, cada uma guarda só a sua parte. Para isso a multiplicação
  usaria um algoritmo em blocos 2D, como Cannon ou SUMMA, em que cada processo guarda só um bloco
  de A, de B e de C, em vez de uma cópia de B inteira como aqui.
- **Muita conta e pouca troca de dados.** Simulações divididas por região (clima, fluidos,
  estruturas), Monte Carlo e varreduras de parâmetros: cada processo trabalha na sua parte e só
  troca as bordas ou o resultado final.
- **Junto com threads ou GPU (híbrido).** Em clusters é comum usar um processo MPI por máquina ou
  por GPU, e OpenMP ou CUDA dentro de cada um: o MPI cuida da comunicação entre máquinas, e o
  resto aproveita a memória compartilhada ou a GPU de cada máquina.

Resumindo: num PC só, com memória compartilhada, OpenMP/Pthreads ou a GPU são melhores. O MPI
compensa quando o problema precisa de **mais máquinas** (mais núcleos ou mais memória) do que um
computador tem.

## Estrutura

```
src/
  comum/          matriz.c/.h — leitura/escrita (binário e CSV), nº de workers, afinidade de CPU;
                  aleatorio.h — sorteio dos elementos, igual na CPU e na GPU
  gerador/        gerar_matriz.c (CPU), gerar_matriz_gpu.cu (GPU), converter_matriz.c -> bin/
  multiplicacao/  sequencial.c fork.c pthreads.c openmp.c mpi.c cuda.cu   -> bin/cod_<metodo>
  comparador/     comparador.c/.h + sequencial.c fork.c pthreads.c openmp.c -> bin/comp_<metodo>
interface/        app.py (tela Streamlit) + execucao.py (compilar, rodar, métricas) + tests/
scripts/          instalar_dependencias.sh, testar_corretude.sh, rodar_testes.sh,
                  rodar_interface.sh, gerar_graficos.py, demo_float.sh,
                  cuda_grande.sh (CUDA com N até 20000), projetar_tempos.py (regra de 3 sobre N³)
docs/             ADRs, manuais, enunciado e planos
relatorio/        dados/ (baterias salvas), figuras/ e tabelas/ geradas a partir delas
dados/            matrizes de entrada do uso pelo terminal (.bin ou .csv)
Makefile          compilação de tudo (bin/; bin/O0/ com make OTIM=-O0)
```

## Métricas

Todas as versões leem `matriz_a`/`matriz_b` (`.bin` ou `.csv`), imprimem `tempo de multiplicacao: X s` (só o
cálculo; no MPI inclui a comunicação, no CUDA inclui as cópias) e gravam `resultado_<metodo>.bin`.
A bateria (`scripts/rodar_testes.sh`) repete cada configuração (padrão 5×) e a interface e os
gráficos calculam: **média** e desvio padrão, **speedup** S = Ts/Tp, **eficiência** E = S/p
(CPU e MPI), **Karp-Flatt** (fração serial estimada) e, no CUDA, speedup total × só do kernel.
Como as métricas foram obtidas (5 execuções por configuração, média, desvio e mediana) e a
análise do CUDA (FP64, caches, como melhorar): [`OBTENCAO_METRICAS.md`](OBTENCAO_METRICAS.md).

## Adicionando um método novo

1. Criar `src/multiplicacao/<metodo>.c` (ou `.cu`) seguindo o mesmo contrato de linha de comando
   (lê as matrizes com `ler_entrada("matriz_a")`, imprime `tempo de multiplicacao: X s`, grava
   `resultado_<metodo>.bin`;
   tempos extras vão como `| nome: X s`).
2. Registrar no `Makefile` (e em `METODOS_*`/regra própria).
3. Registrar em `METODOS` (`interface/execucao.py`) e em `NOMES`/`ARQUIVOS` do comparador.
