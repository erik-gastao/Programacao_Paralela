# Manual — como criar as matrizes de entrada

Duas formas de preencher `dados/matriz_a.csv` e `dados/matriz_b.csv` (ou use a interface, que tem as duas: ver `manual-rodar.md`, seção 1): manualmente ou com o script gerador `scripts/gerar_matriz.py`.

## Opção 1 — Script gerador (recomendado)

`scripts/gerar_matriz.py` gera **as duas matrizes numa única execução** (`matriz_a.csv` e `matriz_b.csv`), N×N, com valores inteiros aleatórios de 0 a 99. A única coisa perguntada é o tamanho — as duas saem sempre do mesmo tamanho, mas com conteúdo distinto entre si.

### Rodar

```
wsl bash -c "cd dados && python3 ../scripts/gerar_matriz.py"
```

Pergunta:

```
Tamanho das matrizes:
```

Digitar um número inteiro (ex.: `300`) e apertar Enter.

### Exemplo

```
$ wsl bash -c "cd dados && python3 ../scripts/gerar_matriz.py"
Tamanho das matrizes: 300
matriz_a.csv e matriz_b.csv geradas: 300x300, valores aleatorios de 0 a 99
```

Como as matrizes são sempre quadradas (N×N) neste trabalho e as duas saem com o mesmo N na mesma execução, a compatibilidade pra multiplicação (colunas de A = linhas de B) já sai garantida — não precisa se preocupar em digitar tamanhos diferentes.

## Opção 2 — Editar manualmente

Abrir `dados/matriz_a.csv`/`dados/matriz_b.csv` num editor de texto e digitar os valores: uma linha do arquivo = uma linha da matriz, valores separados por vírgula, sem cabeçalho. Ex. matriz 3×3:

```
1,6,4
2,5,1
4,8,2
```

Útil pra matrizes pequenas de teste (2×2, 3×3, 4×4), conferíveis de cabeça. Pros testes de desempenho (N = 1000, 2000, 3000, 4000), usar a Opção 1 ou a bateria automática `scripts/rodar_testes.sh` (ver `manual-rodar.md`).

## Depois de gerar

Ver `manual-rodar.md` pra compilar e executar as versões (sequencial/fork/pthreads/openmp) sobre as matrizes geradas.
