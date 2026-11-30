"""Smoke tests das 5 páginas do dashboard Streamlit usando AppTest."""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "carteira.db"

PAGES = [
    "app/Home.py",
    "app/pages/1_Custodia_Multi_Classe.py",
    "app/pages/2_Proventos_e_Barsi.py",
    "app/pages/3_Risco_e_Encerrados.py",
    "app/pages/4_Lancamentos_e_Importacao.py",
    "app/pages/5_Aportes_e_Corretoras.py",
]


@pytest.mark.skipif(not DB_PATH.exists(), reason="Banco data/carteira.db não encontrado")
@pytest.mark.parametrize("page_rel", PAGES)
def test_streamlit_page_renders_without_exception(page_rel: str) -> None:
    at = AppTest.from_file(str(ROOT / page_rel), default_timeout=30)
    at.run()
    assert not at.exception, f"Erro ao renderizar {page_rel}: {at.exception}"
