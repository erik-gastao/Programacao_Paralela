#!/usr/bin/env bash
# Instala as dependencias do projeto no WSL (Ubuntu). Idempotente: so
# instala o que falta, entao pode rodar de novo sem problema.
#
# Uso (da raiz do projeto, pelo Windows):
#   wsl bash scripts/instalar_dependencias.sh          -> gcc, make, venv, OpenMPI
#   wsl bash scripts/instalar_dependencias.sh --cuda   -> + CUDA Toolkit (grande)
#
# Pede a senha do sudo (apt). O CUDA Toolkit instala so o compilador e as
# bibliotecas: o driver da GPU e o do Windows, nunca instalar um driver NVIDIA
# dentro do WSL.

set -eu

COM_CUDA=0
for arg in "$@"; do
    case "$arg" in
        --cuda) COM_CUDA=1 ;;
        *) echo "Uso: $0 [--cuda]"; exit 1 ;;
    esac
done

tem() { command -v "$1" >/dev/null 2>&1; }

# ---------------------------------------------------------- pacotes basicos
FALTAM=()
tem gcc    || FALTAM+=(build-essential)
tem make   || FALTAM+=(build-essential)
tem mpicc  || FALTAM+=(openmpi-bin libopenmpi-dev)
tem mpirun || FALTAM+=(openmpi-bin)
python3 -c "import venv, ensurepip" 2>/dev/null || FALTAM+=(python3-venv)

if [ ${#FALTAM[@]} -gt 0 ]; then
    # Remove duplicados mantendo a ordem.
    PACOTES=$(printf '%s\n' "${FALTAM[@]}" | awk '!visto[$0]++' | tr '\n' ' ')
    echo "== Instalando: $PACOTES=="
    sudo apt update
    # shellcheck disable=SC2086
    sudo apt install -y $PACOTES
else
    echo "== gcc, make, MPI e venv ja instalados =="
fi

# ------------------------------------------------------------------- CUDA
if [ "$COM_CUDA" -eq 1 ]; then
    if tem nvcc || [ -x /usr/local/cuda/bin/nvcc ]; then
        echo "== CUDA Toolkit ja instalado =="
    else
        if ! tem nvidia-smi; then
            echo "Erro: nvidia-smi nao encontrado no WSL. Instale/atualize o driver NVIDIA no Windows."
            exit 1
        fi
        # Versao maxima de CUDA que o driver do Windows suporta (ex.: 13.5).
        # O nvidia-smi novo escreve "CUDA UMD Version", o antigo "CUDA Version".
        MAX=$(nvidia-smi | grep -oE 'CUDA (UMD )?Version: [0-9.]+' | awk '{print $NF}' | head -1)
        if [ -z "$MAX" ]; then
            echo "Erro: nao consegui ler a versao de CUDA do nvidia-smi."
            exit 1
        fi
        echo "== Driver suporta CUDA ate $MAX =="

        if ! dpkg -s cuda-keyring >/dev/null 2>&1; then
            TMP=$(mktemp -d)
            wget -q -O "$TMP/cuda-keyring.deb" \
                https://developer.download.nvidia.com/compute/cuda/repos/wsl-ubuntu/x86_64/cuda-keyring_1.1-1_all.deb
            sudo dpkg -i "$TMP/cuda-keyring.deb"
            rm -rf "$TMP"
        fi
        sudo apt update

        # Maior pacote cuda-toolkit-X-Y com X.Y <= versao do driver.
        ALVO=$(apt-cache pkgnames cuda-toolkit- | grep -E '^cuda-toolkit-[0-9]+-[0-9]+$' |
            while read -r pkg; do
                v=${pkg#cuda-toolkit-}; v=${v/-/.}
                if [ "$(printf '%s\n%s\n' "$v" "$MAX" | sort -V | tail -1)" = "$MAX" ]; then
                    echo "$v $pkg"
                fi
            done | sort -V | tail -1 | awk '{print $2}')
        if [ -z "$ALVO" ]; then
            echo "Erro: nenhum cuda-toolkit-X-Y <= $MAX no repositorio NVIDIA."
            exit 1
        fi
        echo "== Instalando $ALVO =="
        sudo apt install -y "$ALVO"
    fi
    # O instalador cria /usr/local/cuda, mas nao poe o nvcc no PATH.
    if ! tem nvcc && [ -x /usr/local/cuda/bin/nvcc ]; then
        LINHA='export PATH=/usr/local/cuda/bin:$PATH'
        grep -qxF "$LINHA" "$HOME/.bashrc" || echo "$LINHA" >> "$HOME/.bashrc"
        echo "== nvcc adicionado ao PATH em ~/.bashrc (abra um novo terminal WSL) =="
        export PATH=/usr/local/cuda/bin:$PATH
    fi
fi

# ----------------------------------------------------------------- resumo
versao() { if tem "$1"; then "$@" 2>&1 | head -1; else echo "ausente"; fi; }
echo
echo "gcc:    $(versao gcc --version)"
echo "make:   $(versao make --version)"
echo "mpicc:  $(versao mpicc --version)"
echo "mpirun: $(versao mpirun --version)"
if tem nvcc; then echo "nvcc:   $(nvcc --version | tail -1)"; else echo "nvcc:   ausente (use --cuda)"; fi
