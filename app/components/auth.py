"""Autenticação opcional: Vitrine Demo Pública + Cofre Privado (Google OAuth OIDC e/ou senha com cookie)."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import time
from typing import Any

import streamlit as st
import streamlit.components.v1 as components

COOKIE_NAME = "portfolio_studio_auth"
COOKIE_MAX_AGE_SECONDS = 30 * 24 * 60 * 60
_SENTINEL = object()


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


def _parse_email_list(raw: Any) -> set[str]:
    if raw is None:
        return set()
    if isinstance(raw, str):
        items = re.split(r"[,;\n]+", raw)
    elif isinstance(raw, (list, tuple, set)):
        items = [str(item) for item in raw]
    else:
        return set()
    return {item.strip().lower() for item in items if item and item.strip()}


def get_allowed_google_emails() -> set[str]:
    """Retorna o conjunto normalizado de e-mails Google autorizados a acessar o Modo Privado."""
    env_emails = os.environ.get("CARTEIRA_ALLOWED_GOOGLE_EMAILS") or os.environ.get("ALLOWED_GOOGLE_EMAILS")
    if env_emails:
        parsed = _parse_email_list(env_emails)
        if parsed:
            return parsed
    try:
        if "ALLOWED_GOOGLE_EMAILS" in st.secrets:
            parsed = _parse_email_list(st.secrets["ALLOWED_GOOGLE_EMAILS"])
            if parsed:
                return parsed
        auth_sec = st.secrets.get("auth") if "auth" in st.secrets else None
        if auth_sec and hasattr(auth_sec, "get") and "ALLOWED_GOOGLE_EMAILS" in auth_sec:
            return _parse_email_list(auth_sec.get("ALLOWED_GOOGLE_EMAILS"))
    except Exception:
        pass
    return set()


def _has_oauth_fields(section: Any) -> bool:
    if section is None:
        return False
    try:
        client_id = str(section.get("client_id", "")).strip()
        client_secret = str(section.get("client_secret", "")).strip()
        metadata_url = str(section.get("server_metadata_url", "")).strip()
        return bool(client_id and client_secret and metadata_url)
    except Exception:
        return False


def get_google_oauth_provider() -> str | None:
    """Retorna 'google' ([auth.google]), '' ([auth] padrão), ou None se Google OAuth não estiver configurado."""
    try:
        auth_sec = st.secrets.get("auth") if "auth" in st.secrets else None
    except Exception:
        return None
    if not auth_sec:
        return None
    try:
        redirect_uri = str(auth_sec.get("redirect_uri", "")).strip()
        cookie_secret = str(auth_sec.get("cookie_secret", "")).strip()
    except Exception:
        return None
    if not redirect_uri or not cookie_secret:
        return None
    google_sub = auth_sec.get("google") if hasattr(auth_sec, "get") else None
    if _has_oauth_fields(google_sub):
        return "google"
    if _has_oauth_fields(auth_sec):
        return ""
    return None


def is_google_oauth_configured() -> bool:
    """True quando `[auth]` (ou `[auth.google]`) está configurado em secrets.toml."""
    return get_google_oauth_provider() is not None


def is_auth_required() -> bool:
    """True quando senha (`APP_PASSWORD`) ou Google OAuth está configurado."""
    return bool(get_configured_password()) or is_google_oauth_configured()


def _read_user_field(user_obj: Any, key: str, default: Any = None) -> Any:
    if user_obj is None:
        return default
    try:
        val = getattr(user_obj, key, _SENTINEL)
        if val is not _SENTINEL:
            return val
    except Exception:
        pass
    try:
        if hasattr(user_obj, "get"):
            return user_obj.get(key, default)
    except Exception:
        pass
    return default


def _get_google_user_info() -> tuple[bool, str, bool]:
    try:
        user_obj = st.user
    except Exception:
        return False, "", False
    is_logged = bool(_read_user_field(user_obj, "is_logged_in", False))
    email = str(_read_user_field(user_obj, "email", "") or "").strip().lower()
    raw_verified = _read_user_field(user_obj, "email_verified", True)
    email_verified = False if raw_verified is False else True
    return is_logged, email, email_verified


def get_authenticated_google_email() -> str | None:
    """Retorna o e-mail Google autenticado e verificado, ou None se não logado."""
    if not is_google_oauth_configured():
        return None
    is_logged, email, email_verified = _get_google_user_info()
    if is_logged and email and email_verified:
        return email
    return None


def is_google_user_authorized() -> bool:
    """Fail-closed: libera Modo Privado apenas se o e-mail Google autenticado estiver em ALLOWED_GOOGLE_EMAILS."""
    email = get_authenticated_google_email()
    if not email:
        return False
    allowed = get_allowed_google_emails()
    return bool(allowed and email in allowed)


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
    """True quando autenticação está ativa e o visitante não possui sessão Google autorizada, sessão ou cookie válido."""
    if not is_auth_required():
        return False
    if is_google_user_authorized():
        return False
    if st.session_state.get("_portfolio_authenticated", False):
        return False
    expected = get_configured_password()
    if expected and not st.session_state.get("_logged_out_explicitly", False) and _has_valid_auth_cookie(expected):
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
        "Para acessar seus investimentos e controle financeiro reais, faça login na barra lateral.",
        icon=":material/visibility:",
    )


def render_auth_sidebar() -> None:
    """Renderiza controle de login/logout (Google OAuth e/ou senha) na barra lateral."""
    if not is_auth_required():
        return

    _flush_pending_cookie_action()

    if is_google_user_authorized():
        email_auth = get_authenticated_google_email() or "Google"
        st.caption(f"Modo Privado · {email_auth}")
        if st.button("Sair (voltar ao Demo)", icon=":material/logout:", key="_btn_logout", width="stretch"):
            st.session_state["_portfolio_authenticated"] = False
            st.session_state["_turso_pulled"] = False
            st.cache_data.clear()
            st.logout()
        return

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

    provider = get_google_oauth_provider()
    is_logged, raw_email, email_verified = _get_google_user_info()
    if provider is not None and is_logged:
        if not get_allowed_google_emails():
            st.warning("Login Google ativo, mas `ALLOWED_GOOGLE_EMAILS` não está configurada.")
        elif not email_verified or not raw_email:
            st.warning("Não foi possível confirmar o e-mail verificado da conta Google.")
        else:
            st.warning(f"Conta `{raw_email}` não autorizada para dados privados.")
        if st.button("Sair da conta Google", icon=":material/logout:", key="_btn_google_logout_unauth", width="stretch"):
            st.logout()

    expected = get_configured_password()
    with st.expander("Acessar meus dados", icon=":material/lock:", expanded=False):
        if provider is not None:
            if st.button(
                "Entrar com Google",
                icon=":material/account_circle:",
                type="primary",
                key="_btn_google_login",
                width="stretch",
            ):
                try:
                    st.login(provider or None)
                except Exception as exc:
                    st.error(f"Não foi possível iniciar o login com Google: {exc}")

        if expected:
            if provider is not None:
                st.divider()
            btn_type = "secondary" if provider is not None else "primary"
            with st.form("form_login_portfolio"):
                pwd = st.text_input("Senha", type="password", placeholder="Digite a senha configurada")
                remember = st.checkbox("Manter conectado por 30 dias", value=True)
                ok = st.form_submit_button("Entrar", icon=":material/lock_open:", type=btn_type, width="stretch")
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
