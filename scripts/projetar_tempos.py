"""Projecao ("regra de 3") de quanto cada metodo levaria com matrizes maiores.

A multiplicacao faz N^3 multiplicacoes. Entao, dobrando N, o trabalho fica
2^3 = 8 vezes maior, e o tempo tambem (enquanto o gargalo nao mudar):

    T(N) = T(N0) * (N / N0)^3          (regra de 3 sobre N^3, nao sobre N)

N0 e o maior N medido na bateria (4000). No CUDA so o kernel cresce com N^3;
as copias CPU<->GPU movem 3 matrizes de N^2 numeros e crescem com N^2:

    T_cuda(N) = kernel(N0) * (N/N0)^3 + copias(N0) * (N/N0)^2

Validacao: a mesma conta, partindo do N anterior (3000), preve N0; o erro
contra o medido mostra quanto confiar na projecao. Se existir a medicao do
CUDA com N grandes (scripts/cuda_grande.sh), ela entra ao lado da projecao.
A conta fica em interface/execucao.py (tabela_projecao), a mesma da interface.

Uso (dentro do WSL, com o venv da interface):
    ~/programacao_paralela/venv/bin/python scripts/projetar_tempos.py \\
        [execucoes_bateria.csv] [execucoes_cuda_grande.csv] [pasta_saida]
Saida: <pasta>/projecao_tempos.md e .csv (padrao relatorio/tabelas/).
"""

import sys
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "interface"))
import execucao as ex  # noqa: E402


def rotulo(r: pd.Series) -> str:
    if r["metodo"] == "sequencial":
        return "Sequencial"
    if r["tipo"] == "gpu":
        bloco, kernel, *prec = r["config"].split("-")
        return f"CUDA (bloco {bloco}×{bloco} {kernel}" + (f", {prec[0]}" if prec else "") + ")"
    return f"{r['Método']} ({r['config']})"


def main() -> int:
    baterias = sorted((ex.DADOS).glob("bateria-*/execucoes.csv"))
    bateria = Path(sys.argv[1]) if len(sys.argv) > 1 else (baterias[-1] if baterias else None)
    grande = Path(sys.argv[2]) if len(sys.argv) > 2 else ex.DADOS / "cuda-grande" / "execucoes.csv"
    pasta = Path(sys.argv[3]) if len(sys.argv) > 3 else RAIZ / "relatorio" / "tabelas"
    if bateria is None or not bateria.exists():
        print("Erro: nenhuma bateria salva em relatorio/dados/bateria-*/execucoes.csv")
        return 1
    pasta.mkdir(parents=True, exist_ok=True)

    hist_grande = ex.historico_de_execucoes(grande) if grande.exists() else None
    t = ex.tabela_projecao(ex.historico_de_execucoes(bateria), hist_grande)
    t.insert(0, "Configuração", t.apply(rotulo, axis=1))
    t.to_csv(pasta / "projecao_tempos.csv", index=False)

    n0, n_ant = int(t["n0"].iloc[0]), t["n_anterior"].iloc[0]
    alvos = ex.ALVOS_PROJECAO
    md = [f"Projeção T(N) = T({n0}) × (N/{n0})³ (CUDA: kernel × fator³ + cópias × fator²). "
          f"Validação: prever N={n0} a partir de N={int(n_ant)}.", "",
          f"| Configuração | Medido N={n0} | Erro ao prever N={n0} | "
          + " | ".join(f"N={n}" for n in alvos) + " |",
          "|---|---:|---:|" + "---:|" * len(alvos)]
    for _, r in t.iterrows():
        celulas = []
        for n in alvos:
            texto = ex.tempo_legivel(r[f"proj_{n}"])
            if pd.notna(r[f"medido_{n}"]):
                texto += f" (medido {ex.tempo_legivel(r[f'medido_{n}'])})"
            celulas.append(texto)
        erro = "—" if pd.isna(r["erro_pct"]) else f"{r['erro_pct']:+.0f}%"
        md.append(f"| {r['Configuração']} | {ex.tempo_legivel(r['medido_n0'])} | {erro} | "
                  + " | ".join(celulas) + " |")
    (pasta / "projecao_tempos.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    print(f"\n  {pasta / 'projecao_tempos.md'}\n  {pasta / 'projecao_tempos.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
