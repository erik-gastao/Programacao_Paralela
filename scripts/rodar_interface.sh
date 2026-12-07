#!/usr/bin/env bash
# Abre a interface Streamlit (interface/app.py) dentro do WSL.
#
# Uso (da raiz do projeto, pelo Windows):
#   wsl bash scripts/rodar_interface.sh
# Depois abrir http://localhost:8501 no navegador do Windows.
#
# Na primeira vez cria o ambiente virtual (venv) em $VENV e instala as
# dependencias de interface/requirements.txt. O venv fica no disco do WSL
# (mais rapido que /mnt/c) e fora do projeto.

set -eu

PROJETO="$(cd "$(dirname "$0")/.." && pwd)"
VENV="${VENV:-$HOME/programacao_paralela/venv}"
REQUISITOS="$PROJETO/interface/requirements.txt"

if [ ! -x "$VENV/bin/python" ]; then
    echo "== Criando ambiente virtual em $VENV =="
    mkdir -p "$(dirname "$VENV")"
    if ! python3 -m venv "$VENV"; then
        rm -rf "$VENV"
        echo
        echo "Erro: o modulo venv do Python nao esta instalado no WSL."
        echo "Instale uma vez com:"
        echo "  wsl sudo apt install -y python3-venv"
        exit 1
    fi
fi

# Reinstala so quando requirements.txt mudou desde a ultima instalacao.
MARCA="$VENV/.requisitos_instalados"
if [ ! -f "$MARCA" ] || [ "$REQUISITOS" -nt "$MARCA" ]; then
    echo "== Instalando dependencias =="
    "$VENV/bin/python" -m pip install --upgrade pip -q
    "$VENV/bin/python" -m pip install -r "$REQUISITOS" -q
    touch "$MARCA"
fi

# Sem gcc/make a interface abre do mesmo jeito: mostra os resultados salvos
# (relatorio/dados/), so nao gera matrizes nem roda os programas.
command -v gcc >/dev/null && command -v make >/dev/null || {
    echo "Aviso: gcc/make nao encontrados. A interface abre so para ver os resultados"
    echo "salvos. Para rodar os programas: wsl bash scripts/instalar_dependencias.sh"; }

echo "== Interface em http://localhost:8501 (Ctrl+C para encerrar) =="
cd "$PROJETO"
exec "$VENV/bin/python" -m streamlit run interface/app.py \
    --server.headless true --browser.gatherUsageStats false
