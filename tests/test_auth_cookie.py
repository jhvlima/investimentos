"""Testes de persistência de login por cookie assinado (HMAC-SHA256)."""

from __future__ import annotations

from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.components.auth import (  # noqa: E402
    COOKIE_MAX_AGE_SECONDS,
    COOKIE_NAME,
    create_auth_token,
    is_demo_mode,
    verify_auth_token,
)


def test_create_and_verify_auth_token_security() -> None:
    token = create_auth_token("minha-senha", ttl_seconds=COOKIE_MAX_AGE_SECONDS, now=1_700_000_000, secret="s1")
    assert token.startswith("v1.")
    assert "minha-senha" not in token

    assert verify_auth_token(token, "minha-senha", now=1_700_000_100, secret="s1") is True
    # Expiração
    assert verify_auth_token(token, "minha-senha", now=1_700_000_000 + COOKIE_MAX_AGE_SECONDS, secret="s1") is False
    # Troca de senha ou segredo invalida imediatamente
    assert verify_auth_token(token, "outra-senha", now=1_700_000_100, secret="s1") is False
    assert verify_auth_token(token, "minha-senha", now=1_700_000_100, secret="s2") is False

    # Adulteração de timestamp ou assinatura
    parts = token.split(".")
    tampered_exp = f"v1.{int(parts[1]) + 9999}.{parts[2]}"
    tampered_sig = f"v1.{parts[1]}.{'0' * 64}"
    assert verify_auth_token(tampered_exp, "minha-senha", now=1_700_000_100, secret="s1") is False
    assert verify_auth_token(tampered_sig, "minha-senha", now=1_700_000_100, secret="s1") is False
    assert verify_auth_token("malformado", "minha-senha", now=1_700_000_100, secret="s1") is False
    assert verify_auth_token(None, "minha-senha", now=1_700_000_100, secret="s1") is False


def test_is_demo_mode_auto_authenticates_from_valid_cookie(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CARTEIRA_APP_PASSWORD", "segredo123")
    monkeypatch.setenv("CARTEIRA_AUTH_COOKIE_SECRET", "rotacao1")

    fake_session: dict = {}
    monkeypatch.setattr(st, "session_state", fake_session)

    # Sem cookie -> Demo
    monkeypatch.setattr(st, "context", SimpleNamespace(cookies={}))
    assert is_demo_mode() is True

    # Cookie inválido -> continua em Demo
    monkeypatch.setattr(st, "context", SimpleNamespace(cookies={COOKIE_NAME: "v1.9999999999.invalido"}))
    assert is_demo_mode() is True
    assert fake_session.get("_portfolio_authenticated") is None

    # Cookie válido -> entra direto no Modo Privado
    valid_tok = create_auth_token("segredo123")
    monkeypatch.setattr(st, "context", SimpleNamespace(cookies={COOKIE_NAME: valid_tok}))
    assert is_demo_mode() is False
    assert fake_session["_portfolio_authenticated"] is True

    # Logout explícito na sessão bloqueia re-login automático antes do navegador limpar o cookie
    fake_session.clear()
    fake_session["_logged_out_explicitly"] = True
    assert is_demo_mode() is True


def test_apptest_login_remember_and_logout_flow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    demo_db = tmp_path / "demo.db"
    private_db = tmp_path / "private.db"
    monkeypatch.setenv("CARTEIRA_DEMO_DB_PATH", str(demo_db))
    monkeypatch.setenv("CARTEIRA_DB_PATH", str(private_db))
    monkeypatch.setenv("CARTEIRA_APP_PASSWORD", "segredo123")
    monkeypatch.setenv("CARTEIRA_AUTH_COOKIE_SECRET", "cookie-key-test")
    monkeypatch.setenv("TURSO_DATABASE_URL", "")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    st.cache_data.clear()

    at = AppTest.from_file(str(ROOT / "app/Home.py"), default_timeout=30)
    at.run()
    assert not at.exception
    assert len(at.sidebar.checkbox) == 1
    assert at.sidebar.checkbox[0].value is True

    # Login mantendo checkbox marcado -> alterna para Modo Privado sem erros
    at.sidebar.text_input[0].set_value("segredo123")
    at.sidebar.button[0].click()
    at.run()
    assert not at.exception
    assert private_db.exists()
    assert any("Modo Privado" in c.value for c in at.sidebar.caption)

    # Logout volta para Demo sem erros
    logout_btn = [b for b in at.sidebar.button if "Sair" in b.label][0]
    logout_btn.click()
    at.run()
    assert not at.exception
    assert any("Modo Demo" in c.value for c in at.sidebar.caption)
