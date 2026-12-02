# Compilacao do Trabalho 1 (rodar no WSL/Linux, da raiz do projeto).
#
#   make              -> todos os binarios em bin/ (-O2, comparacao oficial)
#   make OTIM=-O0     -> leva sem otimizacao em bin/O0/ (bonus da apresentacao)
#   make multiplicacao | make comparador
#   make clean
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
COMUM_H    := src/comum/matriz.h
COMPARADOR := src/comparador/comparador.c
COMPARADOR_H := src/comparador/comparador.h

# Flags extras por metodo (vazio para sequencial e fork).
FLAGS_pthreads := -pthread
FLAGS_openmp   := -fopenmp

MULT := $(addprefix $(BIN)/cod_,$(METODOS_MULT))
COMP := $(addprefix $(BIN)/comp_,$(METODOS_COMP))

.PHONY: all multiplicacao comparador clean

all: multiplicacao comparador
multiplicacao: $(MULT)
comparador: $(COMP)

$(BIN):
	mkdir -p $@

# $* = nome do metodo (ex.: openmp) -> FLAGS_openmp.
$(BIN)/cod_%: src/multiplicacao/%.c $(COMUM) $(COMUM_H) | $(BIN)
	$(CC) $(CFLAGS) $(INCLUDE) $(FLAGS_$*) -o $@ $< $(COMUM)

$(BIN)/comp_%: src/comparador/%.c $(COMPARADOR) $(COMUM) $(COMPARADOR_H) $(COMUM_H) | $(BIN)
	$(CC) $(CFLAGS) $(INCLUDE) $(FLAGS_$*) -o $@ $< $(COMPARADOR) $(COMUM)

clean:
	rm -rf bin
