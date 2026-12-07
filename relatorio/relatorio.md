# Trabalho 2 — Multiplicação de matrizes com MPI e CUDA

**Programação Paralela** · Integrantes: Ana Luisa, Erik Gastão e Stéfani · Dezembro de 2026

## 1. Problema

O problema escolhido é a multiplicação de matrizes quadradas **C = A × B** (N × N, em `double`),
reaproveitando o Trabalho 1. Cada elemento é `C[i][j] = Σₖ A[i][k] · B[k][j]`, então a
multiplicação faz **N³** multiplicações e somas: com N = 4000 são 64 bilhões. Essa carga é grande
o bastante para os efeitos da paralelização aparecerem com clareza, e cresce rápido com N.

A versão **sequencial** é a referência de tempo e de resultado. O enunciado pede MPI **ou** CUDA;
o grupo implementou **os dois** e refez as medições das versões do Trabalho 1 (Fork, Pthreads e
OpenMP) com a mesma metodologia. Assim, os seis modelos aparecem nas mesmas tabelas.

## 2. Hardware e software

| Item | Configuração |
|---|---|
| CPU | Intel Core i5-9400F, 6 núcleos, 6 threads (sem hyper-threading), cache L3 de 9 MB |
| RAM | 32 GB no PC; 15,6 GB para o WSL2 na bateria e 25 GB nos testes com N grande |
| GPU | NVIDIA GeForce RTX 2060 12 GB: 34 SMs, 2176 CUDA cores, Turing (sm_75) |
| Sistema | Windows 11 + WSL2 com Ubuntu 26.04 |
| Compiladores | gcc 15.2 (`-O2`), OpenMPI (`mpicc`, `mpirun --oversubscribe`), CUDA 13.3 (`nvcc -O2 -arch=sm_75`) |

## 3. Estratégias de paralelização

Todas as versões usam a ordem de laços **i-k-j**, que percorre B linha a linha e aproveita o cache.
As versões de CPU dividem as **linhas de C** em blocos contíguos, um por worker.

| Método | Modelo | Divisão do trabalho |
|---|---|---|
| Sequencial | 1 thread | referência |
| Fork | processos com memória compartilhada (`mmap`) | um bloco de linhas por processo |
| Pthreads | threads POSIX | um bloco de linhas por thread |
| OpenMP | diretivas (`#pragma omp parallel for`) | o compilador divide as linhas |
| **MPI** | processos com memória **distribuída** | `Bcast` de B, `Scatterv` das linhas de A, cálculo local, `Gatherv` de C |
| **CUDA** | GPU | **uma thread por elemento de C** (N² threads), em blocos b×b |

**MPI.** O processo 0 lê A e B e envia **B inteira** a todos (`MPI_Bcast`). As linhas de A são
divididas em blocos contíguos (`MPI_Scatterv`; o resto vai para os primeiros processos). Cada
processo calcula as suas linhas sem trocar mensagens, e o processo 0 junta C (`MPI_Gatherv`).
O tempo medido inclui a comunicação e é dividido em três parcelas que somam o total:
**cálculo** (o processo mais lento), **comunicação** (Bcast + Scatterv + Gatherv, medida no
processo 0) e **espera** (tempo parado aguardando o mais lento).

**CUDA.** São lançadas **N² threads**: 16 milhões com N = 4000 e 400 milhões com N = 20000. Elas
ficam agrupadas em blocos b×b com **b ∈ {8, 16, 32}**, ou seja, 64, 256 ou 1024 threads por bloco.
O bloco não muda o total de threads, só a ocupação dos SMs e o reaproveitamento da memória
compartilhada. Há dois kernels:

- **ingênuo**: cada thread lê a linha de A e a coluna de B direto da memória global;
- **tiling**: o bloco copia "ladrilhos" b×b de A e de B para a **memória compartilhada**
  (`__syncthreads`), e cada valor trazido da memória global é reaproveitado por b threads.

O tempo do CUDA inclui as **cópias CPU→GPU e GPU→CPU** (medidas com `cudaEvent`), e as três
parcelas são registradas separadamente. Há também uma opção em `float`, usada só na análise da
seção 6.4.

**Entrada e saída.** As matrizes são gravadas num **formato binário** próprio (cabeçalho +
`double` linha por linha), lido com um único `fread`, bem mais rápido que CSV com N grande. Para os testes com N grande, as
matrizes foram **sorteadas na GPU** (uma thread por elemento, função de hash sem estado); uma
versão de CPU gera matrizes idênticas. Na bateria principal (N até 4000), as matrizes vieram do
gerador anterior, em Python e CSV, com os mesmos valores inteiros de 0 a 99. Leitura e escrita de
arquivos **não entram** no tempo medido de nenhum método, então a troca de formato não altera os
tempos.

## 4. Metodologia

- **Tamanhos:** N = 1000, 2000, 3000 e 4000 em todos os métodos; o CUDA também foi medido com
  N = 5000, 10000, 15000 e 20000.
- **Configurações:** CPU e MPI com 2, 4, 6, 8 e 16 workers. 6 é o número de núcleos; 8 e 16
  passam dele (*oversubscription*) de propósito. No CUDA: bloco 8, 16 e 32 × kernel ingênuo e tiling.
- **Repetições:** cada configuração rodou **5 vezes** sobre as mesmas matrizes (3 vezes nos N
  grandes do CUDA). As tabelas usam a **média**, como pede o enunciado, e trazem o desvio padrão;
  a mediana, o mínimo e o máximo estão nos arquivos de dados.
- **Total:** 27 configurações × 5 repetições × 4 tamanhos = **540 multiplicações**, mais 24 do
  CUDA com N grande, todas sem erro.
- **Métricas:** speedup **S = Ts / Tp**; eficiência **E = S / p** (CPU e MPI); fração serial de
  **Karp-Flatt** e = (1/S − 1/p) / (1 − 1/p); no CUDA, speedup total e só do kernel, e GFLOPS
  (2N³ ÷ tempo do kernel).
- **Corretude:** o comparador confere, elemento a elemento, cada resultado contra o sequencial.
  Os 320 vereditos da bateria deram iguais. O script `testar_corretude.sh` passa em 76
  verificações: todas as configurações de cada método, com N = 2 (conta conferida à mão), 3 e 257.
  As entradas são inteiros de 0 a 99, então as somas em `double` são exatas e a ordem das somas
  na GPU não gera diferença.

## 5. Resultados

### 5.1 Melhor configuração de cada método

| Método (melhor configuração em N = 4000) | N = 1000 | N = 2000 | N = 3000 | N = 4000 | Speedup em N = 4000 |
|---|---:|---:|---:|---:|---:|
| Sequencial | 0,646 s | 6,56 s | 21,0 s | 49,5 s | 1,0 |
| Fork (6 processos) | 0,136 s | 1,85 s | 5,35 s | 12,9 s | 3,8 |
| Pthreads (6 threads) | 0,140 s | 1,32 s | 4,98 s | 12,1 s | 4,1 |
| OpenMP (6 threads) | 0,150 s | 1,40 s | 5,04 s | 12,1 s | 4,1 |
| MPI (6 processos) | 0,337 s | 2,80 s | 9,18 s | 21,7 s | 2,3 |
| CUDA (bloco 32×32, ingênuo) | 0,019 s | 0,117 s | 0,325 s | 0,648 s | **76** |

![](figuras/tempo_por_metodo_N4000.png)
<em class="legenda">Figura 1 — Melhor tempo médio de cada método com N = 4000 (escala log; barras = desvio padrão).</em>

![](figuras/speedup_vs_n.png)
<em class="legenda">Figura 2 — Speedup da melhor configuração de cada método em função de N.</em>

### 5.2 CPU e MPI: speedup e eficiência (N = 4000)

| Workers | Fork | Pthreads | OpenMP | MPI | Eficiência OpenMP | Eficiência MPI |
|---:|---:|---:|---:|---:|---:|---:|
| 2 | 1,83 | 1,89 | 1,87 | 1,82 | 94% | 91% |
| 4 | 3,43 | 3,48 | 3,53 | 2,21 | 88% | 55% |
| 6 | 3,83 | 4,09 | 4,11 | 2,29 | 68% | 38% |
| 8 | 2,66 | 2,71 | 2,86 | 2,17 | 36% | 27% |
| 16 | 2,91 | 2,90 | 2,93 | 2,18 | 18% | 14% |

![](figuras/speedup_cpu_N4000.png)
<em class="legenda">Figura 3 — Speedup × número de workers (tracejado = ideal), N = 4000.</em>

![](figuras/eficiencia_cpu_N4000.png)
<em class="legenda">Figura 4 — Eficiência E = S/p, N = 4000.</em>

**Parcelas do tempo do MPI (N = 4000, média):**

| Processos | Total | Cálculo | Comunicação | Espera |
|---:|---:|---:|---:|---:|
| 2 | 27,2 s | 26,9 s | 0,28 s | ~0 |
| 4 | 22,4 s | 21,9 s | 0,47 s | ~0 |
| 6 | 21,7 s | 21,1 s | 0,59 s | ~0 |
| 16 | 22,8 s | 22,0 s | 0,81 s | ~0 |

### 5.3 CUDA: blocos, kernels e cópias (N = 4000)

| Configuração | Total | Cópia CPU→GPU | Kernel | Cópia GPU→CPU | Speedup total | Speedup só do kernel |
|---|---:|---:|---:|---:|---:|---:|
| 8×8 ingênuo | 0,797 s | 0,034 s | 0,680 s | 0,083 s | 62 | 73 |
| 8×8 tiling | 0,691 s | 0,036 s | 0,563 s | 0,092 s | 72 | 88 |
| 16×16 ingênuo | 0,661 s | 0,039 s | 0,540 s | 0,082 s | 75 | 92 |
| 16×16 tiling | 0,667 s | 0,038 s | 0,546 s | 0,084 s | 74 | 91 |
| 32×32 ingênuo | 0,648 s | 0,037 s | 0,530 s | 0,080 s | 76 | 93 |
| 32×32 tiling | 0,711 s | 0,036 s | 0,593 s | 0,082 s | 70 | 84 |

![](figuras/cuda_configs_N4000.png)
<em class="legenda">Figura 5 — Tempo do CUDA por etapa em cada configuração, N = 4000.</em>

**Peso das cópias CPU↔GPU** (bloco 16×16, tiling, `double`):

| N | 1000 | 2000 | 3000 | 4000 | 5000 | 10000 | 15000 | 20000 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Cópias / tempo total | 41% | 25% | 21% | 18% | 21% | 12% | 9% | 7% |

### 5.4 CUDA com matrizes grandes

Medido com bloco 16×16, kernel tiling, 3 execuções de cada (as matrizes foram geradas na GPU):

| N | `double` | `float` | Kernel em `double` | GFLOPS em `double` | GFLOPS em `float` |
|---:|---:|---:|---:|---:|---:|
| 5000 | 1,25 s | 0,43 s | 0,99 s | 254 | 772 |
| 10000 | 8,91 s | 3,18 s | 7,80 s | 257 | 771 |
| 15000 | 29,3 s | 10,4 s | 26,6 s | 253 | 743 |
| 20000 | **67,8 s** | **23,8 s** | 63,0 s | 254 | 744 |

### 5.5 Projeção para N maior ("regra de 3" sobre N³)

Como o trabalho cresce com N³, o tempo de cada método foi projetado como
**T(N) = T(4000) × (N / 4000)³**. No CUDA só o kernel cresce com N³; as cópias crescem com N².
A regra foi validada nos próprios dados: prever N = 4000 a partir de N = 3000 erra de 1% a 2% nos
métodos de CPU. No CUDA, a projeção ficou de 3% a 7% acima do medido até N = 20000.

| Método | N = 10000 | N = 20000 |
|---|---:|---:|
| Sequencial | ~12,9 min | ~1,7 h |
| OpenMP (6 threads) | ~3,1 min | ~25 min |
| MPI (6 processos) | ~5,6 min | ~45 min |
| CUDA (16×16 tiling, `double`) | 9,3 s projetado / **8,9 s medido** | 1,2 min projetado / **1,1 min medido** |

## 6. Discussão

### 6.1 Onde o ganho foi maior

O **CUDA** teve, de longe, o maior ganho: **76× com N = 4000**, e N = 20000 em pouco mais de
1 minuto, quando o sequencial levaria cerca de 1,7 hora. O ganho cresce com N (Figura 2) porque
as cópias, que crescem com N², pesam cada vez menos que a conta, que cresce com N³: de 41% do
tempo com N = 1000 para 7% com N = 20000.

Nas versões de CPU, **Pthreads e OpenMP** chegaram a **~4,1× com 6 threads**, e o Fork a 3,8×. As
três ficam próximas porque fazem a mesma divisão de linhas sobre memória compartilhada; a
diferença entre elas fica perto do desvio padrão.

### 6.2 Gargalos

- **Mais workers que núcleos.** Com 8 e 16 workers o speedup cai em todas as versões de CPU
  (Figura 3). São mais workers disputando os mesmos 6 núcleos: eles se revezam, perdem o cache a
  cada troca, e o mais lento atrasa o fim.
- **Memória na CPU.** Mesmo com 6 threads o speedup fica em ~4,1, não em 6. B (128 MB com
  N = 4000) é muito maior que o cache L3 (9 MB), e cada linha de A percorre B inteira: as threads
  passam a disputar a banda de memória.
- **MPI.** O MPI para em ~2,2× a partir de 4 processos (eficiência de 38% com 6). A tabela da
  seção 5.2 mostra que a **comunicação é pequena** (0,3 a 0,8 s, menos de 4% do tempo) e que a
  espera é nula: o que não escala é o **cálculo**. A explicação mais provável é a memória: cada
  processo MPI tem a **sua própria cópia de B** e a puxa sozinho da RAM, enquanto as threads do
  OpenMP leem uma B só e aproveitam o cache umas das outras. Com processos separados o tráfego de
  memória cresce com o número de processos e satura o barramento por volta de 4. O tráfego não
  foi medido diretamente, então isso é uma hipótese coerente com os dados, não uma medição.
- **CUDA: FP64 e cópias.** O kernel em `double` sustenta **~255 GFLOPS em qualquer N**, que é o
  limite das unidades de `double` da RTX 2060. A placa tem 64 unidades de `float` e só 2 de
  `double` por SM, o que dá um pico de ~260 GFLOPS em `double`. Por isso o **tiling quase não
  ganha do ingênuo** (tabela 5.3): o tiling economiza leituras de memória, mas aqui o gargalo é a
  conta. Além disso, os caches L1/L2 já reaproveitam parte das leituras repetidas do ingênuo. Em
  N pequeno, o outro gargalo são as cópias pelo barramento PCIe.

### 6.3 Relação com a Lei de Amdahl

Pela Lei de Amdahl, se uma fração *s* do programa é serial, o speedup com p workers é no máximo
1 / (s + (1 − s)/p). A métrica de **Karp-Flatt** estima essa fração a partir do speedup medido:

| Workers | 2 | 4 | 6 | 8 | 16 |
|---|---:|---:|---:|---:|---:|
| Karp-Flatt, OpenMP | 0,069 | 0,044 | 0,092 | 0,257 | 0,297 |
| Karp-Flatt, MPI | 0,097 | 0,269 | 0,325 | 0,385 | 0,424 |

![](figuras/karp_flatt_N4000.png)
<em class="legenda">Figura 6 — Fração serial estimada (Karp-Flatt) × workers, N = 4000.</em>

Se o limite fosse só a parte serial do código, como na Lei de Amdahl pura, a fração estimada
ficaria **constante**. No OpenMP ela fica baixa e quase estável até 6 threads (~0,05 a 0,09): a
parte serial de fato é pequena, porque ler e gravar arquivos fica fora do tempo e só a divisão
das linhas é sequencial. A partir de 8 workers, e no MPI desde 4 processos, a fração **cresce
com p**. Isso indica que o limite deixa de ser a parte serial e passa a ser **sobrecusto**:
disputa por núcleos e por banda de memória. Esses custos aumentam com o número de workers, coisa
que a Lei de Amdahl não modela.

No CUDA a parte "serial" do ponto de vista da GPU são as cópias. Com N = 1000 elas são 41% do
tempo, o que limita o speedup total a 35× mesmo com o kernel muito mais rápido. Com N grande a
fração cai para 7%, e o speedup total se aproxima do speedup do kernel. É a Lei de Amdahl no
sentido de Gustafson: aumentar o problema reduz o peso da parte que não paraleliza.

### 6.4 `double` × `float` na GPU

Para confirmar que o `double` é o gargalo do CUDA, os mesmos kernels foram rodados em `float`. O
resultado foi **~2,9× mais rápido** (~750 GFLOPS), mas não os 32× da diferença de hardware: livre
do limite de `double`, o kernel tiling simples passa a esbarrar na memória compartilhada e na
latência. O `float` só representa inteiros exatos até 2²⁴, então com N grande o resultado tem
arredondamento: erro relativo máximo de ~6 × 10⁻⁶ com N = 10000. Por isso ele não passa pelo
comparador e as medições oficiais usam `double`.

### 6.5 MPI neste contexto

O MPI foi feito para **memória distribuída**: vários computadores ligados em rede, cada um com a
sua memória. Num PC só, ele usa os mesmos núcleos e a mesma RAM que o OpenMP, sem nenhuma
vantagem, e ainda repete B em cada processo. Ele é a escolha certa em **clusters**, em problemas
que **não cabem na memória de uma máquina** (com algoritmos em blocos 2D, como Cannon ou SUMMA,
em que cada processo guarda só um pedaço de A, B e C) e em uso **híbrido** (MPI entre máquinas,
OpenMP ou CUDA dentro de cada uma).

## 7. Conclusão

A GPU foi o modelo mais adequado para a multiplicação de matrizes: com N² threads independentes
ela foi **76× mais rápida** que o sequencial com N = 4000 e multiplicou matrizes 20000×20000 em
~1 minuto. O limite passou a ser o próprio hardware (a taxa de `double` da RTX 2060), e não o
algoritmo.

Na CPU, a memória compartilhada (Pthreads e OpenMP) rendeu **~4×** com 6 núcleos, limitada pela
banda de memória e pela disputa de núcleos acima de 6 workers. O MPI parou em **~2,2×**: num
computador só ele paga o custo da memória distribuída sem ter as vantagens dela. Os resultados
mostram que o desempenho depende de casar o modelo de programação com o hardware disponível. A
regra de 3 sobre N³, validada nos próprios dados, permite estimar o tempo de cada método para
tamanhos que não foram medidos.

## 8. Arquivos e reprodução

- **Código:** `src/` (multiplicação, comparador, geradores); compilação com `make`. Instruções em
  `README.md` e `docs/manual-rodar.md`.
- **Dados:** `relatorio/dados/bateria-2026-12-06/` (bateria completa: `execucoes.csv`,
  `resumo.csv` e logs) e `relatorio/dados/cuda-grande/`. As matrizes de teste não foram salvas
  (até 3,2 GB cada). As dos testes com N grande são reproduzíveis: `bin/gerar_matriz_gpu N N`
  gera exatamente as mesmas (semente = N). As da bateria principal eram aleatórias, sem semente;
  uma nova bateria com `scripts/rodar_testes.sh` já usa o gerador com semente.
- **Reprodução:** `scripts/rodar_testes.sh` (bateria), `scripts/cuda_grande.sh` (CUDA com N
  grande), `scripts/gerar_graficos.py` e `scripts/projetar_tempos.py` (figuras e tabelas). A
  interface (`scripts/rodar_interface.sh`) mostra todas as métricas.
