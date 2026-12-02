# Trabalho 1 — Multiplicação de matrizes com paralelismo em memória compartilhada

C = A × B em quatro versões (Sequencial, Fork, Pthreads, OpenMP), com
comparador de corretude, bateria de testes de desempenho e interface gráfica.

## Início rápido (pelo Windows, via WSL)

```
wsl bash scripts/rodar_interface.sh     # interface em http://localhost:8501
wsl make                                # ou: compilar e usar pelo terminal
```

Detalhes em [`docs/manual-rodar.md`](docs/manual-rodar.md). Decisões de projeto em [`docs/ADR.txt`](docs/ADR.txt).

## Estrutura

```
src/
  comum/          matriz.c/.h — leitura/escrita de CSV, nº de workers, afinidade de CPU
  multiplicacao/  sequencial.c fork.c pthreads.c openmp.c   -> bin/cod_<metodo>
  comparador/     comparador.c/.h + sequencial.c fork.c pthreads.c openmp.c -> bin/comp_<metodo>
interface/        app.py (tela Streamlit) + execucao.py (compilar, rodar, métricas)
scripts/          gerar_matriz.py, rodar_testes.sh, rodar_interface.sh
docs/             ADR, manuais e plano do trabalho
dados/            matriz_a.csv, matriz_b.csv (entrada do uso pelo terminal)
Makefile          compilação de tudo (bin/; bin/O0/ com make OTIM=-O0)
```

## Adicionando um método novo (ex.: CUDA)

1. Criar `src/multiplicacao/<metodo>.c` (ou `.cu`) seguindo a mesma interface de linha de comando: lê `matriz_a.csv`/`matriz_b.csv` da pasta atual, recebe o nº de workers como argumento, imprime `tempo de multiplicacao: X s` e grava `resultado_<metodo>.csv`.
2. Incluir o método em `METODOS_MULT` no `Makefile` (para `.cu`, uma regra com `nvcc`).
3. Registrar em `METODOS` em `interface/execucao.py`.
