# Registro de decisões — sessão de 2026-12-02

Resumo do que foi decidido e feito nesta sessão, para retomar depois.

## 1. Análise do projeto (graphify)

- Grafo de conhecimento gerado com graphify: 113 nós, 223 arestas, 8 comunidades. Saída em `graphify-out/` (fora do git).
- O grafo foi gerado **antes** da reorganização em pastas (seção 4), então está desatualizado. Para refazer: `/graphify . --update`.

## 2. Falhas corrigidas (commit `3ff1219`, já na `main` e no GitHub)

| Falha | Correção |
|---|---|
| Célula do CSV que não é número (ex.: `abc`) virava 0 sem aviso e o resultado saía errado | `ler_matriz_csv` confere o campo com `strtod` e aborta com linha/coluna |
| Número de workers inválido no argumento (`0`, `abc`, `4x`, `5000`) virava 1 sem aviso | `ler_num_workers` valida (1 a 1024) e aborta; prompt e argumento usam a mesma função `converter_workers` |
| `manual-rodar.md` tinha uma linha quebrada (`wsl apont`) no lugar do comando `-O2` do OpenMP | comando restaurado |
| Docs contraditórios: texto do prompt de threads, nomes dos logs, "scripts" no plural, plano dizendo que não havia script de tempos, `comp_sequencial` fora dos entregáveis, ADR sem título | alinhados com o código |

Verificado: compilação sem warnings, ASan/UBSan/TSan limpos, comparador detecta divergência e arquivo ausente.

Antes do commit `3ff1219` foi feito o commit `2267042`, com os comentários didáticos que já estavam nos `cod_*`/`comp_*`.

## 3. Interface gráfica

| Decisão | Escolha | Motivo |
|---|---|---|
| Web ou nativo | **Web** | Os binários são ELF e só rodam no WSL; um servidor web dentro do WSL chama os binários direto e abre no navegador do Windows (`localhost`). Nativo no Windows exigiria `wsl -e` em toda chamada. |
| Framework | **Streamlit** (escolha do usuário) | Python, gráficos prontos (Altair), roda no WSL |
| Ambiente | **venv** (escolha do usuário) em `~/trabalho1_interface/venv` | No disco do WSL (mais rápido que `/mnt/c`) e fora do projeto |
| Objetivo | Não usar o terminal: criar matrizes, escolher métodos/threads, rodar e ver as **métricas** (tempo, speedup, eficiência), inclusive o mesmo método com várias threads | definido pelo usuário |
| Como roda os métodos | Chama os mesmos binários de `bin/` e lê o tempo impresso | Os números são os mesmos do terminal; o código C não muda |
| Repetições | Escolhidas na tela (padrão 3), métrica = mediana | No WSL2 o tempo varia mais de 15% entre execuções |
| Dados da interface | `~/trabalho1_interface/` (matrizes, resultados, `historico.csv`) | Não sobrescreve os CSVs de `dados/` |

Abas: **1 · Matrizes** (aleatória N×N ou digitada até 10×10, prévia), **2 · Executar** (métodos, threads, repetições, barra de progresso, corretude pelo comparador no fim), **3 · Métricas** (tempo × threads, speedup vs ideal, eficiência, barras, tabela, comparação entre tamanhos de N, baixar/apagar histórico).

Para abrir: `wsl bash scripts/rodar_interface.sh` → http://localhost:8501

Testada com `AppTest` do Streamlit (sem navegador): abas carregam, "Rodar" e "Gerar" funcionam sem exceção. Aberta no navegador e aprovada pelo usuário.

Primeiras medições pela interface (N=1000, 2 rodadas × 3 repetições, 16 CPUs): pthreads foi o mais rápido (4,9× com 16 workers), openmp logo atrás (4,6×) e fork o mais lento a partir de 4 workers (4,3×; piora com 32). Diferenças de ~10%, perto do ruído do WSL: refazer com N maior antes de concluir.

## 4. Organização em pastas (pensando em CUDA no futuro)

```
src/comum/          matriz.c/.h
src/multiplicacao/  sequencial.c fork.c pthreads.c openmp.c   -> bin/cod_<metodo>
src/comparador/     comparador.c/.h + sequencial.c fork.c pthreads.c openmp.c -> bin/comp_<metodo>
interface/          app.py (tela) + execucao.py (lógica, sem Streamlit) + requirements.txt
scripts/            gerar_matriz.py rodar_testes.sh rodar_interface.sh
docs/               ADR, manuais, plano, este registro
dados/              matriz_a.csv matriz_b.csv
Makefile            make | make OTIM=-O0 (bin/O0/) | make clean
README.md
```

- Fontes perderam o prefixo `cod_`/`comp_` (a pasta já diz o que são); **binários mantêm os nomes** `cod_*`/`comp_*`.
- Movidos com `git mv` (histórico preservado). Código C não mudou: includes resolvem por `-I` no Makefile.
- `rodar_testes.sh` passou a compilar pelo mesmo Makefile.
- Para adicionar CUDA: `src/multiplicacao/cuda.cu` + regra `nvcc` no Makefile + uma linha em `METODOS` (`interface/execucao.py`). Passo a passo no README.
- ADR atualizado para a versão 0.6.

## 5. Estado ao fim da sessão

- **Commitado e enviado** (`main` = `origin/main` = `3ff1219`): correções da seção 2.
- **Commitado e enviado depois:** reorganização em pastas, Makefile, interface, README, docs atualizados e este registro.

## 6. Pendências

- [x] Abrir a interface no navegador e ajustar o visual se precisar
- [x] Commit da reorganização + interface
- [ ] Streamlit escuta em todas as interfaces de rede: considerar `--server.address localhost` em `scripts/rodar_interface.sh`
- [ ] Apagar da raiz os binários antigos (`cod_fork`, `cod_openmp`, `cod_pthreads`, `cod_sequencial`, `comp_sequencial`) e os `resultado_*.csv` (7.6 MB cada) do fluxo antigo — estão fora do git
- [ ] Decidir o que fazer com `Trabalho1_Programacao_Paralela.rar` (13 MB, fora do git)
- [ ] Refazer o grafo: `/graphify . --update`
- [ ] Problemas pequenos não corrigidos: sequencial/pthreads/openmp não checam falha do `malloc` da matriz C; `preparar_afinidade` assume CPUs numeradas 0..n-1 sem buracos
- [ ] Futuro: versão CUDA

## 7. Cuidados aprendidos

- Em scripts de teste no WSL, sempre `cd DIR || exit 1` e caminhos absolutos: um `cd` que falhou fez um teste sobrescrever `matriz_a.csv` (recuperado com `git checkout`).
- `dados/matriz_*.csv` podem aparecer como modificados no `git status` só por causa do CRLF (`core.autocrlf=true`); o conteúdo é igual ao commit.
