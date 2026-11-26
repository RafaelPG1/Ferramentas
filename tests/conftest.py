import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")      # janela sem tela: roda em qualquer máquina
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "habilidades" / "fluxo"))   # o motor do Fluxo (import engine)

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication
    from app import janela
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(janela.estilo())          # com o estilo real: foi ele que espremeu os campos no Windows
    return app


@pytest.fixture(autouse=True)
def _dados_isolados(tmp_path, monkeypatch):
    """Histórico e logs do app nunca vão para a pasta real do usuário durante os testes."""
    monkeypatch.setenv("FERRAMENTAS_DADOS", str(tmp_path / "_dados"))
