"""Smoke test da tela: renderiza sem excecao (usa os binarios de bin/, via make)."""

from pathlib import Path

import pytest

pytest.importorskip("streamlit.testing.v1")
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = Path(__file__).resolve().parent.parent / "app.py"


def test_tela_inicial_sem_excecao(tmp_path, monkeypatch):
    monkeypatch.setenv("DIR_INTERFACE", str(tmp_path))
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception
    assert len(at.tabs) == 4
