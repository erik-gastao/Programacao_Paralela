"""Gera as figuras e tabelas do relatorio a partir da bateria de testes.

Uso (dentro do WSL, com o venv da interface):
    ~/programacao_paralela/venv/bin/python scripts/gerar_graficos.py [execucoes.csv] [pasta_saida]

Padroes: testes/execucoes.csv (saida de scripts/rodar_testes.sh) e relatorio/.
Os calculos (media, speedup, eficiencia, Karp-Flatt) sao os mesmos da interface:
vem de interface/execucao.py.

Saida:
    <pasta>/figuras/tempo_por_metodo_N<n>.png   melhor tempo medio de cada metodo (log)
    <pasta>/figuras/speedup_cpu_N<n>.png        speedup x workers (com o ideal)
    <pasta>/figuras/eficiencia_cpu_N<n>.png     eficiencia x workers
    <pasta>/figuras/karp_flatt_N<n>.png         fracao serial estimada x workers
    <pasta>/figuras/cuda_configs_N<n>.png       tempo por etapa em cada bloco/kernel
    <pasta>/figuras/speedup_vs_n.png            speedup do melhor de cada metodo x N
    <pasta>/tabelas/metricas_N<n>.csv e .md     tabela completa de cada N
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # sem janela: so grava arquivos
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "interface"))
import execucao as ex  # noqa: E402

DPI = 150
COR = {m.chave: m.cor for m in ex.METODOS}
NOME = {m.chave: m.nome for m in ex.METODOS}


def rotulo_cuda(config: str) -> str:
    bloco, kernel, *precisao = config.split("-")
    return f"bloco {bloco}x{bloco}\n{kernel}" + (f"\n{precisao[0]}" if precisao else "")


def ordem_cuda(config: str):
    bloco, kernel, *precisao = config.split("-")
    return (precisao[0] if precisao else "double", kernel, int(bloco))


def salvar(fig, caminho: Path) -> None:
    fig.tight_layout()
    fig.savefig(caminho, dpi=DPI)
    plt.close(fig)
    print("  ", caminho)


def fig_tempo_por_metodo(melhores, n, pasta):
    fig, ax = plt.subplots(figsize=(7, 4))
    barras = ax.bar([NOME[m] for m in melhores["metodo"]], melhores["media"],
                    color=[COR[m] for m in melhores["metodo"]],
                    yerr=melhores["desvio"], capsize=3)
    ax.set_yscale("log")
    ax.set_ylabel("tempo médio (s, escala log)")
    ax.set_title(f"Melhor configuração de cada método — N = {n}")
    for barra, (_, linha) in zip(barras, melhores.iterrows()):
        ax.annotate(f"{linha['media']:.3f}s", (barra.get_x() + barra.get_width() / 2, linha["media"]),
                    ha="center", va="bottom", fontsize=8)
    salvar(fig, pasta / f"tempo_por_metodo_N{n}.png")


def fig_cpu(met, n, coluna, titulo, nome_arquivo, pasta, ideal=False, minimo_workers=1):
    cpu = met[(met["tipo"] == "cpu") & (met["workers"] >= minimo_workers)]
    if cpu.empty or cpu[coluna].isna().all():
        return
    fig, ax = plt.subplots(figsize=(6, 4))
    for chave, grupo in cpu.groupby("metodo", sort=False):
        grupo = grupo.sort_values("workers")
        ax.plot(grupo["workers"], grupo[coluna], marker="o", color=COR[chave], label=NOME[chave])
    if ideal:
        xs = sorted(cpu["workers"].unique())
        ax.plot(xs, xs, "--", color="#999", label="ideal")
    ax.set_xlabel("threads / processos")
    ax.set_ylabel(titulo)
    ax.set_title(f"{titulo} — N = {n}")
    ax.set_xticks(sorted(cpu["workers"].unique()))
    ax.grid(alpha=0.3)
    ax.legend()
    salvar(fig, pasta / f"{nome_arquivo}_N{n}.png")


def fig_cuda(met, n, pasta):
    gpu = met[met["tipo"] == "gpu"].copy()
    if gpu.empty:
        return
    gpu["ordem"] = gpu["config"].map(ordem_cuda)
    gpu = gpu.sort_values("ordem")
    fig, ax = plt.subplots(figsize=(7, 4))
    posicoes = range(len(gpu))
    base = [0.0] * len(gpu)
    for coluna, nome, cor in (("copia_h2d", "cópia CPU→GPU", "#9ecae1"),
                              ("kernel", "kernel", "#d62728"),
                              ("copia_d2h", "cópia GPU→CPU", "#fdae6b")):
        ax.bar(posicoes, gpu[coluna], bottom=base, label=nome, color=cor)
        base = [b + v for b, v in zip(base, gpu[coluna])]
    ax.set_xticks(list(posicoes))
    ax.set_xticklabels([rotulo_cuda(c) for c in gpu["config"]], fontsize=8)
    ax.set_ylabel("tempo médio (s)")
    ax.set_title(f"CUDA: tempo por etapa — N = {n}")
    ax.set_ylim(0, max(base) * 1.3)   # espaco para a legenda nao cobrir as barras
    ax.legend(loc="upper left", ncol=3, fontsize=8)
    salvar(fig, pasta / f"cuda_configs_N{n}.png")


def fig_speedup_vs_n(todas, pasta):
    dados = todas[todas["metodo"] != "sequencial"]
    if dados["n"].nunique() < 2:
        return
    fig, ax = plt.subplots(figsize=(6, 4))
    for chave, grupo in dados.groupby("metodo", sort=False):
        grupo = grupo.sort_values("n")
        ax.plot(grupo["n"], grupo["speedup"], marker="o", color=COR[chave], label=NOME[chave])
    ax.set_xlabel("N (matriz N×N)")
    ax.set_ylabel("speedup (Ts / Tp)")
    ax.set_title("Speedup do melhor de cada método")
    ax.set_xticks(sorted(dados["n"].unique()))
    ax.grid(alpha=0.3)
    ax.legend()
    salvar(fig, pasta / "speedup_vs_n.png")


def tabela(met, n, pasta):
    t = met[["Método", "config", "workers", "media", "desvio", "mediana", "minimo", "maximo",
             "execucoes", "speedup", "eficiencia", "karp_flatt", "speedup_kernel",
             "comunicacao", "calculo", "espera", "copia_h2d", "kernel", "copia_d2h"]].copy()
    t["config"] = [rotulo_cuda(c).replace("\n", " ") if m == "cuda" else (c or "-")
                   for m, c in zip(met["metodo"], met["config"])]
    t.to_csv(pasta / f"metricas_N{n}.csv", index=False)
    mostrar = t[["Método", "config", "workers", "media", "desvio", "speedup", "eficiencia"]]
    linhas = ["| Método | Config | Workers | Média (s) | Desvio (s) | Speedup | Eficiência |",
              "|---|---|---:|---:|---:|---:|---:|"]
    for _, r in mostrar.iterrows():
        efic = "—" if pd.isna(r["eficiencia"]) else f"{r['eficiencia']:.0%}"
        speed = "—" if pd.isna(r["speedup"]) else f"{r['speedup']:.2f}"
        linhas.append(f"| {r['Método']} | {r['config']} | {r['workers']} | {r['media']:.4f} | "
                      f"{r['desvio']:.4f} | {speed} | {efic} |")
    (pasta / f"metricas_N{n}.md").write_text("\n".join(linhas) + "\n", encoding="utf-8")
    print("  ", pasta / f"metricas_N{n}.md")


def main() -> int:
    entrada = Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ / "testes" / "execucoes.csv"
    saida = Path(sys.argv[2]) if len(sys.argv) > 2 else RAIZ / "relatorio"
    if not entrada.exists():
        print(f"Erro: {entrada} nao existe (rode scripts/rodar_testes.sh antes)")
        return 1
    figuras, tabelas = saida / "figuras", saida / "tabelas"
    figuras.mkdir(parents=True, exist_ok=True)
    tabelas.mkdir(parents=True, exist_ok=True)

    historico = ex.historico_de_execucoes(entrada)
    if historico.empty:
        print("Erro: nenhuma execucao valida no arquivo")
        return 1
    tamanhos = sorted(historico["n"].unique())
    melhores_todos = []
    for n in tamanhos:
        print(f"N = {n}")
        met = ex.calcular_metricas(historico, n)
        melhores = ex.melhores_por_metodo(met)
        melhores_todos.append(melhores)
        fig_tempo_por_metodo(melhores, n, figuras)
        fig_cpu(met, n, "speedup", "speedup", "speedup_cpu", figuras, ideal=True)
        fig_cpu(met, n, "eficiencia", "eficiência (S/p)", "eficiencia_cpu", figuras)
        fig_cpu(met, n, "karp_flatt", "Karp-Flatt (fração serial)", "karp_flatt", figuras,
                minimo_workers=2)
        fig_cuda(met, n, figuras)
        tabela(met, n, tabelas)
    fig_speedup_vs_n(pd.concat(melhores_todos), figuras)
    return 0


if __name__ == "__main__":
    sys.exit(main())
