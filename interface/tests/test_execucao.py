"""Testes da logica da interface (sem Streamlit, sem rodar binarios)."""

import math

import pandas as pd
import pytest

import execucao as ex

SAIDA_CUDA = ("CUDA: 4x4 * 4x4 (bloco 16x16, kernel tiling, grade 1x1, 256 threads) "
              "-> tempo de multiplicacao: 0.5 s | copia_h2d: 0.1 s | kernel: 0.3 s "
              "| copia_d2h: 0.1 s")
SAIDA_MPI = ("MPI: 4x4 * 4x4 (4 processos) -> tempo de multiplicacao: 0.8 s "
             "| comunicacao: 0.15 s | calculo: 0.6 s | espera: 0.05 s")


def linhas(*registros):
    """DataFrame no formato do historico; campos omitidos viram NaN."""
    return pd.DataFrame(registros, columns=ex.CAMPOS_HISTORICO)


def reg(metodo, config, tempo, n=1000, workers=1, **extras):
    r = {"n": n, "metodo": metodo, "config": config, "workers": workers,
         "tempo_s": tempo, "codigo_saida": 0}
    r.update(extras)
    return r


def test_ler_saida_cuda():
    r = ex.ler_saida(SAIDA_CUDA)
    assert r["tempo_s"] == 0.5
    assert r["kernel"] == 0.3
    assert r["copia_h2d"] == 0.1
    assert r["copia_d2h"] == 0.1


def test_ler_saida_mpi():
    r = ex.ler_saida(SAIDA_MPI)
    assert r["tempo_s"] == 0.8
    assert r["workers"] == 4
    assert r["comunicacao"] == 0.15
    assert r["calculo"] == 0.6
    assert r["espera"] == 0.05


def test_espera_mpi_no_historico():
    df = linhas(reg("sequencial", "", 10.0),
                reg("mpi", "4", 3.0, workers=4, comunicacao=0.3, calculo=2.5, espera=0.2))
    met = ex.calcular_metricas(df, 1000).set_index("metodo")
    assert met.loc["mpi", "espera"] == pytest.approx(0.2)


def test_ler_saida_sem_tempo():
    assert ex.ler_saida("Erro: algo")["tempo_s"] is None


def test_metricas_speedup_eficiencia():
    df = linhas(reg("sequencial", "", 10.0), reg("sequencial", "", 10.0),
                reg("openmp", "4", 2.4, workers=4), reg("openmp", "4", 2.6, workers=4))
    met = ex.calcular_metricas(df, 1000).set_index(["metodo", "config"])
    o = met.loc[("openmp", "4")]
    assert o["media"] == pytest.approx(2.5)
    assert o["speedup"] == pytest.approx(4.0)
    assert o["eficiencia"] == pytest.approx(1.0)
    assert o["karp_flatt"] == pytest.approx(0.0)
    assert o["execucoes"] == 2


def test_karp_flatt():
    df = linhas(reg("sequencial", "", 10.0), reg("fork", "4", 5.0, workers=4))
    met = ex.calcular_metricas(df, 1000).set_index("metodo")
    assert met.loc["fork", "karp_flatt"] == pytest.approx(1 / 3)


def test_cuda_sem_eficiencia():
    df = linhas(reg("sequencial", "", 10.0),
                reg("cuda", "16-tiling", 0.5, kernel=0.25, copia_h2d=0.1, copia_d2h=0.15))
    met = ex.calcular_metricas(df, 1000).set_index("metodo")
    c = met.loc["cuda"]
    assert c["speedup"] == pytest.approx(20.0)
    assert c["speedup_kernel"] == pytest.approx(40.0)
    assert math.isnan(c["eficiencia"])
    assert math.isnan(c["karp_flatt"])


def test_sem_sequencial_speedup_nan():
    met = ex.calcular_metricas(linhas(reg("fork", "2", 3.0, workers=2)), 1000)
    assert math.isnan(met["speedup"].iloc[0])


def test_melhores_por_metodo():
    df = linhas(reg("sequencial", "", 10.0),
                reg("fork", "2", 6.0, workers=2), reg("fork", "4", 3.0, workers=4),
                reg("openmp", "2", 5.0, workers=2))
    melhores = ex.melhores_por_metodo(ex.calcular_metricas(df, 1000)).set_index("metodo")
    assert melhores.loc["fork", "config"] == "4"
    assert melhores.loc["openmp", "config"] == "2"
    assert len(melhores) == 3


def test_montar_comando_cuda_e_mpi():
    b = ex.BIN
    assert ex.montar_comando(ex.POR_CHAVE["cuda"], "16-tiling") == [str(b / "cod_cuda"), "16", "tiling"]
    assert ex.montar_comando(ex.POR_CHAVE["cuda"], "32-ingenuo-float") == [
        str(b / "cod_cuda"), "32", "ingenuo", "float"]
    assert ex.montar_comando(ex.POR_CHAVE["mpi"], "4") == \
        ex.MPIRUN + ["-np", "4", str(b / "cod_mpi")]
    assert ex.montar_comando(ex.POR_CHAVE["openmp"], "8") == [str(b / "cod_openmp"), "8"]
    assert ex.montar_comando(ex.POR_CHAVE["sequencial"], "") == [str(b / "cod_sequencial")]


def test_metodos_disponiveis(tmp_path, monkeypatch):
    (tmp_path / "cod_sequencial").write_text("")
    monkeypatch.setattr(ex, "BIN", tmp_path)
    assert [m.chave for m in ex.metodos_disponiveis()] == ["sequencial"]


def test_historico_antigo(tmp_path, monkeypatch):
    antigo = tmp_path / "historico.csv"
    antigo.write_text(
        "data,rodada,n,metodo,threads,repeticao,tempo_s,tempo_total_s,codigo_saida\n"
        "2026-12-02T10:00:00,r1,1000,openmp,4,1,2.5,3.0,0\n"
        "2026-12-02T10:00:01,r1,1000,sequencial,1,1,10.0,11.0,0\n")
    monkeypatch.setattr(ex, "HISTORICO", antigo)
    df = ex.ler_historico()
    assert list(df["config"]) == ["4", ""]
    met = ex.calcular_metricas(df, 1000).set_index("metodo")
    assert met.loc["openmp", "speedup"] == pytest.approx(4.0)
    assert met.loc["openmp", "workers"] == 4


def test_historico_de_execucoes(tmp_path):
    csv_exec = tmp_path / "execucoes.csv"
    csv_exec.write_text(
        "fase,n,programa,config,workers,execucao,tempo_medido_s,tempo_total_processo_s,codigo_saida,extras\n"
        "geracao,1000,gerar_matriz,-,1,1,,0.5,0,\n"
        "multiplicacao,1000,cod_sequencial,-,1,1,10.0,11.0,0,\n"
        "multiplicacao,1000,cod_mpi,4,4,2,3.0,3.5,0,comunicacao=0.4;calculo=2.6\n"
        "multiplicacao,1000,cod_cuda,16-tiling,1,1,0.5,2.0,0,copia_h2d=0.1;kernel=0.3;copia_d2h=0.1\n"
        "comparacao,1000,comp_fork,4,4,1,0.1,0.2,0,\n")
    df = ex.historico_de_execucoes(csv_exec)
    assert list(df["metodo"]) == ["sequencial", "mpi", "cuda"]
    assert list(df["config"]) == ["", "4", "16-tiling"]
    assert list(df["repeticao"]) == [1, 2, 1]
    assert df.loc[df["metodo"] == "mpi", "comunicacao"].iloc[0] == pytest.approx(0.4)
    assert df.loc[df["metodo"] == "cuda", "kernel"].iloc[0] == pytest.approx(0.3)
    met = ex.calcular_metricas(df, 1000).set_index("metodo")
    assert met.loc["cuda", "speedup_kernel"] == pytest.approx(10.0 / 0.3)
    assert met.loc["mpi", "workers"] == 4


def test_gravar_em_historico_antigo(tmp_path, monkeypatch):
    """Acrescentar linhas novas a um historico no formato antigo nao pode corromper o arquivo."""
    antigo = tmp_path / "historico.csv"
    antigo.write_text(
        "data,rodada,n,metodo,threads,repeticao,tempo_s,tempo_total_s,codigo_saida\n"
        "2026-12-02T10:00:00,r1,1000,openmp,4,1,2.5,3.0,0\n")
    monkeypatch.setattr(ex, "HISTORICO", antigo)
    nova = {c: "" for c in ex.CAMPOS_HISTORICO}
    nova.update(n=1000, metodo="cuda", config="16-tiling", workers=1, repeticao=1,
                tempo_s=0.5, codigo_saida=0, kernel=0.3)
    ex.gravar_historico([nova])
    df = ex.ler_historico()
    assert sorted(df["metodo"]) == ["cuda", "openmp"]
    assert df.loc[df["metodo"] == "openmp", "config"].iloc[0] == "4"


def test_mpi_indisponivel_sem_mpirun(tmp_path, monkeypatch):
    """Binario cod_mpi velho nao serve sem mpirun para lanca-lo."""
    for nome in ("cod_sequencial", "cod_mpi"):
        (tmp_path / nome).write_text("")
    monkeypatch.setattr(ex, "BIN", tmp_path)
    monkeypatch.setattr(ex.shutil, "which", lambda cmd: None)
    assert [m.chave for m in ex.metodos_disponiveis()] == ["sequencial"]


# ------------------------------------------------- formato binario das matrizes
def test_bin_ida_e_volta(tmp_path):
    """Grava em .bin, le de volta igual; dimensoes le so o cabecalho."""
    import numpy as np
    m = np.arange(12, dtype=float).reshape(3, 4)
    caminho = tmp_path / "m.bin"
    ex.escrever_matriz_bin(caminho, m)
    assert caminho.stat().st_size == ex.TAM_CABECALHO + 12 * 8
    assert ex.dimensoes(caminho) == (3, 4)
    assert (ex.ler_matriz(caminho) == m).all()


def test_bin_invalido(tmp_path):
    caminho = tmp_path / "x.bin"
    caminho.write_bytes(b"nao e matriz")
    assert ex.dimensoes(caminho) is None


def test_arquivo_matriz_vale_o_mais_recente(tmp_path):
    """Mesma regra do ler_entrada em C: .bin e .csv juntos -> o mais novo."""
    import os
    assert ex.arquivo_matriz("matriz_a", tmp_path) is None
    b, c = tmp_path / "matriz_a.bin", tmp_path / "matriz_a.csv"
    ex.escrever_matriz_bin(b, [[1.0]])
    c.write_text("2\n")
    os.utime(b, ns=(1_000_000_000, 1_000_000_000))
    os.utime(c, ns=(2_000_000_000, 2_000_000_000))
    assert ex.arquivo_matriz("matriz_a", tmp_path) == c
    os.utime(b, ns=(3_000_000_000, 3_000_000_000))
    assert ex.arquivo_matriz("matriz_a", tmp_path) == b


def test_salvar_e_previa(tmp_path, monkeypatch):
    """Matrizes digitadas viram .bin, apagam CSV e resultados velhos; a previa
    le so o canto da matriz."""
    monkeypatch.setattr(ex, "PASTA_EXECUCAO", tmp_path)
    (tmp_path / "matriz_a.csv").write_text("9\n")
    (tmp_path / "resultado_fork.bin").write_bytes(b"velho")
    df = pd.DataFrame([[float(i * 10 + j) for j in range(10)] for i in range(10)])
    ex.salvar_matrizes(df, df)
    assert not (tmp_path / "matriz_a.csv").exists()
    assert not (tmp_path / "resultado_fork.bin").exists()
    assert ex.dimensoes_atuais() == ((10, 10), (10, 10), True)
    p = ex.previa("matriz_a", tamanho=3)
    assert p.shape == (3, 3) and p.iloc[2, 1] == 21.0


# ------------------------------------------------------------- projecao
def test_projecao_regra_de_3_cubica():
    """Dobrar N multiplica o tempo por 8; no CUDA as copias crescem com N^2."""
    import execucao as ex
    df = linhas(
        reg("sequencial", "", 1.0), reg("sequencial", "", 1.0),
        reg("cuda", "16-tiling", 0.5, kernel=0.25, copia_h2d=0.1, copia_d2h=0.15),
    )
    df["n"] = 1000
    ant = df.copy()
    ant["n"] = 500
    ant["tempo_s"] = ant["tempo_s"] / 8
    t = ex.tabela_projecao(pd.concat([ant, df]), alvos=(2000,))
    seq = t[t["metodo"] == "sequencial"].iloc[0]
    cuda = t[t["metodo"] == "cuda"].iloc[0]
    assert seq["proj_2000"] == pytest.approx(8.0)
    assert seq["erro_pct"] == pytest.approx(0.0)
    assert cuda["proj_2000"] == pytest.approx(0.25 * 8 + 0.25 * 4)


def test_tempo_legivel():
    assert ex.tempo_legivel(12.34) == "12,3 s"
    assert ex.tempo_legivel(150) == "2,5 min"
    assert ex.tempo_legivel(6120) == "1,7 h"
    assert ex.tempo_legivel(float("nan")) == "—"


def test_hardware_da_fonte(tmp_path):
    """Le CPU/GPU do cabecalho dos logs salvos, nao da maquina atual."""
    (tmp_path / "execucoes.csv").write_text("x\n")
    (tmp_path / "testes-matriz-1k.txt").write_text(
        "#####\n# CPU: Intel i5-9400F, 6 CPUs logicas\n# GPU: RTX 2060, 12288 MiB\n#####\n\nresto\n")
    assert ex.hardware_da_fonte(tmp_path / "execucoes.csv") == {
        "CPU": "Intel i5-9400F, 6 CPUs logicas", "GPU": "RTX 2060, 12288 MiB"}
    assert ex.hardware_da_fonte(None) == {}
