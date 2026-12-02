"""Interface Streamlit do Trabalho 1 (multiplicacao de matrizes paralela).

So a tela: gera/edita as matrizes, escolhe metodos e threads, roda e
mostra as metricas (tempo, speedup, eficiencia). A logica fica em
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
PARALELOS = [m for m in ex.METODOS if m.paralelo]
ESCALA_COR = alt.Scale(domain=[m.nome for m in ex.METODOS], range=[m.cor for m in ex.METODOS])

st.set_page_config(page_title="Trabalho 1 — Matrizes em paralelo", layout="wide")
ex.preparar_pastas()

st.title("Multiplicação de matrizes em paralelo")
st.caption(f"{' × '.join(m.nome for m in ex.METODOS)} · {NUCLEOS} CPUs lógicas · "
           f"dados em `{ex.TRABALHO}`")

try:
    saida_make = ex.compilar()
    if saida_make:
        st.toast("Binários recompilados")
except RuntimeError as erro:
    st.error(str(erro))
    st.stop()

dim_a, dim_b, matrizes_ok = ex.dimensoes_atuais()
aba_matrizes, aba_executar, aba_metricas = st.tabs(
    ["1 · Matrizes", "2 · Executar", "3 · Métricas e comparações"])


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
        n = c1.number_input("N (tamanho)", min_value=2, max_value=6000, value=1000, step=500)
        minimo = c2.number_input("Valor mínimo", value=0)
        maximo = c3.number_input("Valor máximo", value=99)
        if n >= 3000:
            st.caption("N grande: o sequencial leva perto de 1 min por execução com N=4000.")
        if st.button("Gerar matrizes", type="primary", disabled=maximo < minimo):
            with st.spinner(f"Gerando {n}×{n}..."):
                ex.gerar_aleatorias(int(n), int(minimo), int(maximo))
            st.rerun()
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
        for col, (titulo, arquivo) in zip(st.columns(3), [
                ("A", "matriz_a.csv"), ("B", "matriz_b.csv"),
                ("C = A × B (sequencial)", "resultado_sequencial.csv")]):
            previa = ex.previa_csv(arquivo)
            col.markdown(titulo)
            if previa is None:
                col.caption("ainda não calculada")
            else:
                col.dataframe(previa, hide_index=True)


# ================================================================ aba 2
def tela_executar():
    if not matrizes_ok:
        st.warning("Crie as matrizes na aba 1 primeiro.")
        return
    n_atual = dim_a[0]
    st.markdown(f"Matrizes atuais: **{dim_a[0]}×{dim_a[1]} · {dim_b[0]}×{dim_b[1]}**")
    c1, c2 = st.columns(2)
    with c1:
        rodar_seq = st.checkbox("Sequencial (base do speedup)", value=True)
        escolhidos = st.multiselect("Métodos paralelos", PARALELOS, default=PARALELOS,
                                    format_func=lambda m: m.nome)
    with c2:
        opcoes = sorted({1, 2, 4, 8, 16, 32, NUCLEOS})
        threads = st.multiselect("Threads / processos", opcoes,
                                 default=[t for t in (2, 4, 8, 16) if t in opcoes])
        repeticoes = st.slider("Repetições por configuração (usa a mediana)", 1, 10, 3)
    verificar = st.checkbox("Conferir corretude no fim (comparador)", value=True)

    configs = ([(ex.POR_CHAVE["sequencial"], None)] if rodar_seq else []) + \
              [(m, t) for m in escolhidos for t in sorted(threads)]
    total = len(configs) * repeticoes
    st.caption(f"{total} execuções no total.")
    if not st.button("Rodar", type="primary", disabled=total == 0):
        return

    rodada = datetime.now().strftime("%Y%m%d-%H%M%S")
    barra = st.progress(0.0, text="Iniciando...")
    ultima = st.empty()
    linhas, falhas = [], []
    for metodo, t in configs:
        rotulo = metodo.nome + (f" ({t})" if t else "")
        for rep in range(1, repeticoes + 1):
            barra.progress(len(linhas) / total, text=f"{rotulo} — execução {rep}/{repeticoes}")
            res = ex.executar(f"cod_{metodo.chave}", t)
            if res["codigo_saida"] != 0 or res["tempo_s"] is None:
                falhas.append((rotulo, res["saida"]))
            linhas.append({
                "data": datetime.now().isoformat(timespec="seconds"),
                "rodada": rodada, "n": n_atual, "metodo": metodo.chave,
                "threads": res["workers"] if t else 1, "repeticao": rep,
                "tempo_s": res["tempo_s"], "tempo_total_s": round(res["tempo_total_s"], 6),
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
                           "(métodos não rodados aparecem como NAO VERIFICADO).")
            st.code("\n".join(res["relatorio"]))
    st.session_state["n_metricas"] = n_atual
    st.info("Veja os gráficos na aba **3 · Métricas e comparações**.")


# ================================================================ aba 3
def grafico_linha(dados, y, titulo_y, formato=None):
    eixo = alt.Axis(format=formato) if formato else alt.Axis()
    return alt.Chart(dados).mark_line(point=True).encode(
        x=alt.X("threads:O", title="Threads / processos"),
        y=alt.Y(f"{y}:Q", title=titulo_y, axis=eixo),
        color=alt.Color("Método:N", scale=ESCALA_COR),
        tooltip=["Método", "threads", alt.Tooltip("mediana:Q", format=".4f"),
                 alt.Tooltip("speedup:Q", format=".2f"),
                 alt.Tooltip("eficiencia:Q", format=".0%")])


def tela_metricas():
    historico = ex.ler_historico()
    if historico.empty:
        st.info("Ainda não há execuções. Rode algo na aba 2.")
        return

    tamanhos = sorted(historico["n"].unique())
    padrao = st.session_state.get("n_metricas", tamanhos[-1])
    n_sel = st.selectbox("Tamanho N", tamanhos,
                         index=tamanhos.index(padrao) if padrao in tamanhos else len(tamanhos) - 1)
    met = ex.calcular_metricas(historico, n_sel)
    seq = met[met["metodo"] == "sequencial"]
    par = met[met["metodo"] != "sequencial"]
    tem_seq = not seq.empty

    if not tem_seq:
        st.warning("Sem execução sequencial para este N: speedup e eficiência indisponíveis.")
    else:
        t_seq = seq["mediana"].iloc[0]
        c1, c2, c3 = st.columns(3)
        c1.metric("Tempo sequencial (mediana)", f"{t_seq:.4f} s")
        if not par.empty:
            melhor = par.loc[par["mediana"].idxmin()]
            c2.metric("Melhor configuração", f"{melhor['Método']} · {int(melhor['threads'])}",
                      f"{melhor['mediana']:.4f} s")
            c3.metric("Maior speedup", f"{melhor['speedup']:.2f}×",
                      f"eficiência {melhor['eficiencia']:.0%}")

    if not par.empty:
        g1, g2 = st.columns(2)
        with g1:
            st.markdown("**Tempo de multiplicação (mediana)**")
            graf = grafico_linha(par, "mediana", "segundos")
            if tem_seq:
                graf += alt.Chart(pd.DataFrame({"y": [t_seq]})).mark_rule(
                    strokeDash=[4, 4], color=ex.POR_CHAVE["sequencial"].cor).encode(y="y:Q")
                st.caption("Linha tracejada = sequencial.")
            st.altair_chart(graf, width="stretch")
        with g2:
            st.markdown("**Speedup** (tempo sequencial ÷ tempo paralelo)")
            if tem_seq:
                ideal = pd.DataFrame({"threads": sorted(par["threads"].unique())})
                ideal["ideal"] = ideal["threads"]
                linha_ideal = alt.Chart(ideal).mark_line(strokeDash=[4, 4], color="#999").encode(
                    x="threads:O", y="ideal:Q")
                st.altair_chart(linha_ideal + grafico_linha(par, "speedup", "speedup"),
                                width="stretch")
                st.caption("Linha tracejada = speedup ideal (igual ao nº de threads).")
            else:
                st.caption("Precisa do sequencial.")

        g3, g4 = st.columns(2)
        with g3:
            st.markdown("**Eficiência** (speedup ÷ threads)")
            if tem_seq:
                st.altair_chart(grafico_linha(par, "eficiencia", "eficiência", "%"),
                                width="stretch")
        with g4:
            st.markdown("**Comparação direta por nº de threads**")
            st.altair_chart(alt.Chart(par).mark_bar().encode(
                x=alt.X("threads:O", title="Threads / processos"), xOffset="Método:N",
                y=alt.Y("mediana:Q", title="segundos"),
                color=alt.Color("Método:N", scale=ESCALA_COR),
                tooltip=["Método", "threads", alt.Tooltip("mediana:Q", format=".4f")]),
                width="stretch")

    st.markdown("**Tabela**")
    tabela = met[["Método", "threads", "mediana", "minimo", "maximo",
                  "execucoes", "speedup", "eficiencia"]].sort_values(["Método", "threads"])
    st.dataframe(tabela, hide_index=True, width="stretch", column_config={
        "threads": "Threads",
        "mediana": st.column_config.NumberColumn("Mediana (s)", format="%.4f"),
        "minimo": st.column_config.NumberColumn("Mín (s)", format="%.4f"),
        "maximo": st.column_config.NumberColumn("Máx (s)", format="%.4f"),
        "execucoes": "Execuções",
        "speedup": st.column_config.NumberColumn("Speedup", format="%.2f×"),
        "eficiencia": st.column_config.NumberColumn("Eficiência", format="percent"),
    })

    if len(tamanhos) > 1:
        st.divider()
        st.markdown("**Entre tamanhos de matriz**")
        todas = pd.concat([ex.calcular_metricas(historico, t) for t in tamanhos])
        opcoes = sorted(todas.loc[todas["metodo"] != "sequencial", "threads"].unique())
        if opcoes:
            t_cmp = st.selectbox("Threads para comparar entre tamanhos", opcoes)
            sel = todas[(todas["threads"] == t_cmp) | (todas["metodo"] == "sequencial")]
            h1, h2 = st.columns(2)
            for col, dados, y, titulo in (
                    (h1, sel, "mediana", f"Tempo × N ({t_cmp} threads)"),
                    (h2, sel[sel["metodo"] != "sequencial"], "speedup", f"Speedup × N ({t_cmp} threads)")):
                col.markdown(titulo)
                col.altair_chart(alt.Chart(dados).mark_line(point=True).encode(
                    x=alt.X("n:O", title="N"), y=alt.Y(f"{y}:Q", title=y),
                    color=alt.Color("Método:N", scale=ESCALA_COR),
                    tooltip=["Método", "n", alt.Tooltip(f"{y}:Q", format=".4f")]),
                    width="stretch")

    st.divider()
    c1, c2 = st.columns(2)
    c1.download_button("Baixar histórico (CSV)", ex.HISTORICO.read_bytes(),
                       file_name="historico_execucoes.csv", mime="text/csv")
    if c2.button("Apagar histórico"):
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


with aba_matrizes:
    tela_matrizes()
with aba_executar:
    tela_executar()
with aba_metricas:
    tela_metricas()
