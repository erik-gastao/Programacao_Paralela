import sys
from pathlib import Path

# Permite "import execucao" rodando pytest de qualquer pasta.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
