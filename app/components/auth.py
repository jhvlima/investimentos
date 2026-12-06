"""Autenticação opcional: Vitrine Demo Pública + Cofre Privado com cookie assinado (HMAC-SHA256)."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time

import streamlit as st
import streamlit.components.v1 as components

COOKIE_NAME = "portfolio_studio_auth"
COOKIE_MAX_AGE_SECONDS = 30 * 24 * 60 * 60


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


def get_cookie_secret() -> str:
    """Retorna segredo opcional para assinatura dos cookies (permite revogar sessões sem trocar APP_PASSWORD)."""
    env_sec = os.environ.get("CARTEIRA_AUTH_COOKIE_SECRET") or os.environ.get("AUTH_COOKIE_SECRET")
    if env_sec:
        return env_sec.strip()
    try:
        if "AUTH_COOKIE_SECRET" in st.secrets:
            return str(st.secrets["AUTH_COOKIE_SECRET"]).strip()
    except Exception:
        pass
    return ""


def _derive_signing_key(password: str, secret: str) -> bytes:
    payload = f"portfolio-studio-cookie-v1|{password}|{secret}".encode("utf-8")
    return hashlib.sha256(payload).digest()


def create_auth_token(
    password: str,
    ttl_seconds: int = COOKIE_MAX_AGE_SECONDS,
    now: int | None = None,
    secret: str | None = None,
) -> str:
    """Gera token assinado com expiração (nunca inclui a senha em texto claro)."""
    ts_now = int(time.time()) if now is None else int(now)
    exp = ts_now + int(ttl_seconds)
    sec = get_cookie_secret() if secret is None else secret
    key = _derive_signing_key(password, sec)
    msg = f"v1.{exp}".encode("utf-8")
    sig = hmac.new(key, msg, hashlib.sha256).hexdigest()
    return f"v1.{exp}.{sig}"


def verify_auth_token(
    token: str | None,
    password: str,
    now: int | None = None,
    secret: str | None = None,
) -> bool:
    """Valida formato, expiração e assinatura HMAC-SHA256 de um token de cookie."""
    if not token or not password:
        return False
    parts = str(token).strip().split(".")
    if len(parts) != 3 or parts[0] != "v1":
        return False
    try:
        exp = int(parts[1])
    except ValueError:
        return False

    ts_now = int(time.time()) if now is None else int(now)
    if exp <= ts_now:
        return False

    sec = get_cookie_secret() if secret is None else secret
    key = _derive_signing_key(password, sec)
    expected_sig = hmac.new(key, f"v1.{exp}".encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(parts[2], expected_sig)


def _has_valid_auth_cookie(expected_password: str) -> bool:
    try:
        raw_token = st.context.cookies.get(COOKIE_NAME)
    except Exception:
        return False
    return verify_auth_token(raw_token, expected_password)


def _flush_pending_cookie_action() -> None:
    """Grava ou remove o cookie no navegador após o rerun de login/logout."""
    action = st.session_state.pop("_pending_cookie_action", None)
    if not action:
        return

    kind, token, max_age = action
    value = token if kind == "set" else ""
    age = int(max_age) if kind == "set" else 0
    script = f"""
    <script>
    (function() {{
        var name = {json.dumps(COOKIE_NAME)};
        var value = {json.dumps(value)};
        var maxAge = {age};
        var proto = "http:";
        try {{
            proto = (window.parent && window.parent.location)
                ? window.parent.location.protocol
                : window.location.protocol;
        }} catch (e) {{}}
        var suffix = "; path=/; SameSite=Lax" + (proto === "https:" ? "; Secure" : "");
        var cookieStr = name + "=" + encodeURIComponent(value) + "; max-age=" + maxAge + suffix;
        try {{
            window.parent.document.cookie = cookieStr;
        }} catch (e) {{
            try {{
                document.cookie = cookieStr;
            }} catch (_) {{}}
        }}
    }})();
    </script>
    """
    components.html(script, height=0)


def is_demo_mode() -> bool:
    """True quando APP_PASSWORD está configurada e o visitante não possui sessão ou cookie válido."""
    expected = get_configured_password()
    if not expected:
        return False
    if st.session_state.get("_portfolio_authenticated", False):
        return False
    if not st.session_state.get("_logged_out_explicitly", False) and _has_valid_auth_cookie(expected):
        st.session_state["_portfolio_authenticated"] = True
        return False
    return True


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

    _flush_pending_cookie_action()

    if not is_demo_mode():
        st.caption("Modo Privado · Dados reais")
        if st.button("Sair (voltar ao Demo)", icon=":material/logout:", key="_btn_logout", width="stretch"):
            st.session_state["_portfolio_authenticated"] = False
            st.session_state["_logged_out_explicitly"] = True
            st.session_state["_turso_pulled"] = False
            st.session_state["_pending_cookie_action"] = ("clear", "", 0)
            st.cache_data.clear()
            st.rerun()
        return

    st.caption("Modo Demo · Dados fictícios")
    with st.expander("Acessar meus dados", icon=":material/lock:", expanded=False):
        with st.form("form_login_portfolio"):
            pwd = st.text_input("Senha", type="password", placeholder="Digite a senha configurada")
            remember = st.checkbox("Manter conectado por 30 dias", value=True)
            ok = st.form_submit_button("Entrar", icon=":material/lock_open:", type="primary", width="stretch")
            if ok:
                if hmac.compare_digest(pwd, expected):
                    st.session_state["_portfolio_authenticated"] = True
                    st.session_state["_logged_out_explicitly"] = False
                    st.session_state["_turso_pulled"] = False
                    st.session_state["_pending_cookie_action"] = (
                        ("set", create_auth_token(expected), COOKIE_MAX_AGE_SECONDS)
                        if remember
                        else ("clear", "", 0)
                    )
                    st.cache_data.clear()
                    st.rerun()
                else:
                    st.error("Senha incorreta.")
