Projeção T(N) = T(4000) × (N/4000)³ (CUDA: kernel × fator³ + cópias × fator²). Validação: prever N=4000 a partir de N=3000.

| Configuração | Medido N=4000 | Erro ao prever N=4000 | N=5000 | N=10000 | N=15000 | N=20000 |
|---|---:|---:|---:|---:|---:|---:|
| Sequencial | 49,5 s | +1% | 1,6 min | 12,9 min | 43,5 min | 1,7 h |
| Fork (6) | 12,9 s | -2% | 25,2 s | 3,4 min | 11,4 min | 26,9 min |
| Pthreads (6) | 12,1 s | -2% | 23,6 s | 3,2 min | 10,6 min | 25,2 min |
| OpenMP (6) | 12,1 s | -1% | 23,6 s | 3,1 min | 10,6 min | 25,1 min |
| MPI (6) | 21,7 s | +1% | 42,3 s | 5,6 min | 19,0 min | 45,1 min |
| CUDA (bloco 32×32 ingenuo) | 0,6 s | +13% | 1,2 s | 9,0 s | 29,6 s | 1,2 min |
| CUDA (bloco 16×16 tiling) | 0,7 s | +9% | 1,3 s (medido 1,2 s) | 9,3 s (medido 8,9 s) | 30,5 s (medido 29,3 s) | 1,2 min (medido 1,1 min) |
