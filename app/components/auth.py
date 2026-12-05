"""Autenticação opcional: Vitrine Demo Pública + Cofre Privado com login na barra lateral."""

from __future__ import annotations

import hmac
import os

import streamlit as st


def get_configured_password() -> str | None:
    """Retorna a senha configurada via env var ou st.secrets, ou None em modo local aberto."""
    env_pwd = os.environ.get("CARTEIRA_APP_PASSWORD") or os.environ.get("APP_PASSWORD")
    if env_pwd:
        return env_pwd.strip()
    try:
        if "APP_PASSWORD" in st.secrets:
            val = str(st.secrets["APP_PASSWORD"]).strip()
            if val:
                return val
    except Exception:
        return None
    return None


def is_demo_mode() -> bool:
    """True quando APP_PASSWORD está configurada e o visitante ainda não fez login."""
    return bool(get_configured_password()) and not bool(
        st.session_state.get("_portfolio_authenticated", False)
    )


def is_read_only_demo() -> bool:
    """Alias semântico para bloquear ações de escrita/importação/sync no modo Demo."""
    return is_demo_mode()


def render_demo_banner() -> None:
    """Exibe aviso no topo da página quando em modo Vitrine Demo Pública."""
    if not is_demo_mode():
        return
    st.info(
        "Modo Demonstração (dados fictícios, somente leitura). "
        "Para acessar seus investimentos e controle financeiro reais, entre com sua senha na barra lateral.",
        icon=":material/visibility:",
    )


def render_auth_sidebar() -> None:
    """Renderiza controle de login/logout na barra lateral quando APP_PASSWORD está ativa."""
    expected = get_configured_password()
    if not expected:
        return

    if not is_demo_mode():
        st.caption("Modo Privado · Dados reais")
        if st.button("Sair (voltar ao Demo)", icon=":material/logout:", key="_btn_logout", width="stretch"):
            st.session_state["_portfolio_authenticated"] = False
            st.session_state["_turso_pulled"] = False
            st.cache_data.clear()
            st.rerun()
        return

    st.caption("Modo Demo · Dados fictícios")
    with st.expander("Acessar meus dados", icon=":material/lock:", expanded=False):
        with st.form("form_login_portfolio"):
            pwd = st.text_input("Senha", type="password", placeholder="Digite a senha configurada")
            ok = st.form_submit_button("Entrar", icon=":material/lock_open:", type="primary", width="stretch")
            if ok:
                if hmac.compare_digest(pwd, expected):
                    st.session_state["_portfolio_authenticated"] = True
                    st.session_state["_turso_pulled"] = False
                    st.cache_data.clear()
                    st.rerun()
                else:
                    st.error("Senha incorreta.")
