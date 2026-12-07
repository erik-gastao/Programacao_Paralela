"""Logica da interface, sem Streamlit: compilar, gerar matrizes, rodar os
binarios, guardar o historico e calcular as metricas.

Separado de app.py para poder ser testado/reusado sozinho e para que um
metodo novo (ex.: CUDA) entre so registrando-o em METODOS.
"""

import csv
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

PROJETO = Path(__file__).resolve().parent.parent
TRABALHO = Path(os.environ.get("DIR_INTERFACE", Path.home() / "programacao_paralela" / "interface"))
BIN = PROJETO / "bin"
PASTA_EXECUCAO = TRABALHO / "atual"        # matriz_a/b.bin e resultado_*.bin
HISTORICO = TRABALHO / "historico.csv"     # uma linha por execucao


@dataclass(frozen=True)
class Metodo:
    chave: str          # usado no nome do binario: cod_<chave>, resultado_<chave>.bin
    nome: str           # exibido na tela
    tipo: str           # "seq" | "cpu" (threads/processos, inclui MPI) | "gpu" (CUDA)
    cor: str


# Ordem = ordem de exibicao. Metodo novo: registrar aqui + regra no Makefile.
METODOS = [
    Metodo("sequencial", "Sequencial", "seq", "#7f7f7f"),
    Metodo("fork", "Fork", "cpu", "#1f77b4"),
    Metodo("pthreads", "Pthreads", "cpu", "#ff7f0e"),
    Metodo("openmp", "OpenMP", "cpu", "#2ca02c"),
    Metodo("mpi", "MPI", "cpu", "#9467bd"),
    Metodo("cuda", "CUDA", "gpu", "#d62728"),
]
POR_CHAVE = {m.chave: m for m in METODOS}
COMPARADOR = "comp_openmp"
# --oversubscribe: permite mais processos que nucleos (8 e 16 nos testes).
MPIRUN = ["mpirun", "--oversubscribe"]

# Tempos extras que os programas imprimem como "| nome: X s".
EXTRAS = ["comunicacao", "calculo", "espera", "copia_h2d", "kernel", "copia_d2h"]
CAMPOS_HISTORICO = ["data", "rodada", "n", "metodo", "config", "workers", "repeticao",
                    "tempo_s", "tempo_total_s", *EXTRAS, "codigo_saida"]
RE_TEMPO = re.compile(r"tempo de (?:multiplicacao|comparacao): ([0-9.]+) s")
RE_WORKERS = re.compile(r"\((\d+) (?:threads|processos)\)")
RE_EXTRA = re.compile(r"\|\s*(\w+): ([0-9.]+) s")


# ------------------------------------------------------------ compilacao
def compilar() -> str:
    """Roda 'make' (so recompila o que mudou). Levanta RuntimeError se falhar.
    Retorna a saida do make ('' se nada foi feito)."""
    try:
        r = subprocess.run(["make", "--no-print-directory"], cwd=PROJETO,
                           capture_output=True, text=True)
    except OSError as erro:   # make nao instalado
        raise RuntimeError(f"make nao encontrado ({erro})") from erro
    if r.returncode != 0:
        raise RuntimeError(f"Falha ao compilar (make):\n\n{r.stdout}{r.stderr}")
    return "" if "Nothing to be done" in r.stdout else r.stdout


# -------------------------------------------------------------- matrizes
# Formato binario dos programas C (src/comum/matriz.c): "MATRIZB1", linhas e
# colunas (int32) e depois os doubles linha por linha. CSV continua aceito.
ASSINATURA_BIN = b"MATRIZB1"
TAM_CABECALHO = 16


def preparar_pastas() -> None:
    PASTA_EXECUCAO.mkdir(parents=True, exist_ok=True)


def arquivo_matriz(nome_base: str, pasta: Path | None = None) -> Path | None:
    """'matriz_a' -> matriz_a.bin ou matriz_a.csv, a mesma regra dos programas
    C (ler_entrada): se existirem os dois, vale o mais recente; empate, .bin."""
    pasta = pasta or PASTA_EXECUCAO
    bin_, csv_ = pasta / f"{nome_base}.bin", pasta / f"{nome_base}.csv"
    existentes = [c for c in (bin_, csv_) if c.exists()]
    if not existentes:
        return None
    if len(existentes) == 2 and csv_.stat().st_mtime_ns > bin_.stat().st_mtime_ns:
        return csv_
    return existentes[0]


def _cabecalho_bin(caminho: Path):
    """(linhas, colunas) do cabecalho de um .bin, ou None se invalido."""
    with open(caminho, "rb") as arquivo:
        cabecalho = arquivo.read(TAM_CABECALHO)
    if len(cabecalho) < TAM_CABECALHO or cabecalho[:8] != ASSINATURA_BIN:
        return None
    linhas, colunas = np.frombuffer(cabecalho[8:], dtype=np.int32)
    return int(linhas), int(colunas)


def dimensoes(caminho: Path | None):
    """(linhas, colunas) de um .bin (so le o cabecalho) ou de um CSV; None se
    nao existir ou estiver vazio/invalido."""
    if caminho is None or not caminho.exists():
        return None
    if caminho.suffix == ".bin":
        return _cabecalho_bin(caminho)
    with open(caminho) as arquivo:
        primeira = arquivo.readline()
        if not primeira.strip():
            return None
        linhas = 1 + sum(1 for linha in arquivo if linha.strip())
    return linhas, primeira.count(",") + 1


def dimensoes_atuais():
    """(dim_a, dim_b, compativeis)."""
    dim_a = dimensoes(arquivo_matriz("matriz_a"))
    dim_b = dimensoes(arquivo_matriz("matriz_b"))
    return dim_a, dim_b, bool(dim_a and dim_b and dim_a[1] == dim_b[0])


def apagar_resultados() -> None:
    """Resultados antigos nao valem para matrizes novas."""
    for antigo in PASTA_EXECUCAO.glob("resultado_*"):
        antigo.unlink()


def gerador() -> Path:
    """gerar_matriz_gpu se existir (GPU), senao gerar_matriz (CPU). Os dois
    geram as mesmas matrizes para a mesma semente."""
    gpu = BIN / "gerar_matriz_gpu"
    return gpu if gpu.exists() else BIN / "gerar_matriz"


def gerar_aleatorias(n: int, minimo: int, maximo: int, semente: int | None = None) -> str:
    """Gera matriz_a.bin e matriz_b.bin N x N com o gerador compilado (GPU ou
    CPU). Retorna a linha que ele imprime (tempos e semente). RuntimeError se falhar."""
    semente = int(time.time()) if semente is None else semente
    if not gerador().exists():
        raise RuntimeError("Gerador nao compilado (bin/gerar_matriz): rode make no WSL.")
    r = subprocess.run([str(gerador()), str(n), str(semente), str(minimo), str(maximo)],
                       cwd=PASTA_EXECUCAO, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"Falha ao gerar as matrizes:\n\n{r.stdout}{r.stderr}")
    apagar_resultados()
    return r.stdout.strip()


def escrever_matriz_bin(caminho: Path, valores) -> None:
    """Grava uma matriz (DataFrame ou array 2D) no formato binario."""
    arr = np.ascontiguousarray(np.asarray(valores, dtype=np.float64))
    with open(caminho, "wb") as arquivo:
        arquivo.write(ASSINATURA_BIN)
        arquivo.write(np.array(arr.shape, dtype=np.int32).tobytes())
        arquivo.write(arr.tobytes())


def ler_matriz(caminho: Path) -> np.ndarray:
    """Le uma matriz .bin ou CSV inteira."""
    if caminho.suffix == ".bin":
        dims = _cabecalho_bin(caminho)
        if dims is None:
            raise ValueError(f"{caminho} nao e uma matriz binaria valida")
        return np.fromfile(caminho, dtype=np.float64, offset=TAM_CABECALHO).reshape(dims)
    return np.loadtxt(caminho, delimiter=",", ndmin=2)


def salvar_matrizes(df_a: pd.DataFrame, df_b: pd.DataFrame) -> None:
    """Matrizes digitadas na tela -> matriz_a.bin e matriz_b.bin."""
    for nome, df in (("matriz_a", df_a), ("matriz_b", df_b)):
        escrever_matriz_bin(PASTA_EXECUCAO / f"{nome}.bin", df)
        (PASTA_EXECUCAO / f"{nome}.csv").unlink(missing_ok=True)
    apagar_resultados()


def previa(nome_base: str, tamanho: int = 8) -> pd.DataFrame | None:
    """Canto superior esquerdo (tamanho x tamanho) de uma matriz, sem ler o
    arquivo inteiro (num .bin de 800 MB so le as primeiras linhas)."""
    caminho = arquivo_matriz(nome_base)
    if caminho is None:
        return None
    if caminho.suffix == ".bin":
        dims = _cabecalho_bin(caminho)
        if dims is None:
            return None
        linhas = min(tamanho, dims[0])
        bloco = np.fromfile(caminho, dtype=np.float64, count=linhas * dims[1],
                            offset=TAM_CABECALHO).reshape(linhas, dims[1])
        return pd.DataFrame(bloco[:, :tamanho])
    return pd.read_csv(caminho, header=None, nrows=tamanho).iloc[:, :tamanho]


# -------------------------------------------------------------- execucao
def metodos_disponiveis() -> list[Metodo]:
    """So os metodos cujo binario existe em bin/ (MPI/CUDA podem nao estar
    instalados). MPI tambem precisa do mpirun: um cod_mpi que sobrou de antes
    nao roda sem ele."""
    return [m for m in METODOS if (BIN / f"cod_{m.chave}").exists()
            and (m.chave != "mpi" or shutil.which(MPIRUN[0]))]


def montar_comando(metodo: Metodo, config: str) -> list[str]:
    """Linha de comando de um metodo para uma configuracao:
    cpu -> nº de threads/processos ("4"); gpu -> "<bloco>-<kernel>[-float]"
    ("16-tiling" em double, "16-tiling-float" em float)."""
    binario = str(BIN / f"cod_{metodo.chave}")
    if metodo.tipo == "seq":
        return [binario]
    if metodo.chave == "mpi":
        return MPIRUN + ["-np", str(config), binario]
    if metodo.tipo == "gpu":
        return [binario] + str(config).split("-")
    return [binario, str(config)]


def ler_saida(texto: str) -> dict:
    """Extrai o que o programa imprime: tempo_s, workers e os extras
    ("| copia_h2d: 0.1 s" -> copia_h2d). Ausentes ficam None."""
    tempo = RE_TEMPO.search(texto)
    workers = RE_WORKERS.search(texto)
    resultado = {
        "tempo_s": float(tempo.group(1)) if tempo else None,
        "workers": int(workers.group(1)) if workers else None,
    }
    for nome, valor in RE_EXTRA.findall(texto):
        resultado[nome] = float(valor)
    return resultado


def _rodar(cmd: list[str]) -> dict:
    inicio = time.perf_counter()
    r = subprocess.run(cmd, cwd=PASTA_EXECUCAO, capture_output=True, text=True,
                       stdin=subprocess.DEVNULL)
    saida = r.stdout + r.stderr
    return {**ler_saida(saida), "tempo_total_s": time.perf_counter() - inicio,
            "codigo_saida": r.returncode, "saida": saida}


def executar(metodo: Metodo, config: str = "") -> dict:
    """Roda um metodo numa configuracao (ver montar_comando) e le o que ele imprime."""
    res = _rodar(montar_comando(metodo, config))
    if res["workers"] is None:
        # Programa pode usar menos workers que o pedido (mais threads que linhas);
        # sem informacao, vale o pedido. GPU e sequencial contam como 1.
        res["workers"] = int(config) if metodo.tipo == "cpu" and str(config).isdigit() else 1
    return res


def verificar_corretude() -> dict | None:
    """Roda o comparador. None se nao ha resultado sequencial (referencia)."""
    if not (PASTA_EXECUCAO / "resultado_sequencial.bin").exists():
        return None
    res = _rodar([str(BIN / COMPARADOR)])
    res["relatorio"] = [l.strip() for l in res["saida"].splitlines() if l.startswith("  ")]
    return res


# ------------------------------------------------------------- historico
def _normalizar_historico(df: pd.DataFrame) -> pd.DataFrame:
    """Leva um historico (formato novo ou antigo) ao formato atual: coluna
    'threads' vira workers/config, campos ausentes viram NaN, config e texto."""
    if "config" not in df.columns and "threads" in df.columns:
        df["workers"] = df["threads"]
        df["config"] = df["threads"].astype(str)
    for coluna in CAMPOS_HISTORICO:
        if coluna not in df.columns:
            df[coluna] = float("nan")
    df["config"] = df["config"].fillna("").astype(str)
    df.loc[df["metodo"] == "sequencial", "config"] = ""
    return df[CAMPOS_HISTORICO]


def _migrar_historico_antigo() -> None:
    """Se o arquivo existe com cabecalho diferente do atual (formato antigo),
    reescreve no formato atual antes de acrescentar linhas novas; senao o
    pandas nao consegue mais ler (linhas com mais campos que o cabecalho)."""
    with open(HISTORICO, newline="") as arquivo:
        cabecalho = next(csv.reader(arquivo), [])
    if cabecalho != CAMPOS_HISTORICO:
        df = _normalizar_historico(pd.read_csv(HISTORICO, dtype={"config": str}))
        df.to_csv(HISTORICO, index=False)


def gravar_historico(linhas: list[dict]) -> None:
    if HISTORICO.exists():
        _migrar_historico_antigo()
    novo = not HISTORICO.exists()
    with open(HISTORICO, "a", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=CAMPOS_HISTORICO, restval="")
        if novo:
            escritor.writeheader()
        escritor.writerows(linhas)


def ler_historico() -> pd.DataFrame:
    """So execucoes validas (saida 0 e tempo lido). Aceita o formato antigo
    (coluna 'threads', sem extras): vira config = threads e extras vazios."""
    if not HISTORICO.exists():
        return pd.DataFrame(columns=CAMPOS_HISTORICO)
    df = _normalizar_historico(pd.read_csv(HISTORICO, dtype={"config": str}))
    return df[(df["codigo_saida"] == 0) & df["tempo_s"].notna()]


def historico_de_execucoes(caminho: Path) -> pd.DataFrame:
    """Converte o execucoes.csv da bateria (scripts/rodar_testes.sh) para o
    formato do historico da interface, so as multiplicacoes validas. Assim os
    mesmos calculos (calcular_metricas) servem a tela e aos graficos do relatorio."""
    bruto = pd.read_csv(caminho, dtype={"config": str, "extras": str})
    bruto = bruto[bruto["fase"] == "multiplicacao"].copy()
    df = pd.DataFrame({
        "data": "", "rodada": "bateria", "n": bruto["n"],
        "metodo": bruto["programa"].str.removeprefix("cod_"),
        "config": bruto["config"].where(bruto["config"] != "-", ""),
        "workers": bruto["workers"], "repeticao": bruto["execucao"],
        "tempo_s": bruto["tempo_medido_s"], "tempo_total_s": bruto["tempo_total_processo_s"],
        "codigo_saida": bruto["codigo_saida"],
    })
    for extra in EXTRAS:
        df[extra] = float("nan")
    for indice, texto in bruto["extras"].fillna("").items():
        for par in filter(None, texto.split(";")):
            nome, valor = par.split("=")
            df.loc[indice, nome] = float(valor)
    df["config"] = df["config"].fillna("").astype(str)
    return df[(df["codigo_saida"] == 0) & df["tempo_s"].notna()].reset_index(drop=True)[CAMPOS_HISTORICO]


def apagar_historico() -> None:
    HISTORICO.unlink(missing_ok=True)


# --------------------------------------------------------------- metricas
def calcular_metricas(df: pd.DataFrame, n: int) -> pd.DataFrame | None:
    """Uma linha por (metodo, config) para um N: media, desvio, mediana, min, max
    e os extras (media). Com a media sequencial: speedup = Ts / T; so para CPU/MPI
    eficiencia = speedup / workers e Karp-Flatt (fracao serial estimada,
    (1/S - 1/p) / (1 - 1/p)); so para CUDA speedup_kernel = Ts / T do kernel."""
    dados = df[df["n"] == n]
    if dados.empty:
        return None
    dados = dados.copy()
    for coluna in EXTRAS:
        if coluna not in dados.columns:
            dados[coluna] = float("nan")
    agrupado = (dados.groupby(["metodo", "config"], sort=False)
                .agg(media=("tempo_s", "mean"), desvio=("tempo_s", "std"),
                     mediana=("tempo_s", "median"), minimo=("tempo_s", "min"),
                     maximo=("tempo_s", "max"), execucoes=("tempo_s", "count"),
                     workers=("workers", "first"),
                     **{e: (e, "mean") for e in EXTRAS})
                .reset_index())
    agrupado["desvio"] = agrupado["desvio"].fillna(0.0)
    agrupado["workers"] = agrupado["workers"].fillna(1).astype(int)
    agrupado["tipo"] = agrupado["metodo"].map(lambda c: POR_CHAVE[c].tipo if c in POR_CHAVE else "cpu")
    seq = agrupado.loc[agrupado["metodo"] == "sequencial", "media"]
    t_seq = seq.iloc[0] if not seq.empty else float("nan")
    agrupado["speedup"] = t_seq / agrupado["media"]
    cpu = agrupado["tipo"] == "cpu"
    agrupado["eficiencia"] = (agrupado["speedup"] / agrupado["workers"]).where(cpu)
    inv_p = 1.0 / agrupado["workers"]
    karp = ((1.0 / agrupado["speedup"] - inv_p) / (1.0 - inv_p)).where(cpu & (agrupado["workers"] > 1))
    agrupado["karp_flatt"] = karp
    agrupado["speedup_kernel"] = (t_seq / agrupado["kernel"]).where(agrupado["tipo"] == "gpu")
    agrupado["Método"] = agrupado["metodo"].map(lambda c: POR_CHAVE[c].nome if c in POR_CHAVE else c)
    agrupado["n"] = n
    return agrupado


def tempo_legivel(segundos: float) -> str:
    """Tempo em s, min, h ou dias, com virgula decimal ('1,7 h')."""
    if segundos is None or pd.isna(segundos):
        return "—"
    for limite, divisor, unidade in ((60, 1, "s"), (3600, 60, "min"), (86400, 3600, "h")):
        if segundos < limite:
            return f"{segundos / divisor:.1f} {unidade}".replace(".", ",")
    return f"{segundos / 86400:.1f} dias".replace(".", ",")


# ------------------------------------------------------- fontes de dados
# Medicoes salvas no projeto (vao para o relatorio): a bateria oficial
# (scripts/rodar_testes.sh) e o CUDA com N grandes (scripts/cuda_grande.sh).
DADOS = PROJETO / "relatorio" / "dados"
FONTE_INTERFACE = "Execuções desta interface"


def fontes_de_dados() -> dict[str, Path | None]:
    """Nome exibido -> execucoes.csv (None = historico desta interface)."""
    fontes: dict[str, Path | None] = {}
    baterias = sorted(DADOS.glob("bateria-*/execucoes.csv"))
    if baterias:
        data = baterias[-1].parent.name.removeprefix("bateria-")
        fontes[f"Bateria oficial ({data}, N = 1000 a 4000, todos os métodos)"] = baterias[-1]
    grande = DADOS / "cuda-grande" / "execucoes.csv"
    if grande.exists():
        fontes["CUDA com N grandes (5000 a 20000, double × float)"] = grande
    fontes[FONTE_INTERFACE] = None
    return fontes


def carregar_fonte(caminho: Path | None) -> pd.DataFrame:
    return ler_historico() if caminho is None else historico_de_execucoes(caminho)


def hardware_da_fonte(caminho: Path | None) -> dict:
    """CPU e GPU da maquina onde uma medicao salva foi feita, lidas do cabecalho
    dos logs ao lado do execucoes.csv ("# CPU: ...", "# GPU: ..."). Assim, abrir a
    interface em outra maquina (ex.: notebook sem GPU) mostra o hardware certo."""
    info: dict = {}
    if caminho is None:
        return info
    for log in sorted(caminho.parent.glob("*.txt")):
        with open(log, encoding="utf-8", errors="replace") as arquivo:
            for linha in arquivo:
                if not linha.startswith("#"):
                    break                      # fim do cabecalho
                for chave in ("CPU", "GPU"):
                    if linha.startswith(f"# {chave}:") and chave not in info:
                        info[chave] = linha.split(":", 1)[1].strip()
        if len(info) == 2:
            break
    return info


# ------------------------------------------------------------- projecao
# "Regra de 3" sobre N^3: a multiplicacao faz N^3 multiplicacoes, entao o
# tempo cresce com o cubo de N (dobrar N -> 8x o tempo). No CUDA so o kernel
# cresce com N^3; as copias movem 3 matrizes de N^2 numeros (crescem com N^2).
ALVOS_PROJECAO = (5000, 10000, 15000, 20000)
CONFIG_CUDA_GRANDE = "16-tiling"   # configuracao medida por scripts/cuda_grande.sh


def projetar_tempo(linha: pd.Series, n0: int, n: int) -> float:
    """Tempo de uma configuracao medida em n0 (linha de calcular_metricas) projetado para n."""
    fator = n / n0
    if linha["tipo"] == "gpu" and pd.notna(linha.get("kernel")):
        copias = linha["copia_h2d"] + linha["copia_d2h"]
        return linha["kernel"] * fator ** 3 + copias * fator ** 2
    return linha["media"] * fator ** 3


def tabela_projecao(bateria: pd.DataFrame, grande: pd.DataFrame | None = None,
                    alvos=ALVOS_PROJECAO) -> pd.DataFrame:
    """Uma linha por configuracao: a melhor de cada metodo no maior N da bateria
    (n0), mais a do CUDA usada nos N grandes. Colunas: metodo, Método, config,
    tipo, n0, medido_n0, previsto_n0 (projecao a partir do N anterior, para
    validar a regra), erro_pct, proj_<n> e, no CUDA, medido_<n> (se houver)."""
    tamanhos = sorted(bateria["n"].unique())
    n0 = tamanhos[-1]
    n_ant = tamanhos[-2] if len(tamanhos) > 1 else None
    met0 = calcular_metricas(bateria, n0)
    met_ant = calcular_metricas(bateria, n_ant) if n_ant else None
    escolhidas = melhores_por_metodo(met0)
    extra = met0[(met0["metodo"] == "cuda") & (met0["config"] == CONFIG_CUDA_GRANDE)]
    if not extra.empty and not ((escolhidas["metodo"] == "cuda")
                                & (escolhidas["config"] == CONFIG_CUDA_GRANDE)).any():
        escolhidas = pd.concat([escolhidas, extra], ignore_index=True)

    medido = {}
    if grande is not None and not grande.empty:
        for (n, config), grupo in grande.groupby(["n", "config"]):
            medido[(int(n), config)] = grupo["tempo_s"].mean()

    linhas = []
    for _, l in escolhidas.iterrows():
        previsto = float("nan")
        if met_ant is not None:
            ant = met_ant[(met_ant["metodo"] == l["metodo"]) & (met_ant["config"] == l["config"])]
            if not ant.empty:
                previsto = projetar_tempo(ant.iloc[0], n_ant, n0)
        r = {"metodo": l["metodo"], "Método": l["Método"], "config": l["config"],
             "tipo": l["tipo"], "n0": n0, "n_anterior": n_ant, "medido_n0": l["media"],
             "previsto_n0": previsto, "erro_pct": (previsto / l["media"] - 1) * 100}
        for n in alvos:
            r[f"proj_{n}"] = projetar_tempo(l, n0, n)
            r[f"medido_{n}"] = medido.get((n, l["config"]), float("nan"))
        linhas.append(r)
    return pd.DataFrame(linhas)


def melhores_por_metodo(met: pd.DataFrame) -> pd.DataFrame:
    """A configuracao de menor tempo medio de cada metodo, na ordem de METODOS."""
    melhores = met.loc[met.groupby("metodo")["media"].idxmin()]
    ordem = {m.chave: i for i, m in enumerate(METODOS)}
    return melhores.sort_values("metodo", key=lambda c: c.map(lambda x: ordem.get(x, 99))).reset_index(drop=True)


def info_hardware() -> dict:
    """CPU, nucleos fisicos, RAM e GPU da maquina (para o relatorio)."""
    cpu, ram_gb = "desconhecida", 0.0
    try:
        for linha in open("/proc/cpuinfo"):
            if linha.startswith("model name"):
                cpu = linha.split(":", 1)[1].strip()
                break
        for linha in open("/proc/meminfo"):
            if linha.startswith("MemTotal"):
                ram_gb = round(int(linha.split()[1]) / 1024 / 1024, 1)
                break
    except OSError:
        pass
    nucleos = os.cpu_count() or 1
    try:
        r = subprocess.run(["lscpu", "-p=CORE,SOCKET"], capture_output=True, text=True)
        fisicos = {l for l in r.stdout.splitlines() if l and not l.startswith("#")}
        if fisicos:
            nucleos = len(fisicos)
    except OSError:
        pass
    gpu, gpu_mem_gb = "ausente", 0.0
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            nome, mem = r.stdout.splitlines()[0].rsplit(",", 1)
            gpu, gpu_mem_gb = nome.strip(), round(float(mem) / 1024, 1)
    except (OSError, ValueError):
        pass
    return {"cpu": cpu, "nucleos": nucleos, "ram_gb": ram_gb, "gpu": gpu, "gpu_mem_gb": gpu_mem_gb}
