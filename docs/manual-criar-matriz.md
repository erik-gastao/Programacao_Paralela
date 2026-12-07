# Manual: como criar as matrizes de entrada

Todos os programas (sequencial, fork, pthreads, OpenMP, MPI, CUDA e os comparadores) leem
`matriz_a` e `matriz_b` da pasta onde rodam, em um de dois formatos:

| Formato | Arquivo | Para quê |
|---|---|---|
| **Binário** (padrão) | `matriz_a.bin`, `matriz_b.bin` | rápido: ler 10000×10000 leva ~1 s, contra dezenas de segundos em CSV |
| CSV | `matriz_a.csv`, `matriz_b.csv` | digitar à mão, abrir no Excel ou num editor de texto |

Se existirem os dois (`.bin` e `.csv`), vale o **mais recente**. Os resultados (`resultado_<metodo>.bin`)
são sempre binários; o conversor (abaixo) transforma em CSV quando for preciso ver.

Também dá para criar as matrizes pela interface (aba 1; ver `manual-rodar.md`, seção 1).

## Opção 1: gerador (recomendado)

Dois programas fazem a mesma coisa, um na GPU e outro na CPU. Os dois geram **exatamente as mesmas
matrizes** para a mesma semente, porque cada elemento é calculado só a partir de (semente, matriz,
posição), sem depender dos outros (`src/comum/aleatorio.h`). Isso também permite que, na GPU, cada
thread sorteie o seu elemento sozinha.

| Programa | Onde sorteia | Quando usar |
|---|---|---|
| `bin/gerar_matriz_gpu` | GPU (uma thread por elemento) | máquina com GPU NVIDIA (o `make` só compila com `nvcc`) |
| `bin/gerar_matriz` | CPU | máquina sem GPU; resultado idêntico |

```
gerar_matriz_gpu <N> [semente] [minimo maximo]
```

- `N`: tamanho (as duas matrizes saem N×N, então a multiplicação é sempre compatível);
- `semente`: repete as mesmas matrizes; sem ela (ou com `-`) usa o relógio e imprime a semente usada;
- `minimo maximo`: intervalo dos inteiros sorteados (padrão 0 a 99).

Grava `matriz_a.bin` e `matriz_b.bin` e apaga `matriz_a.csv`/`matriz_b.csv` antigos da pasta.

### Exemplo

```
$ wsl bash -c "cd dados && ../bin/gerar_matriz_gpu 2000 42"
Gerador (GPU): matriz_a.bin e matriz_b.bin 2000x2000, valores 0 a 99, semente 42 | geracao: ... s | copia_d2h: ... s | escrita: ... s
```

O gerador imprime quanto tempo levou cada etapa: o sorteio na GPU, a cópia GPU→CPU e a gravação
do arquivo.

## Opção 2: digitar à mão (CSV)

Criar `dados/matriz_a.csv`/`dados/matriz_b.csv` num editor: uma linha do arquivo por linha da
matriz, valores separados por vírgula, sem cabeçalho. Ex. matriz 3×3:

```
1,6,4
2,5,1
4,8,2
```

Útil para matrizes pequenas (2×2, 3×3, 4×4), conferíveis de cabeça. Como o CSV acabou de ser
salvo, ele é mais recente que qualquer `.bin` antigo da pasta e é o que vale.

## Converter entre binário e CSV

```
wsl bash -c "cd dados && ../bin/converter_matriz resultado_sequencial.bin resultado_sequencial.csv"
wsl bash -c "cd dados && ../bin/converter_matriz minha_matriz.csv matriz_a.bin"
```

O formato de cada lado vem da extensão (`.bin` = binário, outra = CSV).

## O formato binário

```
bytes 0-7    assinatura "MATRIZB1"
bytes 8-11   linhas  (int32)
bytes 12-15  colunas (int32)
bytes 16-    linhas × colunas números double, linha por linha
```

Ordem de bytes da máquina (little-endian no x86). Como cada linha fica numa posição fixa do arquivo,
fork, pthreads e OpenMP gravam o resultado **em paralelo direto no arquivo final**: cada worker
escreve as suas linhas na posição delas (`pwrite`), sem arquivos de parte para juntar depois.

## Depois de gerar

Ver `manual-rodar.md` para compilar e executar as versões sobre as matrizes geradas.
