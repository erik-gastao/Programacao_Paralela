"""Logica da interface, sem Streamlit: compilar, gerar matrizes, rodar os
binarios, guardar o historico e calcular as metricas.

Separado de app.py para poder ser testado/reusado sozinho e para que um
metodo novo (ex.: CUDA) entre so registrando-o em METODOS.
"""

import csv
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

PROJETO = Path(__file__).resolve().parent.parent
TRABALHO = Path(os.environ.get("DIR_INTERFACE", Path.home() / "trabalho1_interface"))
BIN = PROJETO / "bin"
PASTA_EXECUCAO = TRABALHO / "atual"        # matriz_a/b.csv e resultado_*.csv
HISTORICO = TRABALHO / "historico.csv"     # uma linha por execucao

sys.path.insert(0, str(PROJETO / "scripts"))
from gerar_matriz import escrever_matriz_aleatoria  # noqa: E402,F401  (reuso do gerador)


@dataclass(frozen=True)
class Metodo:
    chave: str          # usado no nome do binario: cod_<chave>, resultado_<chave>.csv
    nome: str           # exibido na tela
    paralelo: bool      # recebe numero de threads/processos?
    cor: str


# Ordem = ordem de exibicao. Para CUDA: Metodo("cuda", "CUDA", True, "#d62728")
# + regra no Makefile gerando bin/cod_cuda.
METODOS = [
    Metodo("sequencial", "Sequencial", False, "#7f7f7f"),
    Metodo("fork", "Fork", True, "#1f77b4"),
    Metodo("pthreads", "Pthreads", True, "#ff7f0e"),
    Metodo("openmp", "OpenMP", True, "#2ca02c"),
]
POR_CHAVE = {m.chave: m for m in METODOS}
COMPARADOR = "comp_openmp"

CAMPOS_HISTORICO = ["data", "rodada", "n", "metodo", "threads", "repeticao",
                    "tempo_s", "tempo_total_s", "codigo_saida"]
RE_TEMPO = re.compile(r"tempo de (?:multiplicacao|comparacao): ([0-9.]+) s")
RE_WORKERS = re.compile(r"\((\d+) (?:threads|processos)\)")


# ------------------------------------------------------------ compilacao
def compilar() -> str:
    """Roda 'make' (so recompila o que mudou). Levanta RuntimeError se falhar.
    Retorna a saida do make ('' se nada foi feito)."""
    r = subprocess.run(["make", "--no-print-directory"], cwd=PROJETO,
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"Falha ao compilar (make):\n\n{r.stdout}{r.stderr}")
    return "" if "Nothing to be done" in r.stdout else r.stdout


# -------------------------------------------------------------- matrizes
def preparar_pastas() -> None:
    PASTA_EXECUCAO.mkdir(parents=True, exist_ok=True)


def dimensoes_csv(caminho: Path):
    """(linhas, colunas) de um CSV, ou None se nao existir/estiver vazio."""
    if not caminho.exists():
        return None
    with open(caminho) as arquivo:
        primeira = arquivo.readline()
        if not primeira.strip():
            return None
        linhas = 1 + sum(1 for linha in arquivo if linha.strip())
    return linhas, primeira.count(",") + 1


def dimensoes_atuais():
    """(dim_a, dim_b, compativeis)."""
    dim_a = dimensoes_csv(PASTA_EXECUCAO / "matriz_a.csv")
    dim_b = dimensoes_csv(PASTA_EXECUCAO / "matriz_b.csv")
    return dim_a, dim_b, bool(dim_a and dim_b and dim_a[1] == dim_b[0])


def apagar_resultados() -> None:
    """Resultados antigos nao valem para matrizes novas."""
    for antigo in PASTA_EXECUCAO.glob("resultado_*.csv"):
        antigo.unlink()


def gerar_aleatorias(n: int, minimo: int, maximo: int) -> None:
    for nome in ("matriz_a.csv", "matriz_b.csv"):
        escrever_matriz_aleatoria(PASTA_EXECUCAO / nome, n, minimo, maximo)
    apagar_resultados()


def salvar_matrizes(df_a: pd.DataFrame, df_b: pd.DataFrame) -> None:
    for nome, df in (("matriz_a.csv", df_a), ("matriz_b.csv", df_b)):
        with open(PASTA_EXECUCAO / nome, "w", newline="") as arquivo:
            escritor = csv.writer(arquivo)
            for linha in df.itertuples(index=False):
                escritor.writerow(f"{float(v):.10g}" for v in linha)
    apagar_resultados()


def previa_csv(nome: str, tamanho: int = 8) -> pd.DataFrame | None:
    caminho = PASTA_EXECUCAO / nome
    if not caminho.exists():
        return None
    return pd.read_csv(caminho, header=None, nrows=tamanho).iloc[:, :tamanho]


# -------------------------------------------------------------- execucao
def executar(binario: str, threads: int | None = None) -> dict:
    """Roda bin/<binario> [threads] na pasta de execucao e le o tempo impresso."""
    cmd = [str(BIN / binario)] + ([str(threads)] if threads else [])
    inicio = time.perf_counter()
    r = subprocess.run(cmd, cwd=PASTA_EXECUCAO, capture_output=True, text=True,
                       stdin=subprocess.DEVNULL)
    total = time.perf_counter() - inicio
    saida = r.stdout + r.stderr
    tempo = RE_TEMPO.search(saida)
    workers = RE_WORKERS.search(saida)
    return {
        "tempo_s": float(tempo.group(1)) if tempo else None,
        "tempo_total_s": total,
        # Programa pode usar menos workers que o pedido (ex.: mais threads que linhas).
        "workers": int(workers.group(1)) if workers else (threads or 1),
        "codigo_saida": r.returncode,
        "saida": saida,
    }


def verificar_corretude() -> dict | None:
    """Roda o comparador. None se nao ha resultado sequencial (referencia)."""
    if not (PASTA_EXECUCAO / "resultado_sequencial.csv").exists():
        return None
    res = executar(COMPARADOR)
    res["relatorio"] = [l.strip() for l in res["saida"].splitlines() if l.startswith("  ")]
    return res


# ------------------------------------------------------------- historico
def gravar_historico(linhas: list[dict]) -> None:
    novo = not HISTORICO.exists()
    with open(HISTORICO, "a", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=CAMPOS_HISTORICO)
        if novo:
            escritor.writeheader()
        escritor.writerows(linhas)


def ler_historico() -> pd.DataFrame:
    """So execucoes validas (saida 0 e tempo lido)."""
    if not HISTORICO.exists():
        return pd.DataFrame(columns=CAMPOS_HISTORICO)
    df = pd.read_csv(HISTORICO)
    return df[(df["codigo_saida"] == 0) & df["tempo_s"].notna()]


def apagar_historico() -> None:
    HISTORICO.unlink(missing_ok=True)


# --------------------------------------------------------------- metricas
def calcular_metricas(df: pd.DataFrame, n: int) -> pd.DataFrame | None:
    """Mediana/min/max por (metodo, threads) para um N, com
    speedup = T_sequencial / T e eficiencia = speedup / threads."""
    dados = df[df["n"] == n]
    if dados.empty:
        return None
    agrupado = (dados.groupby(["metodo", "threads"])["tempo_s"]
                .agg(mediana="median", minimo="min", maximo="max", execucoes="count")
                .reset_index())
    seq = agrupado.loc[agrupado["metodo"] == "sequencial", "mediana"]
    agrupado["speedup"] = seq.iloc[0] / agrupado["mediana"] if not seq.empty else float("nan")
    agrupado["eficiencia"] = agrupado["speedup"] / agrupado["threads"]
    agrupado["Método"] = agrupado["metodo"].map(lambda c: POR_CHAVE[c].nome if c in POR_CHAVE else c)
    agrupado["n"] = n
    return agrupado
