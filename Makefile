# Compilacao do projeto Programacao Paralela (rodar no WSL/Linux, da raiz do projeto).
#
#   make              -> todos os binarios em bin/ (-O2, comparacao oficial)
#   make OTIM=-O0     -> leva sem otimizacao em bin/O0/ (bonus da apresentacao)
#   make multiplicacao | make comparador | make geradores
#   make clean
#
# MPI e CUDA sao opcionais: sem mpicc/nvcc instalados o make pula cod_mpi /
# cod_cuda com um aviso e compila o resto (ver scripts/instalar_dependencias.sh).
#
# Os binarios mantem os nomes historicos: cod_<metodo> (multiplicacao) e
# comp_<metodo> (comparador). Para um metodo novo (ex.: CUDA), basta criar
# src/multiplicacao/<metodo>.c (ou .cu com regra propria) e incluir na
# lista METODOS_* abaixo.

CC      = gcc
OTIM    ?= -O2
CFLAGS  := -std=c11 -Wall -Wextra $(OTIM)
INCLUDE := -Isrc/comum -Isrc/comparador

BIN := bin$(if $(filter -O2,$(OTIM)),,/$(subst -,,$(OTIM)))

METODOS_MULT := sequencial fork pthreads openmp
METODOS_COMP := sequencial fork pthreads openmp

COMUM      := src/comum/matriz.c
COMUM_H    := src/comum/matriz.h src/comum/aleatorio.h
COMPARADOR := src/comparador/comparador.c
COMPARADOR_H := src/comparador/comparador.h

# Flags extras por metodo (vazio para sequencial e fork).
FLAGS_pthreads := -pthread
FLAGS_openmp   := -fopenmp

# --- MPI e CUDA: so entram se a ferramenta existir. O nvcc pode estar fora do
# PATH do make (o instalador poe em /usr/local/cuda/bin).
MPICC := $(shell command -v mpicc)
NVCC  := $(or $(shell command -v nvcc),$(wildcard /usr/local/cuda/bin/nvcc))
# RTX 2060 = Turing = sm_75
ARCH_CUDA ?= sm_75

ifneq ($(and $(MPICC),$(wildcard src/multiplicacao/mpi.c)),)
METODOS_MULT += mpi
else
$(info Aviso: mpicc ou src/multiplicacao/mpi.c ausente, pulando cod_mpi)
endif
ifneq ($(and $(NVCC),$(wildcard src/multiplicacao/cuda.cu)),)
METODOS_MULT += cuda
else
$(info Aviso: nvcc ou src/multiplicacao/cuda.cu ausente, pulando cod_cuda)
endif

MULT := $(addprefix $(BIN)/cod_,$(METODOS_MULT))
COMP := $(addprefix $(BIN)/comp_,$(METODOS_COMP))
# Geradores das matrizes de entrada (binario) e conversor bin <-> CSV.
# gerar_matriz_gpu so com nvcc; gerar_matriz (CPU) gera as mesmas matrizes.
GER := $(BIN)/gerar_matriz $(BIN)/converter_matriz
ifneq ($(NVCC),)
GER += $(BIN)/gerar_matriz_gpu
endif

.PHONY: all multiplicacao comparador geradores clean

all: multiplicacao comparador geradores
multiplicacao: $(MULT)
comparador: $(COMP)
geradores: $(GER)

$(BIN):
	mkdir -p $@

# $* = nome do metodo (ex.: openmp) -> FLAGS_openmp.
$(BIN)/cod_%: src/multiplicacao/%.c $(COMUM) $(COMUM_H) | $(BIN)
	$(CC) $(CFLAGS) $(INCLUDE) $(FLAGS_$*) -o $@ $< $(COMUM)

$(BIN)/cod_mpi: src/multiplicacao/mpi.c $(COMUM) $(COMUM_H) | $(BIN)
	$(MPICC) $(CFLAGS) $(INCLUDE) -o $@ $< $(COMUM)

# matriz.c e compilado pelo gcc (C) e linkado ao .cu: o nvcc trataria o .c como C++.
# $(OTIM) vale para o codigo da CPU (nvcc) e da GPU (-Xptxas), igual as outras versoes.
$(BIN)/cod_cuda: src/multiplicacao/cuda.cu $(COMUM) $(COMUM_H) | $(BIN)
	$(CC) $(CFLAGS) $(INCLUDE) -c -o $(BIN)/matriz_cuda.o $(COMUM)
	$(NVCC) $(OTIM) -Xptxas $(OTIM) -arch=$(ARCH_CUDA) $(INCLUDE) -o $@ $< $(BIN)/matriz_cuda.o
	rm -f $(BIN)/matriz_cuda.o

$(BIN)/gerar_matriz: src/gerador/gerar_matriz.c $(COMUM) $(COMUM_H) | $(BIN)
	$(CC) $(CFLAGS) $(INCLUDE) -o $@ $< $(COMUM)

$(BIN)/converter_matriz: src/gerador/converter_matriz.c $(COMUM) $(COMUM_H) | $(BIN)
	$(CC) $(CFLAGS) $(INCLUDE) -o $@ $< $(COMUM)

$(BIN)/gerar_matriz_gpu: src/gerador/gerar_matriz_gpu.cu $(COMUM) $(COMUM_H) | $(BIN)
	$(CC) $(CFLAGS) $(INCLUDE) -c -o $(BIN)/matriz_gerador.o $(COMUM)
	$(NVCC) $(OTIM) -arch=$(ARCH_CUDA) $(INCLUDE) -o $@ $< $(BIN)/matriz_gerador.o
	rm -f $(BIN)/matriz_gerador.o

$(BIN)/comp_%: src/comparador/%.c $(COMPARADOR) $(COMUM) $(COMPARADOR_H) $(COMUM_H) | $(BIN)
	$(CC) $(CFLAGS) $(INCLUDE) $(FLAGS_$*) -o $@ $< $(COMPARADOR) $(COMUM)

clean:
	rm -rf bin
