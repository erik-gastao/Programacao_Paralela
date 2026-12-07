# Métricas: como foram obtidas e o que explicam

Este documento explica como a bateria `scripts/rodar_testes.sh` mede o tempo de cada método:
cada configuração roda **5 vezes** e o resumo traz **média, desvio padrão e mediana** dessas 5.

## Por que repetir

Um único tempo engana. No WSL2 o Windows divide a CPU com outros processos, o cache pode estar
frio na primeira execução e o escalonador às vezes atrasa uma thread. Por isso a mesma execução
pode variar mais de 15% de uma vez para outra, principalmente nas versões paralelas. Rodar 5 vezes
e resumir dá um número estável e mostra quanto ele varia.

## O que é uma "configuração"

Uma configuração é a combinação **método + parâmetro + tamanho N**. Cada uma roda 5 vezes seguidas:

| Método | Parâmetro variado | Configurações por N | Execuções por N |
|---|---|---:|---:|
| Sequencial | nenhum | 1 | 5 |
| Fork | processos: 2, 4, 6, 8, 16 | 5 | 25 |
| Pthreads | threads: 2, 4, 6, 8, 16 | 5 | 25 |
| OpenMP | threads: 2, 4, 6, 8, 16 | 5 | 25 |
| MPI | processos: 2, 4, 6, 8, 16 (`mpirun --oversubscribe -np P`) | 5 | 25 |
| CUDA | bloco 8, 16, 32 × kernel ingênuo, tiling | 6 | 30 |
| **Total** | | **27** | **135** |

Com os quatro tamanhos padrão (N = 1000, 2000, 3000, 4000) são **540 multiplicações**. Depois vem
a fase dos comparadores, que também roda 5 vezes cada (16 configurações por N, 80 execuções).

## Passo a passo da bateria

Para cada N:

1. **Gera as matrizes** A e B aleatórias (inteiros de 0 a 99) numa pasta fora do projeto
   (`~/programacao_paralela/testes/N<n>`) e apaga resultados velhos. O sorteio é feito na GPU
   (`gerar_matriz_gpu`, uma thread por elemento; sem GPU, `gerar_matriz` na CPU gera as mesmas
   matrizes) e as matrizes são gravadas em **binário**, que os programas leem na velocidade do
   disco. A leitura e a escrita dos arquivos não entram no tempo medido; o binário só deixa a
   bateria inteira mais rápida.
2. **Roda cada configuração 5 vezes**, uma depois da outra, sempre sobre as mesmas matrizes.
   Cada programa lê as matrizes, multiplica e imprime o tempo que ele próprio mede:
   ```
   tempo de multiplicacao: 0.412345 s
   ```
   Esse tempo **conta só o cálculo**, não a leitura nem a escrita dos arquivos. No MPI ele inclui a
   comunicação (Bcast/Scatterv/Gatherv); no CUDA inclui as cópias CPU↔GPU. Esses dois imprimem
   também as parcelas (`| comunicacao: ... | calculo: ... | espera: ...` e
   `| copia_h2d: ... | kernel: ... | copia_d2h: ...`).
3. **Guarda cada execução**: a linha vai para `testes/execucoes.csv` (tempo medido, tempo total do
   processo, código de saída e as parcelas extras), e o comando com a saída completa vai para
   `testes/testes-matriz-<N>.txt`.
4. **Resume as 5 execuções** numa linha de `testes/resumo.csv` e num bloco `RESUMO` no log.

No fim, a fase 2 roda os comparadores, que conferem se o resultado de cada método é igual ao do
sequencial.

## Como as 5 execuções viram um número

Com os 5 tempos medidos t₁…t₅ da configuração:

- **Média**: (t₁ + t₂ + t₃ + t₄ + t₅) / 5. É a métrica que o enunciado pede, e é dela que saem
  speedup e eficiência no relatório e na interface.
- **Desvio padrão amostral**: √( Σ(tᵢ − média)² / (5 − 1) ). Diz quanto as execuções variaram.
- **Mediana**: ordena os 5 tempos e pega o **3º** (o do meio). Não é puxada por uma execução
  ruim isolada, então serve para conferir a média: se as duas estão próximas, as 5 execuções foram
  consistentes; se a média fica bem acima da mediana, alguma execução foi atrapalhada (pico de
  carga no Windows, por exemplo).
- **Mínimo e máximo**: o menor e o maior dos 5.

Exemplo (números ilustrativos, não medidos):

```
tempos:  0,41  0,40  0,43  0,62  0,42   (a 4ª execução foi atrapalhada)
ordenado: 0,40  0,41  0,42  0,43  0,62
mediana = 0,42 s   (o 3º valor)
média   = 0,456 s  (puxada para cima pelo 0,62)
```

Por isso o resumo guarda as duas: a média segue o enunciado, a mediana mostra se ela foi
distorcida.

## Onde ficam os resultados

| Arquivo | Conteúdo |
|---|---|
| `testes/execucoes.csv` | uma linha por execução (as 5 de cada configuração), com as parcelas extras de MPI e CUDA |
| `testes/resumo.csv` | uma linha por configuração: média, desvio, mediana, mín, máx e os 5 tempos |
| `testes/testes-matriz-<N>.txt` | comando e saída de cada execução, e o bloco `RESUMO` de cada configuração |
| `testes/testes-comparador-<N>.txt` | saída dos comparadores |

A partir de `execucoes.csv`, `scripts/gerar_graficos.py` calcula speedup (Ts/Tp), eficiência
(S/p), Karp-Flatt e gera as figuras e tabelas do relatório. A interface faz a mesma conta.
**Os valores medidos ficam na interface** (aba de métricas) e no relatório; este documento só
explica como eles são obtidos.

## Cuidados para medir

- Rodar com o PC **parado** (sem jogo, navegador pesado ou compilação em paralelo).
- Todas as execuções de um N usam **as mesmas matrizes**, então a diferença de tempo vem só do método.
- 8 e 16 workers passam dos 6 núcleos do i5-9400F (oversubscription), de propósito, para mostrar
  a queda de desempenho quando há mais workers que núcleos.
- O comparador confere só a **última** configuração de cada método (16 workers; CUDA bloco 32
  tiling), porque é o resultado que fica na pasta. As demais configurações já foram verificadas pelo
  `scripts/testar_corretude.sh` em N = 2, 3 e 257.

## Como rodar

```
wsl bash scripts/rodar_testes.sh                     # N = 1000 2000 3000 4000, 5 execuções cada
wsl bash scripts/rodar_testes.sh 1000 2000           # só esses tamanhos
wsl env REPETICOES=3 bash scripts/rodar_testes.sh    # outra quantidade de repetições
```

## Por que o ganho do tiling é pequeno na RTX 2060

Os tempos dos dois kernels ficam próximos (compare as configurações CUDA na interface). O tiling
resolve um problema de **memória**, mas nesta placa o gargalo é a **conta**.

**1. FP64 lento.** A RTX 2060 é uma placa de jogos: cada SM tem 64 unidades para `float` (FP32) e
só 2 para `double` (FP64), ou seja, `double` roda **32 vezes mais devagar**. A conta aproximada:

```
pico FP32 ≈ 2176 cores × 2 operações (FMA) × ~1,9 GHz ≈ 8,3 TFLOPS
pico FP64 ≈ 8,3 / 32                                  ≈ 0,26 TFLOPS
trabalho com N=2000: 2 × N³ = 16 bilhões de operações
tempo mínimo em FP64 ≈ 16 G / 0,26 T                   ≈ 0,06 s
```

Se o tempo do kernel (parcela `kernel`, mostrada na interface) ficar **na mesma ordem desse
mínimo teórico**, as unidades FP64 já estão quase sempre ocupadas. Aí trazer os dados mais rápido
(o que o tiling faz) não adianta, porque elas não conseguem calcular mais rápido do que já
calculam. É como ter uma estrada mais larga até um pedágio com uma cabine só. (O pico é uma
estimativa: a placa tem 34 SMs, 1650 MHz de clock base, e sobe para perto de 1,9 GHz com o boost.)
Outra forma de conferir: dividir o trabalho (2 × N³ operações) pelo tempo do kernel dá os GFLOPS
alcançados; perto de ~260 GFLOPS em `double`, a placa está no limite do FP64.

**2. Caches L1/L2.** O kernel ingênuo é menos ingênuo do que parece. As threads vizinhas de um
warp leem `B[k][j], B[k][j+1], ...`, endereços seguidos, então a GPU junta tudo numa leitura só
(coalescência). E todas as threads da mesma linha leem o mesmo `A[i][k]`, que fica no cache L1/L2
depois da primeira leitura. Na prática o hardware já faz sozinho parte do reaproveitamento que o
tiling faz à mão, e a vantagem do tiling sobre o ingênuo diminui.

**Resumo:** o tiling economiza leitura de memória; aqui a memória não é o gargalo (o FP64 é) e
o cache já economiza parte da leitura. Por isso os dois empatam.

## Como melhorar o desempenho do CUDA

Em ordem de impacto esperado. Só o item 1 está implementado; os outros são caminhos para quem
continuar o trabalho.

1. **Usar `float` em vez de `double` (implementado).** Libera as 64 unidades FP32 por SM em vez
   de 2: até 32× mais capacidade de conta, e aí a memória vira o gargalo e o **tiling passa a
   valer** (é o caso para o qual ele foi pensado). Custo: `float` tem 24 bits de mantissa, então
   somas acima de 2²⁴ ≈ 16,7 milhões deixam de ser exatas. Com entradas de 0 a 99 isso acontece a
   partir de N ≈ 1700, por isso o resultado em `float` não passa pelo comparador.

   Como foi implementado:
   - `cod_cuda <bloco> <kernel> float` roda os mesmos dois kernels em `float` (são templates C++:
     o mesmo código para `double` e `float`). A conversão double→float e a volta ficam fora do
     tempo medido, como a leitura do CSV. O resultado vai para `resultado_cuda_float.csv`.
   - A interface tem o campo **Precisão** (double/float) na seção do CUDA. A configuração aparece
     como `bloco 16×16 · tiling · float` e entra nos mesmos gráficos.
   - `scripts/testar_corretude.sh` confere o `float` em N = 2, 3 e 257. Nesses tamanhos as somas
     ficam abaixo de 2²⁴, então o resultado tem que ser **idêntico** ao do sequencial.
   - `scripts/demo_float.sh` roda double × float numa matriz **10000×10000** (1 trilhão de
     multiplicações; o sequencial levaria dezenas de minutos). Ele mostra o tempo total, o tempo
     só do kernel, os GFLOPS de cada um e o erro relativo máximo do `float` em relação ao `double`:

     ```
     wsl bash scripts/demo_float.sh            # N = 10000, 3 execuções de cada
     wsl bash scripts/demo_float.sh 6000       # outro N
     ```

   O que observar: em `float` o ganho fica bem abaixo dos 32× teóricos. Com as 64 unidades FP32
   por SM livres, o gargalo passa para a memória compartilhada e para a latência (cada thread faz
   uma conta para cada duas leituras do ladrilho). É exatamente a situação em que o item 4
   (register tiling, leituras vetorizadas) traria o próximo ganho.

2. **Usar inteiros (`int`), já que as entradas são inteiras.** As matrizes de teste só têm
   inteiros de 0 a 99, e o maior valor possível de C (99 × 99 × 4000 ≈ 39 milhões) cabe em `int`
   de 32 bits. A conta inteira é **exata** e roda nas unidades INT32 do Turing, muito mais
   numerosas que as FP64. Funciona só para estes dados, não para matrizes reais quaisquer.

3. **Diminuir o peso das cópias CPU↔GPU.** Hoje as cópias usam memória comum (paginável). Com
   **memória fixada** (`cudaMallocHost`) o PCIe transfere bem mais rápido. Com **streams** dá para
   dividir A em faixas de linhas e copiar uma faixa enquanto a anterior é calculada, escondendo
   parte da cópia atrás do kernel.

4. **Melhorar o kernel tiling** (vale sobretudo depois do item 1, quando a memória volta a ser o
   gargalo):
   - **register tiling:** cada thread calcula 2×2 ou 4×4 elementos de C em vez de 1, guardando
     valores em registradores. Cada leitura da memória compartilhada alimenta várias contas;
   - **leituras vetorizadas** (`double2`/`float4`): menos instruções de leitura;
   - **padding** no ladrilho da memória compartilhada (`[b][b+1]`) para evitar conflitos de banco.

5. **Comparar com o cuBLAS** (`cublasDgemm`). É a multiplicação da NVIDIA, otimizada ao máximo.
   Mesmo ele fica preso no limite FP64 desta placa, então serve de régua: mostra quão perto do
   melhor possível o nosso kernel já chegou.

6. **Outra GPU.** Placas de datacenter (Tesla V100, A100, H100) têm FP64 na proporção 1:2 em vez
   de 1:32. Nelas o mesmo código em `double` ficaria ~16× mais rápido na conta, a memória viraria
   o gargalo e o tiling mostraria a vantagem esperada.
