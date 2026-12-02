# Manual — como rodar

Duas formas: pela **interface** (seção 1, sem digitar comandos) ou pelo **terminal** (seções 2 a 6). Todos os comandos são dados da raiz do projeto, no PowerShell ou no Bash do Windows, via WSL.

## 0. Pré-requisitos

Windows não tem gcc nativo. Usar o WSL (Ubuntu), com gcc, make e o módulo venv do Python:

```
wsl gcc --version
wsl sudo apt install -y build-essential python3-venv   # só uma vez, se faltar algo
```

Os binários são ELF: só rodam dentro do WSL (não dá duplo-clique no Windows).

## 1. Interface (Streamlit)

```
wsl bash scripts/rodar_interface.sh
```

Depois abrir **http://localhost:8501** no navegador do Windows (Ctrl+C no terminal encerra). Na primeira vez o script cria o ambiente virtual em `~/trabalho1_interface/venv` (no WSL) e instala as dependências de `interface/requirements.txt`; nas próximas, só abre. Os binários são compilados sozinhos (`make`) quando algum `.c`/`.h` muda.

Três abas:
1. **Matrizes**: gera matrizes aleatórias N×N ou deixa digitar uma pequena (até 10×10); mostra uma prévia de A, B e do resultado.
2. **Executar**: escolhe o sequencial e os métodos paralelos, as quantidades de threads/processos e as repetições; roda com barra de progresso e, no fim, confere a corretude com o comparador.
3. **Métricas e comparações**: mediana, mínimo e máximo de cada configuração, speedup (tempo sequencial ÷ tempo paralelo) e eficiência (speedup ÷ threads), em gráficos por número de threads e entre tamanhos de N. O histórico pode ser baixado em CSV ou apagado.

Matrizes, resultados e histórico ficam em `~/trabalho1_interface/` no WSL, fora do projeto; os CSVs de `dados/` não são tocados.

## 2. Preencher as matrizes de entrada

As matrizes de entrada do terminal ficam em `dados/` (`matriz_a.csv` e `matriz_b.csv`): uma linha do arquivo por linha da matriz, valores separados por vírgula, sem cabeçalho. Ex. matriz 3×3:

```
1,6,4
2,5,1
4,8,2
```

Matrizes precisam ser quadradas (N×N) e A.colunas == B.linhas. Célula que não é número ou linha com número de colunas diferente aborta a leitura com erro.

Pra gerar aleatórias (N×N, inteiros de 0 a 99), de dentro de `dados/`:

```
wsl bash -c "cd dados && python3 ../scripts/gerar_matriz.py"
```

Pergunta só `Tamanho das matrizes:` (digitar N). Ver `docs/manual-criar-matriz.md` pra detalhes.

## 3. Compilar

```
wsl make                  # todos os binários em bin/, com -O2 (comparação oficial)
wsl make multiplicacao    # só cod_sequencial, cod_fork, cod_pthreads, cod_openmp
wsl make comparador       # só comp_sequencial, comp_fork, comp_pthreads, comp_openmp
wsl make clean            # apaga bin/
```

O `Makefile` compila com `gcc -std=c11 -Wall -Wextra -O2` (+ `-pthread` no pthreads, `-fopenmp` no openmp) e só recompila o que mudou. Pros testes de desempenho "oficiais", todas as versões usam **o mesmo nível de otimização** (`-O2`).

Organização do código:
- `src/comum/matriz.c`/`.h`: leitura/escrita de CSV, número de workers, afinidade de CPU (usado por tudo);
- `src/multiplicacao/<metodo>.c`: as quatro versões da multiplicação → binários `bin/cod_<metodo>`;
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

Cada execução:
- lê `matriz_a.csv` e `matriz_b.csv`
- imprime no terminal o tempo de execução só da multiplicação
- avisa quando termina o cálculo e quando começa/termina a escrita do resultado
- grava o resultado em `resultado_<metodo>.csv` (ex.: `resultado_sequencial.csv`), escrito em paralelo pelo próprio método (fork escreve com fork, pthreads com pthreads, openmp com openmp; sequencial escreve sequencial)

Os 4 `cod_*` travam cada worker num núcleo fixo (afinidade de CPU, `preparar_afinidade`/`fixar_worker` em `src/comum/matriz.c`): primeiro um por núcleo físico (CPUs 0, 2, 4, …), depois as irmãs de SMT. O sequencial fica na CPU 0. Isso tira a migração entre núcleos dentro do Linux, mas no WSL2 o Windows ainda escalona as CPUs virtuais, então o tempo continua variando entre execuções: rodar cada caso várias vezes e anotar a mediana (ou o mínimo), com o notebook na tomada e em modo de alto desempenho.

Os binários paralelos (`cod_fork`, `cod_pthreads`, `cod_openmp`, `comp_fork`, `comp_pthreads`, `comp_openmp`) perguntam ao iniciar `Numero de threads (Enter = N):` (ou `Numero de processos` no fork), onde N é o número de CPUs lógicas (16 nesta máquina). Digitar o número (1 a 1024; testes: 2, 4, 8, 16) e Enter; Enter vazio usa o N mostrado. `cod_sequencial` e `comp_sequencial` não perguntam. A pergunta acontece antes da leitura dos CSVs, fora do tempo medido. Também dá pra passar direto como argumento, sem pergunta (ex.: `../bin/cod_openmp 4`), útil pra rodar em sequência num script; argumento inválido (`0`, `abc`, `4x`, > 1024) aborta com erro em vez de rodar com outro valor.

## 5. Verificar corretude (comparador paralelo)

Depois de rodar as 4 versões com o mesmo N, rodar um dos comparadores (qualquer um; dá pra rodar os quatro e comparar o tempo deles também):

```
wsl bash -c "cd dados && ../bin/comp_openmp"
```

Troca por `comp_sequencial`, `comp_fork` ou `comp_pthreads`. O `comp_sequencial` não pergunta número de threads: faz a mesma comparação numa passada só, e serve de baseline pro tempo dos três paralelos. Toma `resultado_sequencial.csv` como referência e compara os outros três contra ele, célula a célula. Saída esperada:

```
Comparador OpenMP (16 threads): 3 resultados 1000x1000 vs sequencial -> tempo de comparacao: 0.007246 s
  fork      OK (igual ao sequencial)
  pthreads  OK (igual ao sequencial)
  openmp    OK (igual ao sequencial)
Veredito: os 4 resultados sao consistentes
```

Se algum método divergir, aparece `DIVERGENTE` (quantas células e a primeira posição), `DIMENSAO ERRADA` ou `NAO VERIFICADO` (arquivo não existe), e o programa sai com código 1. Só considerar válidos os tempos de um N se o veredito for "consistentes".

## 6. Testes de desempenho

Pela interface (seção 1) ou manualmente: gerar matrizes N×N (N = 1000, 2000, 3000, 4000 — ver ADR), rodar cada uma das 4 versões (seção 4), conferir com o comparador (seção 5) e anotar o tempo impresso. Ou usar a bateria automática abaixo. Opcionalmente, repetir com os binários de `bin/O0/` (seção "Bônus").

### Bateria automática (`scripts/rodar_testes.sh`)

Roda tudo de uma vez e guarda o comando e a saída de cada execução:

```
wsl bash scripts/rodar_testes.sh              # N = 1000, 2000, 3000, 4000
wsl bash scripts/rodar_testes.sh 1000 2000    # só os tamanhos indicados
wsl env REPETICOES=3 bash scripts/rodar_testes.sh  # outra quantidade de repetições (padrão 5)
```

Cada configuração (programa + threads + N) roda `$REPETICOES` vezes (padrão 5), e o tempo considerado é a **mediana**, pra diminuir o efeito da variação entre execuções.

Pra cada N: gera as matrizes com `scripts/gerar_matriz.py`, roda `cod_sequencial` e depois `cod_fork`, `cod_pthreads` e `cod_openmp` com 2, 4, 8 e 16 threads. Quando as multiplicações de todos os N terminam, roda `comp_sequencial` e depois `comp_fork`, `comp_pthreads` e `comp_openmp` com 2, 4, 8 e 16 threads, sobre os resultados de cada N. Os comparadores conferem os `resultado_*.csv` da última execução de cada método, a de 16 threads (última repetição).

Saída em `testes/`:
- `testes-matriz-1k.txt`, `-2k`, `-3k`, `-4k`: multiplicações
- `testes-comparador-1k.txt`, …: comparadores
- `resumo.csv`: uma linha por configuração (fase, N, programa, threads, mediana/mín/máx do tempo medido pelo programa, mediana do tempo total do processo, execuções com erro, lista dos tempos), pra abrir numa planilha
- `execucoes.csv`: uma linha por execução individual
- nos `.txt`, cada execução aparece com `PROMPT: $ ./cod_fork 4   [execucao 3 de 5]` e a saída; depois das repetições vem um bloco `RESUMO` com os tempos e a mediana

Os binários (compilados pelo mesmo `Makefile`), as matrizes e os resultados ficam em `~/trabalho1_testes/` dentro do WSL, fora do projeto. Os CSVs de `dados/` não são tocados. N = 4000 ocupa uns 700 MB e é o mais demorado (o sequencial sozinho leva perto de 1 min). Depois dá pra apagar com `wsl rm -rf ~/trabalho1_testes`.
