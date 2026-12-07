"""Converte relatorio/relatorio.md em PDF (relatorio/relatorio.pdf).

Uso (dentro do WSL, com o venv da interface; precisa do Google Chrome no Windows):
    ~/programacao_paralela/venv/bin/python scripts/gerar_relatorio.py

Passos: Markdown -> HTML (biblioteca 'markdown', com CSS proprio) -> PDF pelo
Chrome em modo headless (--print-to-pdf). As figuras e tabelas citadas no .md
vem de relatorio/figuras e relatorio/tabelas (scripts/gerar_graficos.py).
Se o Chrome nao for achado, o HTML fica pronto e basta imprimi-lo como PDF
pelo navegador.
"""

import subprocess
import sys
from pathlib import Path

import markdown

RAIZ = Path(__file__).resolve().parent.parent
PASTA = RAIZ / "relatorio"
CHROME = Path("/mnt/c/Program Files/Google/Chrome/Application/chrome.exe")

CSS = """
@page { size: A4; margin: 2cm 1.8cm; }
body { font-family: "Segoe UI", Arial, sans-serif; font-size: 10.5pt; line-height: 1.45; color: #222; }
h1 { font-size: 20pt; margin-bottom: 0.2em; }
h2 { font-size: 14pt; border-bottom: 1px solid #ccc; padding-bottom: 2px; margin-top: 1.4em; }
h3 { font-size: 11.5pt; margin-top: 1.1em; }
table { border-collapse: collapse; margin: 0.6em 0; font-size: 9pt; page-break-inside: avoid; }
th, td { border: 1px solid #bbb; padding: 3px 7px; }
td { white-space: nowrap; }
p, li { orphans: 3; widows: 3; }
h2, h3, p:has(+ table) { page-break-after: avoid; }
th { background: #f0f0f0; }
img { max-width: 78%; display: block; margin: 0.6em auto; page-break-inside: avoid; }
code, pre { font-family: Consolas, monospace; font-size: 9pt; background: #f6f6f6; }
pre { padding: 6px 8px; overflow-x: auto; white-space: pre-wrap; }
em.legenda { display: block; text-align: center; font-size: 9pt; color: #555; margin-top: -0.3em; }
"""


def main() -> int:
    origem = PASTA / "relatorio.md"
    if not origem.exists():
        print(f"Erro: {origem} nao existe")
        return 1
    corpo = markdown.markdown(origem.read_text(encoding="utf-8"),
                              extensions=["tables", "fenced_code", "sane_lists"])
    html = PASTA / "relatorio.html"
    html.write_text(f'<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
                    f"<title>Programação Paralela — Relatório</title><style>{CSS}</style></head>"
                    f"<body>{corpo}</body></html>", encoding="utf-8")
    print("HTML:", html)
    if not CHROME.exists():
        print("Chrome nao encontrado: abra o HTML no navegador e imprima como PDF.")
        return 0
    pdf = PASTA / "relatorio.pdf"
    conv = lambda p: subprocess.check_output(["wslpath", "-w", str(p)], text=True).strip()  # noqa: E731
    subprocess.run([str(CHROME), "--headless", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={conv(pdf)}", "file:///" + conv(html).replace("\\", "/")],
                   check=True, capture_output=True)
    print("PDF: ", pdf)
    return 0


if __name__ == "__main__":
    sys.exit(main())
