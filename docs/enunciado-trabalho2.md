# Enunciado — Trabalho 2 (MPI / CUDA)

Implementar a versão paralela de um algoritmo ou do processamento de um conjunto de dados, usando MPI (memória distribuída) ou CUDA (GPU), e avaliar experimentalmente o ganho de desempenho em relação à versão sequencial.

O tema é livre, desde que o problema tenha carga computacional suficiente para que os efeitos da paralelização possam ser medidos. Sugestões: Mandelbrot; Monte Carlo (π); Dijkstra em grafos grandes; N corpos; processamento de dataset real (filtros em imagens, agregações, multiplicação de matrizes etc.).

CUDA exige placa NVIDIA; sem ela, usar Google Colab com GPU. Informar no relatório o hardware utilizado (CPU, número de núcleos, modelo da GPU e memória).

## Requisitos

- Implementar uma versão sequencial de referência e a versão paralela do mesmo problema.
- Verificar se a versão paralela produz o mesmo resultado que a sequencial (ou equivalente, em métodos estocásticos).
- Executar os testes com pelo menos três tamanhos de entrada diferentes.

## Apresentar, em tabelas e gráficos

- tempo de execução sequencial e paralelo, usando a **média** de várias execuções;
- speedup (S = Ts / Tp);
- eficiência (E = S / p), no caso de MPI, variando o número de processos;
- no caso de CUDA, a comparação entre diferentes configurações de blocos e threads, e a indicação do tempo gasto com cópias entre CPU e GPU;
- breve discussão: onde o ganho foi maior, quais gargalos foram encontrados e relação com a Lei de Amdahl.

## Entregar

- código-fonte das versões sequencial e paralela (ou notebook do Colab com saídas);
- instruções de compilação e execução;
- relatório em PDF: descrição do problema, estratégia de paralelização, metodologia dos testes e análise de desempenho;
- datasets utilizados, ou link para eles, caso sejam grandes.

Grupos de até 3 integrantes.

## Decisões do grupo (2026-12-06)

- Implementar **MPI e CUDA** (o enunciado pede um; fazemos os dois).
- Problema: multiplicação de matrizes, reaproveitando o Trabalho 1 (sequencial = referência).
- Refazer todas as medições (Sequencial, Fork, Pthreads, OpenMP, MPI, CUDA) e mostrar as métricas de todos os modelos na interface.
- Projeto renomeado para "Programação Paralela" (repo/pasta `Programacao_Paralela`).
