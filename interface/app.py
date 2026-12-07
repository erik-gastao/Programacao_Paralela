"""Interface Streamlit do projeto Programacao Paralela (multiplicacao de matrizes).

So a tela: gera/edita as matrizes, escolhe metodos (CPU, MPI e CUDA), roda e
mostra as metricas de todos os modelos (media, speedup, eficiencia, Karp-Flatt,
copias CPU<->GPU). A logica fica em
execucao.py. Os programas C nao mudam: a interface chama os mesmos
binarios de bin/ (compilados com make) e le o tempo que eles imprimem.

Rodar DENTRO do WSL (binarios sao ELF):  bash scripts/rodar_interface.sh
"""

import os
from datetime import datetime

import altair as alt
import pandas as pd
import streamlit as st

import execucao as ex

NUCLEOS = os.cpu_count() or 4
ESCALA_COR = alt.Scale(domain=[m.nome for m in ex.METODOS], range=[m.cor for m in ex.METODOS])

st.set_page_config(page_title="Programação Paralela — Matrizes", layout="wide")
ex.preparar_pastas()

st.title("Multiplicação de matrizes em paralelo")
# Sem compilador (ex.: notebook so para mostrar resultados) a interface segue:
# as abas 3 e 4 leem as medicoes salvas; so gerar e rodar ficam indisponiveis.
try:
    saida_make = ex.compilar()
    if saida_make:
        st.toast("Binários recompilados")
except RuntimeError as erro:
    st.warning("Não foi possível compilar (make/gcc ausente?). Os resultados salvos "
               "(abas 3 e 4) aparecem normalmente; gerar matrizes e rodar fica indisponível. "
               "Para rodar: `wsl bash scripts/instalar_dependencias.sh`.")
    with st.expander("Saída do make"):
        st.code(str(erro))

# Depois do make: so aparecem os metodos cujo binario existe (MPI/CUDA sao opcionais).
DISPONIVEIS = ex.metodos_disponiveis()
CPU = [m for m in DISPONIVEIS if m.tipo == "cpu"]
CUDA = next((m for m in DISPONIVEIS if m.tipo == "gpu"), None)
st.caption(f"{' × '.join(m.nome for m in DISPONIVEIS)} · {NUCLEOS} CPUs lógicas · "
           f"dados em `{ex.TRABALHO}`")

dim_a, dim_b, matrizes_ok = ex.dimensoes_atuais()
aba_matrizes, aba_executar, aba_metricas, aba_projecoes = st.tabs(
    ["1 · Matrizes", "2 · Executar", "3 · Métricas e comparações", "4 · N grandes e projeções"])


# ================================================================ aba 1
def tela_matrizes():
    if matrizes_ok:
        st.success(f"Matrizes atuais: A {dim_a[0]}×{dim_a[1]}, B {dim_b[0]}×{dim_b[1]}")
    else:
        st.info("Nenhuma matriz válida ainda. Gere ou digite abaixo.")

    modo = st.radio("Como criar", ["Aleatória (N×N)", "Digitar manualmente (pequena)"],
                    horizontal=True)
    if modo.startswith("Aleatória"):
        c1, c2, c3 = st.columns(3)
        n = c1.number_input("N (tamanho)", min_value=2, max_value=10000, value=1000, step=500)
        minimo = c2.number_input("Valor mínimo", value=0)
        maximo = c3.number_input("Valor máximo", value=99)
        onde = "na GPU" if ex.gerador().name == "gerar_matriz_gpu" else "na CPU"
        st.caption(f"As matrizes são sorteadas {onde} e gravadas em binário (.bin), bem mais "
                   "rápido de ler que CSV.")
        if n >= 3000:
            st.caption("N grande: o sequencial leva perto de 1 min por execução com N=4000 "
                       "(e ~16 min com N=10000; para N=10000 prefira CUDA).")
        if st.button("Gerar matrizes", type="primary", disabled=maximo < minimo):
            with st.spinner(f"Gerando {n}×{n} {onde}..."):
                try:
                    st.session_state["ultima_geracao"] = ex.gerar_aleatorias(
                        int(n), int(minimo), int(maximo))
                except RuntimeError as erro:
                    st.error(str(erro))
                    st.stop()
            st.rerun()
        if "ultima_geracao" in st.session_state:
            st.caption(st.session_state["ultima_geracao"])
    else:
        n = st.number_input("N (tamanho)", min_value=2, max_value=10, value=3)
        vazia = pd.DataFrame([[0.0] * n for _ in range(n)], columns=[str(j) for j in range(n)])
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**Matriz A**")
            df_a = st.data_editor(vazia, key=f"edit_a_{n}", hide_index=True)
        with c2:
            st.markdown("**Matriz B**")
            df_b = st.data_editor(vazia, key=f"edit_b_{n}", hide_index=True)
        if st.button("Salvar matrizes", type="primary"):
            if df_a.isna().any().any() or df_b.isna().any().any():
                st.error("Preencha todas as células.")
            else:
                ex.salvar_matrizes(df_a, df_b)
                st.rerun()

    if matrizes_ok:
        st.divider()
        st.markdown("**Prévia** (canto superior esquerdo, até 8×8)")
        for col, (titulo, nome) in zip(st.columns(3), [
                ("A", "matriz_a"), ("B", "matriz_b"),
                ("C = A × B (sequencial)", "resultado_sequencial")]):
            previa = ex.previa(nome)
            col.markdown(titulo)
            if previa is None:
                col.caption("ainda não calculada")
            else:
                col.dataframe(previa, hide_index=True)


# ================================================================ aba 2
def rotulo_cuda(config: str) -> str:
    """'16-tiling' -> 'bloco 16×16 · tiling'; '16-tiling-float' -> '... · tiling · float'."""
    bloco, kernel, *precisao = config.split("-")
    return f"bloco {bloco}×{bloco} · {kernel}" + (f" · {precisao[0]}" if precisao else "")


def ordem_cuda(config: str):
    """Ordena as configuracoes CUDA por precisao, kernel e bloco."""
    bloco, kernel, *precisao = config.split("-")
    return (precisao[0] if precisao else "double", kernel, int(bloco))


def tela_executar():
    if not DISPONIVEIS:
        st.info("Nenhum programa compilado nesta máquina (bin/ vazio): só dá para ver os "
                "resultados salvos nas abas 3 e 4.")
        return
    if not matrizes_ok:
        st.warning("Crie as matrizes na aba 1 primeiro.")
        return
    n_atual = dim_a[0]
    st.markdown(f"Matrizes atuais: **{dim_a[0]}×{dim_a[1]} · {dim_b[0]}×{dim_b[1]}**")

    c1, c2 = st.columns(2)
    with c1:
        rodar_seq = st.checkbox("Sequencial (base do speedup)", value=True)
        escolhidos = st.multiselect("Métodos de CPU (threads / processos)", CPU, default=CPU,
                                    format_func=lambda m: m.nome)
    with c2:
        opcoes = sorted({1, 2, 4, 6, 8, 16, 32, NUCLEOS})
        workers = st.multiselect("Threads / processos (CPU e MPI)", opcoes,
                                 default=[t for t in (2, 4, 6, 8, 16) if t in opcoes])
        repeticoes = st.slider("Repetições por configuração (usa a média)", 1, 10, 5)

    blocos, kernels, precisoes, rodar_cuda = [], [], [], False
    if CUDA:
        st.markdown("**CUDA** — uma thread por elemento de C (N² threads no total); "
                    "o bloco só agrupa essas threads.")
        d1, d2, d3, d4 = st.columns(4)
        rodar_cuda = d1.checkbox("Rodar CUDA", value=True)
        blocos = d2.multiselect("Bloco (lado b → b×b threads por bloco)", [8, 16, 32],
                                default=[8, 16, 32])
        kernels = d3.multiselect("Kernel", ["ingenuo", "tiling"], default=["ingenuo", "tiling"])
        precisoes = d4.multiselect("Precisão", ["double", "float"], default=["double"],
                                   help="float: 32× mais conta por segundo na RTX 2060, mas só é "
                                        "exato até 2²⁴; grava resultado_cuda_float.bin, que o "
                                        "comparador não confere.")
    else:
        st.caption("CUDA indisponível: `bin/cod_cuda` não existe "
                   "(rode `scripts/instalar_dependencias.sh --cuda` e recarregue).")
    verificar = st.checkbox("Conferir corretude no fim (comparador)", value=True)

    configs = []     # (metodo, config, rotulo)
    if rodar_seq:
        configs.append((ex.POR_CHAVE["sequencial"], "", "Sequencial"))
    for m in escolhidos:
        for t in sorted(workers):
            configs.append((m, str(t), f"{m.nome} ({t})"))
    if rodar_cuda:
        for p in precisoes:
            for b in sorted(blocos):
                for k in kernels:
                    cfg = f"{b}-{k}" + ("-float" if p == "float" else "")
                    configs.append((CUDA, cfg, f"CUDA ({rotulo_cuda(cfg)})"))
    total = len(configs) * repeticoes
    st.caption(f"{total} execuções no total.")
    if not st.button("Rodar", type="primary", disabled=total == 0):
        return

    rodada = datetime.now().strftime("%Y%m%d-%H%M%S")
    barra = st.progress(0.0, text="Iniciando...")
    ultima = st.empty()
    linhas, falhas = [], []
    for metodo, config, rotulo in configs:
        for rep in range(1, repeticoes + 1):
            barra.progress(len(linhas) / total, text=f"{rotulo} — execução {rep}/{repeticoes}")
            res = ex.executar(metodo, config)
            if res["codigo_saida"] != 0 or res["tempo_s"] is None:
                falhas.append((rotulo, res["saida"]))
            linhas.append({
                "data": datetime.now().isoformat(timespec="seconds"),
                "rodada": rodada, "n": n_atual, "metodo": metodo.chave,
                "config": config, "workers": res["workers"], "repeticao": rep,
                "tempo_s": res["tempo_s"], "tempo_total_s": round(res["tempo_total_s"], 6),
                **{e: res.get(e) for e in ex.EXTRAS},
                "codigo_saida": res["codigo_saida"],
            })
            ultima.caption(f"Última: {rotulo} → {res['tempo_s']} s")
    ex.gravar_historico(linhas)
    barra.progress(1.0, text="Concluído")
    for rotulo, saida in falhas:
        st.error(f"{rotulo} falhou:\n\n```\n{saida}\n```")

    if verificar:
        res = ex.verificar_corretude()
        if res is None:
            st.info("Sem resultado sequencial: corretude não verificada.")
        else:
            if res["codigo_saida"] == 0:
                st.success("Corretude: os resultados são consistentes com o sequencial.")
            else:
                st.warning("Corretude: algum resultado não confere "
                           "(métodos não rodados aparecem como NAO EXECUTADO e não contam como erro).")
            st.code("\n".join(res["relatorio"]))
    st.session_state["n_metricas"] = n_atual
    st.info("Veja os gráficos na aba **3 · Métricas e comparações**.")


# ================================================================ aba 3
def com_barras(dados, y, titulo_y, x="workers", titulo_x="Threads / processos"):
    """Linha com pontos (+ barra de erro = desvio padrão) por método."""
    base = alt.Chart(dados)
    cor = alt.Color("Método:N", scale=ESCALA_COR)
    tip = ["Método", "config", alt.Tooltip("media:Q", format=".4f"),
           alt.Tooltip("desvio:Q", format=".4f"), alt.Tooltip("speedup:Q", format=".2f")]
    linha = base.mark_line(point=True).encode(
        x=alt.X(f"{x}:O", title=titulo_x), y=alt.Y(f"{y}:Q", title=titulo_y), color=cor, tooltip=tip)
    if y != "media":
        return linha
    barras = base.mark_errorbar().encode(
        x=alt.X(f"{x}:O"), y=alt.Y("y_min:Q", title=titulo_y), y2="y_max:Q", color=cor)
    return linha + barras


def secao_visao_geral(met, melhores, t_seq):
    st.subheader("Visão geral — todos os modelos")
    ordem = [m.nome for m in ex.METODOS if m.nome in set(melhores["Método"])]
    g1, g2 = st.columns(2)
    with g1:
        st.markdown("**Melhor tempo médio de cada método** (escala log)")
        st.altair_chart(alt.Chart(melhores).mark_bar().encode(
            x=alt.X("Método:N", sort=ordem, title=None),
            y=alt.Y("media:Q", scale=alt.Scale(type="log"), title="segundos"),
            color=alt.Color("Método:N", scale=ESCALA_COR, legend=None),
            tooltip=["Método", "config", alt.Tooltip("media:Q", format=".4f")]),
            width="stretch")
    with g2:
        st.markdown("**Speedup do melhor de cada método** (Ts ÷ Tp)")
        if pd.isna(t_seq):
            st.caption("Precisa do sequencial.")
        else:
            st.altair_chart(alt.Chart(melhores).mark_bar().encode(
                x=alt.X("Método:N", sort=ordem, title=None),
                y=alt.Y("speedup:Q", title="speedup (×)"),
                color=alt.Color("Método:N", scale=ESCALA_COR, legend=None),
                tooltip=["Método", "config", alt.Tooltip("speedup:Q", format=".2f")]),
                width="stretch")
    mostrar = melhores[["Método", "config", "workers", "media", "desvio", "speedup"]].copy()
    mostrar["config"] = [rotulo_cuda(c) if m == "cuda" else (c or "—")
                         for m, c in zip(melhores["metodo"], melhores["config"])]
    st.dataframe(mostrar, hide_index=True, width="stretch", column_config={
        "config": "Configuração", "workers": "Workers",
        "media": st.column_config.NumberColumn("Média (s)", format="%.4f"),
        "desvio": st.column_config.NumberColumn("Desvio (s)", format="%.4f"),
        "speedup": st.column_config.NumberColumn("Speedup", format="%.2f×"),
    })


def secao_cpu(met, t_seq):
    cpu = met[met["tipo"] == "cpu"].copy()
    if cpu.empty:
        return
    st.subheader("CPU — Fork, Pthreads, OpenMP e MPI")
    cpu["workers"] = cpu["workers"].astype(int)
    cpu["y_min"] = (cpu["media"] - cpu["desvio"]).clip(lower=0)
    cpu["y_max"] = cpu["media"] + cpu["desvio"]
    g1, g2 = st.columns(2)
    with g1:
        st.markdown("**Tempo médio** (barras = desvio padrão)")
        graf = com_barras(cpu, "media", "segundos")
        if not pd.isna(t_seq):
            graf += alt.Chart(pd.DataFrame({"y": [t_seq]})).mark_rule(
                strokeDash=[4, 4], color=ex.POR_CHAVE["sequencial"].cor).encode(y="y:Q")
            st.caption("Linha tracejada = sequencial.")
        st.altair_chart(graf, width="stretch")
    with g2:
        st.markdown("**Speedup** (Ts ÷ Tp)")
        if pd.isna(t_seq):
            st.caption("Precisa do sequencial.")
        else:
            ideal = pd.DataFrame({"workers": sorted(cpu["workers"].unique())})
            ideal["ideal"] = ideal["workers"]
            linha_ideal = alt.Chart(ideal).mark_line(strokeDash=[4, 4], color="#999").encode(
                x="workers:O", y="ideal:Q")
            st.altair_chart(linha_ideal + com_barras(cpu, "speedup", "speedup"), width="stretch")
            st.caption("Tracejado = speedup ideal (igual ao nº de workers).")
    if pd.isna(t_seq):
        return
    g3, g4 = st.columns(2)
    with g3:
        st.markdown("**Eficiência** (S ÷ p)")
        st.altair_chart(com_barras(cpu, "eficiencia", "eficiência"), width="stretch")
    with g4:
        st.markdown("**Karp-Flatt** (fração serial estimada; menor = melhor)")
        st.altair_chart(com_barras(cpu[cpu["workers"] > 1], "karp_flatt", "fração serial"),
                        width="stretch")
        st.caption("Se cresce com p, o gargalo é overhead (comunicação, sincronização); "
                   "se é constante, é a parte serial (Lei de Amdahl).")
    mpi = cpu[(cpu["metodo"] == "mpi") & cpu["comunicacao"].notna()]
    if not mpi.empty:
        st.markdown("**MPI: cálculo × comunicação × espera** (por nº de processos)")
        etapas = [e for e in ("calculo", "comunicacao", "espera") if mpi[e].notna().any()]
        longo = mpi.melt(id_vars=["workers"], value_vars=etapas,
                         var_name="Etapa", value_name="segundos")
        st.altair_chart(alt.Chart(longo).mark_bar().encode(
            x=alt.X("workers:O", title="Processos"), y=alt.Y("segundos:Q", title="segundos"),
            color=alt.Color("Etapa:N"), tooltip=["workers", "Etapa",
                                                 alt.Tooltip("segundos:Q", format=".4f")]),
            width="stretch")
        st.caption("Espera = tempo parado aguardando o processo mais lento "
                   "(desbalanceamento e escalonamento); não é comunicação.")
        with st.expander("Por que o MPI fica atrás neste PC, e para que ele serve"):
            st.markdown(
                "- O MPI roda **na CPU** e foi feito para **memória distribuída** (vários "
                "computadores). Aqui todos os processos estão no mesmo PC, com os mesmos 6 "
                "núcleos e a mesma RAM que o OpenMP usa.\n"
                "- A **comunicação** é pequena (barra acima); o que não escala é o **cálculo**: "
                "cada processo tem a sua própria cópia de B, muito maior que o cache L3, e "
                "puxa essa cópia da RAM sozinho. No OpenMP as threads dividem uma B só e "
                "aproveitam o cache umas das outras. O barramento de memória satura por volta "
                "de 4 processos (explicação provável; o tráfego de memória não foi medido).\n"
                "- O MPI é a escolha certa em **clusters**, em problemas que **não cabem na "
                "memória de uma máquina** e em uso **híbrido** (MPI entre máquinas, OpenMP ou "
                "CUDA dentro de cada uma). Detalhes no README.")


def secao_cuda(met, t_seq):
    gpu = met[met["tipo"] == "gpu"].copy()
    if gpu.empty:
        return
    st.subheader("CUDA — blocos, kernels e cópias CPU↔GPU")
    st.caption("Cada configuração usa N² threads (uma por elemento de C), executadas pelos "
               "cores da GPU. O bloco b×b só define como as threads são agrupadas.")
    gpu["Configuração"] = gpu["config"].map(rotulo_cuda)
    ordem = list(gpu.sort_values("config", key=lambda c: c.map(ordem_cuda))["Configuração"])
    g1, g2 = st.columns(2)
    with g1:
        st.markdown("**Onde o tempo vai** (cópia CPU→GPU, kernel, cópia GPU→CPU)")
        longo = gpu.melt(id_vars=["Configuração"], value_vars=["copia_h2d", "kernel", "copia_d2h"],
                         var_name="Etapa", value_name="segundos")
        st.altair_chart(alt.Chart(longo).mark_bar().encode(
            y=alt.Y("Configuração:N", sort=ordem, title=None),
            x=alt.X("segundos:Q", title="segundos"), color=alt.Color("Etapa:N"),
            tooltip=["Configuração", "Etapa", alt.Tooltip("segundos:Q", format=".4f")]),
            width="stretch")
    with g2:
        st.markdown("**Speedup: total (com cópias) × só o kernel**")
        if pd.isna(t_seq):
            st.caption("Precisa do sequencial.")
        else:
            longo = gpu.melt(id_vars=["Configuração"], value_vars=["speedup", "speedup_kernel"],
                             var_name="Medida", value_name="speedup (×)")
            longo["Medida"] = longo["Medida"].map({"speedup": "Total (com cópias)",
                                                   "speedup_kernel": "Só o kernel"})
            st.altair_chart(alt.Chart(longo).mark_bar().encode(
                y=alt.Y("Configuração:N", sort=ordem, title=None),
                x=alt.X("speedup (×):Q"), yOffset="Medida:N", color=alt.Color("Medida:N"),
                tooltip=["Configuração", "Medida", alt.Tooltip("speedup (×):Q", format=".1f")]),
                width="stretch")
    gpu["Cópias (%)"] = (gpu["copia_h2d"] + gpu["copia_d2h"]) / gpu["media"]
    tabela = gpu[["Configuração", "media", "desvio", "copia_h2d", "kernel", "copia_d2h",
                  "Cópias (%)", "speedup", "speedup_kernel"]]
    st.dataframe(tabela, hide_index=True, width="stretch", column_config={
        "media": st.column_config.NumberColumn("Total (s)", format="%.4f"),
        "desvio": st.column_config.NumberColumn("Desvio (s)", format="%.4f"),
        "copia_h2d": st.column_config.NumberColumn("CPU→GPU (s)", format="%.4f"),
        "kernel": st.column_config.NumberColumn("Kernel (s)", format="%.4f"),
        "copia_d2h": st.column_config.NumberColumn("GPU→CPU (s)", format="%.4f"),
        "Cópias (%)": st.column_config.NumberColumn(format="percent"),
        "speedup": st.column_config.NumberColumn("Speedup total", format="%.1f×"),
        "speedup_kernel": st.column_config.NumberColumn("Speedup kernel", format="%.1f×"),
    })


def secao_entre_tamanhos(historico, tamanhos):
    if len(tamanhos) < 2:
        return
    st.subheader("Entre tamanhos de matriz — melhor configuração de cada método")
    todas = pd.concat([ex.melhores_por_metodo(ex.calcular_metricas(historico, t)) for t in tamanhos])
    h1, h2 = st.columns(2)
    for col, dados, y, titulo, log in (
            (h1, todas, "media", "Tempo × N (escala log)", True),
            (h2, todas[todas["metodo"] != "sequencial"], "speedup", "Speedup × N", False)):
        col.markdown(f"**{titulo}**")
        escala = alt.Scale(type="log") if log else alt.Scale()
        col.altair_chart(alt.Chart(dados).mark_line(point=True).encode(
            x=alt.X("n:O", title="N"), y=alt.Y(f"{y}:Q", title=y, scale=escala),
            color=alt.Color("Método:N", scale=ESCALA_COR),
            tooltip=["Método", "config", "n", alt.Tooltip(f"{y}:Q", format=".4f")]),
            width="stretch")


def tela_metricas():
    fontes = ex.fontes_de_dados()
    nome_fonte = st.radio("Dados", list(fontes), horizontal=True,
                          help="As baterias salvas em relatorio/dados/ são as medições do "
                               "relatório; a última opção mostra o que foi rodado na aba 2.")
    fonte = fontes[nome_fonte]
    historico = ex.carregar_fonte(fonte)
    if historico.empty:
        st.info("Ainda não há execuções. Rode algo na aba 2.")
        return

    if fonte is None:
        hw = ex.info_hardware()
        st.caption(f"Hardware desta máquina: {hw['cpu']} ({hw['nucleos']} núcleos físicos, "
                   f"{hw['ram_gb']} GB RAM) · GPU {hw['gpu']}"
                   + (f" ({hw['gpu_mem_gb']} GB)" if hw["gpu_mem_gb"] else ""))
    else:
        hw = ex.hardware_da_fonte(fonte)
        st.caption("Medido em: " + " · ".join(f"{k} {v}" for k, v in hw.items())
                   if hw else "Hardware da medição não registrado.")

    tamanhos = sorted(historico["n"].unique())
    padrao = st.session_state.get("n_metricas", tamanhos[-1])
    n_sel = st.selectbox("Tamanho N", tamanhos,
                         index=tamanhos.index(padrao) if padrao in tamanhos else len(tamanhos) - 1)
    met = ex.calcular_metricas(historico, n_sel)
    seq = met[met["metodo"] == "sequencial"]
    t_seq = seq["media"].iloc[0] if not seq.empty else float("nan")
    melhores = ex.melhores_por_metodo(met)
    paralelos = melhores[melhores["metodo"] != "sequencial"]

    if pd.isna(t_seq):
        st.warning("Sem execução sequencial para este N: speedup e eficiência indisponíveis.")
    else:
        c1, c2, c3 = st.columns(3)
        c1.metric("Tempo sequencial (média)", f"{t_seq:.4f} s")
        if not paralelos.empty:
            melhor = paralelos.loc[paralelos["media"].idxmin()]
            c2.metric("Melhor método", melhor["Método"], f"{melhor['media']:.4f} s")
            c3.metric("Maior speedup", f"{melhor['speedup']:.1f}×")

    if not paralelos.empty:
        secao_visao_geral(met, melhores, t_seq)
        secao_cpu(met, t_seq)
        secao_cuda(met, t_seq)
    secao_entre_tamanhos(historico, tamanhos)

    st.subheader("Tabela completa")
    tabela = met[["Método", "config", "workers", "media", "desvio", "mediana", "minimo",
                  "maximo", "execucoes", "speedup", "eficiencia", "karp_flatt",
                  "speedup_kernel"]].copy()
    tabela["config"] = [rotulo_cuda(c) if m == "cuda" else (c or "—")
                        for m, c in zip(met["metodo"], met["config"])]
    st.dataframe(tabela, hide_index=True, width="stretch", column_config={
        "config": "Configuração", "workers": "Workers",
        "media": st.column_config.NumberColumn("Média (s)", format="%.4f"),
        "desvio": st.column_config.NumberColumn("Desvio (s)", format="%.4f"),
        "mediana": st.column_config.NumberColumn("Mediana (s)", format="%.4f"),
        "minimo": st.column_config.NumberColumn("Mín (s)", format="%.4f"),
        "maximo": st.column_config.NumberColumn("Máx (s)", format="%.4f"),
        "execucoes": "Execuções",
        "speedup": st.column_config.NumberColumn("Speedup", format="%.2f×"),
        "eficiencia": st.column_config.NumberColumn("Eficiência", format="percent"),
        "karp_flatt": st.column_config.NumberColumn("Karp-Flatt", format="%.3f"),
        "speedup_kernel": st.column_config.NumberColumn("Speedup kernel", format="%.1f×"),
    })

    st.divider()
    c1, c2, c3 = st.columns(3)
    c2.download_button(f"Baixar métricas N={n_sel} (CSV)", met.to_csv(index=False).encode(),
                       file_name=f"metricas_N{n_sel}.csv", mime="text/csv")
    if fonte is not None:
        c1.download_button("Baixar execuções (CSV)", fonte.read_bytes(),
                           file_name=fonte.name, mime="text/csv")
        return
    c1.download_button("Baixar histórico (CSV)", ex.HISTORICO.read_bytes(),
                       file_name="historico_execucoes.csv", mime="text/csv")
    if c3.button("Apagar histórico"):
        st.session_state["confirmar_apagar"] = True
    if st.session_state.get("confirmar_apagar"):
        st.warning("Apagar todas as execuções registradas?")
        s1, s2 = st.columns(2)
        if s1.button("Sim, apagar"):
            ex.apagar_historico()
            st.session_state["confirmar_apagar"] = False
            st.rerun()
        if s2.button("Cancelar"):
            st.session_state["confirmar_apagar"] = False
            st.rerun()


# ================================================================ aba 4
def rotulo_config(metodo: str, nome: str, config: str) -> str:
    if metodo == "sequencial":
        return "Sequencial"
    if metodo == "cuda":
        return f"CUDA ({rotulo_cuda(config)})"
    return f"{nome} ({config})"


def secao_cuda_grande(grande):
    st.subheader("CUDA com matrizes grandes — double × float")
    if grande is None or grande.empty:
        st.info("Ainda não há medição. Rode `wsl bash scripts/cuda_grande.sh` "
                "(N = 5000 a 20000; as matrizes são geradas na GPU).")
        return
    g = (grande.groupby(["n", "config"])
         .agg(media=("tempo_s", "mean"), desvio=("tempo_s", "std"), execucoes=("tempo_s", "count"),
              kernel=("kernel", "mean"), copia_h2d=("copia_h2d", "mean"),
              copia_d2h=("copia_d2h", "mean"))
         .reset_index())
    g["Precisão"] = g["config"].map(lambda c: "float" if c.endswith("-float") else "double")
    g["copias"] = g["copia_h2d"] + g["copia_d2h"]
    g["GFLOPS"] = 2 * g["n"].astype(float) ** 3 / g["kernel"] / 1e9
    st.caption("Uma thread por elemento de C (N² threads: 400 milhões com N = 20000), bloco 16×16, "
               "kernel tiling. Tempo = cópia CPU→GPU + kernel + cópia GPU→CPU, média de "
               f"{int(g['execucoes'].min())} execuções. A leitura dos arquivos fica fora do tempo.")

    maior = g["n"].max()
    linha_d = g[(g["n"] == maior) & (g["Precisão"] == "double")]
    linha_f = g[(g["n"] == maior) & (g["Precisão"] == "float")]
    c1, c2, c3 = st.columns(3)
    if not linha_d.empty:
        c1.metric(f"N = {maior} em double", ex.tempo_legivel(linha_d["media"].iloc[0]))
    if not linha_f.empty:
        c2.metric(f"N = {maior} em float", ex.tempo_legivel(linha_f["media"].iloc[0]))
    if not linha_d.empty and not linha_f.empty:
        c3.metric("float × double (kernel)",
                  f"{linha_d['kernel'].iloc[0] / linha_f['kernel'].iloc[0]:.1f}× mais rápido".replace(".", ","))

    g1, g2 = st.columns(2)
    with g1:
        st.markdown("**Tempo total por N**")
        st.altair_chart(alt.Chart(g).mark_bar().encode(
            x=alt.X("n:O", title="N"), xOffset="Precisão:N",
            y=alt.Y("media:Q", title="segundos"), color=alt.Color("Precisão:N"),
            tooltip=["n", "Precisão", alt.Tooltip("media:Q", format=".3f"),
                     alt.Tooltip("kernel:Q", format=".3f"), alt.Tooltip("copias:Q", format=".3f")]),
            width="stretch")
    with g2:
        st.markdown("**Desempenho do kernel** (2·N³ operações ÷ tempo do kernel)")
        st.altair_chart(alt.Chart(g).mark_line(point=True).encode(
            x=alt.X("n:O", title="N"), y=alt.Y("GFLOPS:Q", title="GFLOPS"),
            color=alt.Color("Precisão:N"),
            tooltip=["n", "Precisão", alt.Tooltip("GFLOPS:Q", format=".0f")]),
            width="stretch")
        st.caption("Em double a placa fica perto do limite das unidades FP64 (~260 GFLOPS). "
                   "Em float sobra conta, e o gargalo passa para a memória.")
    tabela = g[["n", "Precisão", "media", "desvio", "kernel", "copias", "GFLOPS"]]
    st.dataframe(tabela, hide_index=True, width="stretch", column_config={
        "n": "N",
        "media": st.column_config.NumberColumn("Total (s)", format="%.3f"),
        "desvio": st.column_config.NumberColumn("Desvio (s)", format="%.3f"),
        "kernel": st.column_config.NumberColumn("Kernel (s)", format="%.3f"),
        "copias": st.column_config.NumberColumn("Cópias (s)", format="%.3f"),
        "GFLOPS": st.column_config.NumberColumn(format="%.0f"),
    })


def secao_projecao(bateria, grande):
    st.subheader("Projeção: quanto cada método levaria com N maior")
    t = ex.tabela_projecao(bateria, grande)
    n0, n_ant = int(t["n0"].iloc[0]), t["n_anterior"].iloc[0]
    st.markdown(
        f"A multiplicação faz **N³** multiplicações: dobrando N, o trabalho fica 2³ = **8 vezes** "
        f"maior. Então a regra de 3 é sobre N³, não sobre N:\n\n"
        f"**T(N) = T({n0}) × (N ÷ {n0})³**, usando a melhor configuração de cada método medida "
        f"com N = {n0}. No CUDA só o kernel cresce com N³; as cópias CPU↔GPU movem N² números "
        f"e crescem com N².")
    t["Configuração"] = [rotulo_config(m, nome, c)
                         for m, nome, c in zip(t["metodo"], t["Método"], t["config"])]

    mostrar = pd.DataFrame({"Configuração": t["Configuração"],
                            f"Medido N={n0}": t["medido_n0"].map(ex.tempo_legivel)})
    if pd.notna(n_ant):
        mostrar[f"Erro ao prever N={n0} a partir de N={int(n_ant)}"] = t["erro_pct"].map(
            lambda e: "—" if pd.isna(e) else f"{e:+.0f}%")
    for n in ex.ALVOS_PROJECAO:
        mostrar[f"N={n}"] = [ex.tempo_legivel(p) + (f" (medido {ex.tempo_legivel(m)})"
                                                     if pd.notna(m) else "")
                             for p, m in zip(t[f"proj_{n}"], t[f"medido_{n}"])]
    st.dataframe(mostrar, hide_index=True, width="stretch")
    st.caption("A coluna de erro testa a própria regra: prevê o N medido a partir do anterior. "
               "Erro pequeno = dá para confiar na projeção. Nos N grandes do CUDA, o valor "
               "medido aparece ao lado do projetado.")

    # Grafico: medido (linha cheia) e projetado (tracejado), escala log.
    pontos = []
    for _, r in t.iterrows():
        for n in sorted(bateria["n"].unique()):
            met = ex.calcular_metricas(bateria, n)
            linha = met[(met["metodo"] == r["metodo"]) & (met["config"] == r["config"])]
            if not linha.empty:
                pontos.append((r["Configuração"], int(n), linha["media"].iloc[0], "medido"))
        pontos.append((r["Configuração"], n0, r["medido_n0"], "projetado"))
        for n in ex.ALVOS_PROJECAO:
            pontos.append((r["Configuração"], n, r[f"proj_{n}"], "projetado"))
            if pd.notna(r[f"medido_{n}"]):
                pontos.append((r["Configuração"], n, r[f"medido_{n}"], "medido"))
    dados = pd.DataFrame(pontos, columns=["Configuração", "N", "segundos", "Origem"])
    dados["tempo"] = dados["segundos"].map(ex.tempo_legivel)
    st.markdown("**Tempo × N** (escala log; linha cheia = medido, tracejada = projetado)")
    st.altair_chart(alt.Chart(dados).mark_line(point=True).encode(
        x=alt.X("N:Q", title="N (matriz N×N)"),
        y=alt.Y("segundos:Q", scale=alt.Scale(type="log"), title="segundos (log)"),
        color=alt.Color("Configuração:N"),
        strokeDash=alt.StrokeDash("Origem:N", sort=["medido", "projetado"]),
        detail="Origem:N",
        tooltip=["Configuração", "N", "Origem", "tempo"]), width="stretch")
    st.caption("Limites deste PC: os métodos de CPU precisam de ~5 cópias de matriz na RAM; "
               "o CUDA cabe na GPU (12 GB) até N ≈ 21600 em double. A projeção supõe que o "
               "gargalo não muda com N.")


def tela_projecoes():
    fontes = ex.fontes_de_dados()
    caminho_bateria = next((c for nome, c in fontes.items() if nome.startswith("Bateria")), None)
    caminho_grande = next((c for nome, c in fontes.items() if nome.startswith("CUDA com N")), None)
    grande = ex.historico_de_execucoes(caminho_grande) if caminho_grande else None
    hw = ex.hardware_da_fonte(caminho_bateria or caminho_grande)
    if hw:
        st.caption("Medido em: " + " · ".join(f"{k} {v}" for k, v in hw.items()))
    secao_cuda_grande(grande)
    if caminho_bateria is None:
        st.info("Projeção indisponível: nenhuma bateria salva em relatorio/dados/bateria-*/.")
        return
    secao_projecao(ex.historico_de_execucoes(caminho_bateria), grande)


with aba_matrizes:
    tela_matrizes()
with aba_executar:
    tela_executar()
with aba_metricas:
    tela_metricas()
with aba_projecoes:
    tela_projecoes()
