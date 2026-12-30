"""Smoke tests das 7 páginas do dashboard Streamlit (banco populado, cold-start vazio e Vitrine Demo/Login)."""

from __future__ import annotations

from pathlib import Path

import pytest
import streamlit as st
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
    "app/pages/6_Controle_Financeiro.py",
]


@pytest.mark.skipif(not DB_PATH.exists(), reason="Banco data/carteira.db não encontrado")
@pytest.mark.parametrize("page_rel", PAGES)
def test_streamlit_page_renders_without_exception(page_rel: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(st, "secrets", {})
    monkeypatch.delenv("CARTEIRA_DB_PATH", raising=False)
    monkeypatch.delenv("CARTEIRA_DEMO_DB_PATH", raising=False)
    monkeypatch.delenv("CARTEIRA_APP_PASSWORD", raising=False)
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    monkeypatch.setenv("TURSO_DATABASE_URL", "")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    monkeypatch.setenv("CARTEIRA_DISABLE_AUTO_MARKET_SYNC", "1")
    st.cache_data.clear()
    at = AppTest.from_file(str(ROOT / page_rel), default_timeout=30)
    at.run()
    assert not at.exception, f"Erro ao renderizar {page_rel}: {at.exception}"


@pytest.mark.parametrize("page_rel", PAGES)
def test_streamlit_page_renders_with_empty_db(
    page_rel: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty_db = tmp_path / "empty.db"
    monkeypatch.setattr(st, "secrets", {})
    monkeypatch.setenv("CARTEIRA_DB_PATH", str(empty_db))
    monkeypatch.delenv("CARTEIRA_DEMO_DB_PATH", raising=False)
    monkeypatch.delenv("CARTEIRA_APP_PASSWORD", raising=False)
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    monkeypatch.setenv("TURSO_DATABASE_URL", "")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    monkeypatch.setenv("CARTEIRA_DISABLE_AUTO_MARKET_SYNC", "1")
    st.cache_data.clear()
    at = AppTest.from_file(str(ROOT / page_rel), default_timeout=30)
    at.run()
    assert not at.exception, f"Erro de cold-start em {page_rel}: {at.exception}"


def test_public_demo_and_private_login_switch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    demo_db = tmp_path / "demo.db"
    private_db = tmp_path / "private.db"
    monkeypatch.setattr(st, "secrets", {})
    monkeypatch.setenv("CARTEIRA_DEMO_DB_PATH", str(demo_db))
    monkeypatch.setenv("CARTEIRA_DB_PATH", str(private_db))
    monkeypatch.setenv("CARTEIRA_APP_PASSWORD", "segredo123")
    monkeypatch.setenv("TURSO_DATABASE_URL", "")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    monkeypatch.setenv("CARTEIRA_DISABLE_AUTO_MARKET_SYNC", "1")
    st.cache_data.clear()

    # 1. Visitante sem login vê a vitrine Demo completa (demo.db é criado, private.db NÃO é tocado)
    at = AppTest.from_file(str(ROOT / "app/Home.py"), default_timeout=30)
    at.run()
    assert not at.exception
    assert demo_db.exists()
    assert not private_db.exists()
    assert len(at.metric) == 5
    assert any("Modo Demonstração" in info.value for info in at.info)

    # 2. Página de lançamentos fica bloqueada em somente leitura no modo Demo
    at_lanc = AppTest.from_file(str(ROOT / "app/pages/4_Lancamentos_e_Importacao.py"), default_timeout=30)
    at_lanc.run()
    assert not at_lanc.exception
    assert any("somente leitura" in info.value for info in at_lanc.info)

    # 3. Senha incorreta mantém modo Demo e exibe erro
    at.sidebar.text_input[0].set_value("errada")
    at.sidebar.button[0].click()
    at.run()
    assert not at.exception
    assert not private_db.exists()
    assert len(at.sidebar.error) == 1

    # 4. Senha correta autentica e alterna para o banco privado (vazio -> mostra onboarding privado)
    at.sidebar.text_input[0].set_value("segredo123")
    at.sidebar.button[0].click()
    at.run()
    assert not at.exception
    assert private_db.exists()
    assert any("Banco local inicializado e vazio" in info.value for info in at.info)


def test_demo_mode_never_calls_turso_even_when_env_vars_set(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    demo_db = tmp_path / "demo.db"
    private_db = tmp_path / "private.db"
    monkeypatch.setattr(st, "secrets", {})
    monkeypatch.setenv("CARTEIRA_DEMO_DB_PATH", str(demo_db))
    monkeypatch.setenv("CARTEIRA_DB_PATH", str(private_db))
    monkeypatch.setenv("CARTEIRA_APP_PASSWORD", "segredo123")
    monkeypatch.setenv("TURSO_DATABASE_URL", "libsql://demo-isolation.turso.io")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "tok-isolation")
    monkeypatch.setenv("CARTEIRA_DISABLE_AUTO_MARKET_SYNC", "1")

    pull_calls: list[Path] = []
    monkeypatch.setattr(
        "app.components.theme.pull_from_turso",
        lambda db_path, config=None: pull_calls.append(Path(db_path)) or {},
    )
    st.cache_data.clear()

    # Visitante em Modo Demo NUNCA aciona Turso
    at = AppTest.from_file(str(ROOT / "app/Home.py"), default_timeout=30)
    at.run()
    assert not at.exception
    assert pull_calls == []
    assert not private_db.exists()

    # Após login privado, o pull é acionado uma vez na sessão
    at.sidebar.text_input[0].set_value("segredo123")
    at.sidebar.button[0].click()
    at.run()
    assert not at.exception
    assert len(pull_calls) == 1

    # Novo render na mesma sessão usa o flag _turso_pulled e não repete pull
    at.run()
    assert len(pull_calls) == 1
