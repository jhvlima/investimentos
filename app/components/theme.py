"""Identidade visual moderna, biblioteca de ícones SVG, formatação e gradiente sutil de tabelas."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import html
import math
import os
from pathlib import Path
import sys
from typing import Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

try:
    MARKET_SYNC_TZ = ZoneInfo("America/Sao_Paulo")
except ZoneInfoNotFoundError:
    MARKET_SYNC_TZ = timezone(timedelta(hours=-3))

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from app.components.auth import (  # noqa: E402
    is_demo_mode,
    render_auth_sidebar,
    render_demo_banner,
)
from carteira.db import (  # noqa: E402
    DEFAULT_DB_PATH,
    PortfolioRepository,
    TursoConfig,
    get_connection,
    get_turso_config,
    pull_from_turso,
    push_to_turso,
)

PALETTE = {
    "primary": "#0D9488",      # teal esmeralda moderno
    "primary_dark": "#0F766E",
    "secondary": "#2563EB",    # azul institucional
    "accent": "#D97706",       # âmbar quente
    "purple": "#7C3AED",       # violeta
    "positive": "#10B981",     # verde esmeralda
    "negative": "#EF4444",     # coral/vermelho suave
    "muted": "#64748B",        # ardósia
    "ink": "#0F172A",
    "grid": "#E2E8F0",
}

CLASS_COLORS = {
    "Ações B3": "#0D9488",
    "Renda Fixa": "#2563EB",
    "Ações EUA": "#7C3AED",
    "Cripto": "#D97706",
}

# Biblioteca de ícones SVG minimalistas (traço 1.8px estilo Lucide/Linear)
SVG_ICONS: dict[str, str] = {
    "brand": (
        '<svg viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg">'
        '<rect width="32" height="32" rx="9" fill="url(#brand_grad)"/>'
        '<path d="M9 21V15.5M14 21V11.5M19 21V14M24 21V9.5" stroke="#FFFFFF" stroke-width="2.4" stroke-linecap="round"/>'
        '<circle cx="24" cy="9.5" r="1.6" fill="#A7F3D0"/>'
        '<defs><linearGradient id="brand_grad" x1="0" y1="0" x2="32" y2="32" gradientUnits="userSpaceOnUse">'
        '<stop stop-color="#0F766E"/><stop offset="1" stop-color="#14B8A6"/>'
        '</linearGradient></defs></svg>'
    ),
    "overview": (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
        'stroke-linecap="round" stroke-linejoin="round">'
        '<rect x="3" y="3" width="7" height="9" rx="1.5"/>'
        '<rect x="14" y="3" width="7" height="5" rx="1.5"/>'
        '<rect x="14" y="12" width="7" height="9" rx="1.5"/>'
        '<rect x="3" y="16" width="7" height="5" rx="1.5"/></svg>'
    ),
    "custody": (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
        'stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M19 7V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-2"/>'
        '<path d="M21 12H16a2 2 0 0 0 0 4h5v-4Z"/></svg>'
    ),
    "dividends": (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
        'stroke-linecap="round" stroke-linejoin="round">'
        '<circle cx="12" cy="12" r="9"/>'
        '<path d="M14.8 9A2.5 2.5 0 0 0 12 7.5h-1a2 2 0 0 0 0 4h2a2 2 0 0 1 0 4h-1a2.5 2.5 0 0 1-2.8-1.5"/>'
        '<path d="M12 6v1.5M12 16.5V18"/></svg>'
    ),
    "risk": (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
        'stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M3 3v18h18"/>'
        '<path d="m7 15 4-4 3 3 6-7"/>'
        '<path d="M17 7h3v3"/></svg>'
    ),
    "deposits": (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
        'stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M3 10h18M5 6l7-3 7 3M4 21h16M6 10v8M10 10v8M14 10v8M18 10v8"/></svg>'
    ),
    "settings": (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
        'stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M12 3v12m0 0-4-4m4 4 4-4"/>'
        '<path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/></svg>'
    ),
    "target": (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
        'stroke-linecap="round" stroke-linejoin="round">'
        '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.5"/></svg>'
    ),
    "shield": (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
        'stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M12 3 5 6v6c0 4.5 3 7.8 7 9 4-1.2 7-4.5 7-9V6l-7-3Z"/>'
        '<path d="m9 12 2 2 4-4"/></svg>'
    ),
    "bars": (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
        'stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M5 20V12M12 20V6M19 20v-9"/></svg>'
    ),
}


def apply_page_style() -> None:
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

        html, body, [class*="css"] {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
        }
        header[data-testid="stHeader"] {
            background: rgba(248, 250, 252, 0.88);
            backdrop-filter: blur(8px);
            -webkit-backdrop-filter: blur(8px);
            border-bottom: 1px solid rgba(15, 23, 42, 0.06);
        }
        .block-container, [data-testid="stMainBlockContainer"] {
            padding-top: 4.35rem !important;
            padding-bottom: 3rem;
            max-width: 1440px;
        }
        @media (max-width: 768px) {
            .block-container, [data-testid="stMainBlockContainer"] {
                padding-top: 4.0rem !important;
            }
            .page-hero {
                flex-direction: column;
                align-items: flex-start;
                gap: 10px;
            }
        }

        /* Sidebar refinada */
        section[data-testid="stSidebar"] {
            border-right: 1px solid rgba(15, 23, 42, 0.08);
        }
        .brand-card {
            display: flex;
            align-items: center;
            gap: 12px;
            padding: 0.45rem 0.2rem 0.9rem 0.2rem;
            border-bottom: 1px solid rgba(15, 23, 42, 0.08);
            margin-bottom: 0.9rem;
        }
        .brand-icon {
            width: 36px;
            height: 36px;
            flex-shrink: 0;
        }
        .brand-title {
            font-size: 1.02rem;
            font-weight: 700;
            letter-spacing: -0.02em;
            line-height: 1.15;
            margin: 0;
        }
        .brand-sub {
            font-size: 0.74rem;
            color: #64748B;
            margin: 2px 0 0 0;
        }
        .sidebar-meta-grid {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 8px;
            margin: 0.5rem 0 1rem 0;
        }
        .sidebar-meta-item {
            background: rgba(15, 118, 110, 0.05);
            border: 1px solid rgba(15, 118, 110, 0.14);
            border-radius: 8px;
            padding: 0.45rem 0.6rem;
        }
        .sidebar-meta-label {
            font-size: 0.66rem;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: #64748B;
            font-weight: 600;
        }
        .sidebar-meta-val {
            font-size: 0.82rem;
            font-weight: 600;
            font-variant-numeric: tabular-nums;
            margin-top: 2px;
        }

        /* Cabeçalho de página moderno */
        .page-hero {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 16px;
            padding-bottom: 1rem;
            margin-bottom: 1.25rem;
            border-bottom: 1px solid rgba(15, 23, 42, 0.09);
        }
        .page-hero-left {
            display: flex;
            align-items: center;
            gap: 14px;
        }
        .page-icon-box {
            width: 44px;
            height: 44px;
            border-radius: 12px;
            background: linear-gradient(135deg, rgba(13, 148, 136, 0.14), rgba(37, 99, 235, 0.09));
            border: 1px solid rgba(13, 148, 136, 0.24);
            color: #0F766E;
            display: flex;
            align-items: center;
            justify-content: center;
            flex-shrink: 0;
        }
        .page-icon-box svg {
            width: 22px;
            height: 22px;
        }
        .page-title {
            font-size: 1.55rem;
            font-weight: 700;
            letter-spacing: -0.025em;
            line-height: 1.2;
            color: #0F172A;
            margin: 0 !important;
            padding: 0 !important;
        }
        .page-subtitle {
            font-size: 0.88rem;
            color: #64748B;
            line-height: 1.35;
            margin: 3px 0 0 0 !important;
            padding: 0 !important;
        }
        .page-badge {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            padding: 0.32rem 0.72rem;
            border-radius: 999px;
            font-size: 0.75rem;
            font-weight: 600;
            color: #0F766E;
            background: rgba(13, 148, 136, 0.10);
            border: 1px solid rgba(13, 148, 136, 0.22);
            white-space: nowrap;
        }
        .page-badge-dot {
            width: 7px;
            height: 7px;
            border-radius: 50%;
            background: #10B981;
            display: inline-block;
        }

        /* Cabeçalho de seção */
        .section-hdr {
            display: flex;
            align-items: center;
            gap: 8px;
            margin: 1.05rem 0 0.55rem 0;
        }
        .section-hdr-icon {
            width: 18px;
            height: 18px;
            color: #0D9488;
            display: inline-flex;
            align-items: center;
            flex-shrink: 0;
        }
        .section-hdr-icon svg {
            width: 18px;
            height: 18px;
        }
        .section-hdr-text {
            font-size: 1.02rem;
            font-weight: 600;
            letter-spacing: -0.015em;
            color: #0F172A;
            line-height: 1.25;
            margin: 0 !important;
            padding: 0 !important;
        }

        /* Barra de fórmula estilo Google Sheets (fx) */
        .fx-bar {
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 10px;
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-left: 3px solid #0D9488;
            border-radius: 10px;
            padding: 0.55rem 0.85rem;
            margin: 0.35rem 0 0.55rem 0;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
        }
        .fx-pill {
            font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
            font-size: 0.78rem;
            font-weight: 700;
            font-style: italic;
            color: #0F766E;
            background: rgba(13, 148, 136, 0.10);
            border: 1px solid rgba(13, 148, 136, 0.24);
            border-radius: 6px;
            padding: 0.14rem 0.45rem;
        }
        .fx-cell-ref {
            font-size: 0.82rem;
            font-weight: 600;
            color: #0F172A;
        }
        .fx-tag {
            font-size: 0.70rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: #475569;
            background: #F1F5F9;
            border-radius: 999px;
            padding: 0.14rem 0.55rem;
        }
        .fx-expr {
            font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
            font-size: 0.84rem;
            color: #0F172A;
            background: #F8FAFC;
            border: 1px solid #E2E8F0;
            border-radius: 6px;
            padding: 0.18rem 0.55rem;
        }

        /* Cards KPI (st.metric): fundo branco nítido, alto contraste e altura uniforme */
        div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] > div,
        div[data-testid="stMetric"] {
            height: 100%;
        }
        div[data-testid="stMetric"] {
            background: #FFFFFF !important;
            border: 1px solid #E2E8F0 !important;
            border-top: 3px solid #0D9488 !important;
            border-radius: 12px;
            padding: 0.9rem 1.05rem;
            min-height: 118px;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
            display: flex;
            flex-direction: column;
            justify-content: flex-start;
        }
        div[data-testid="stMetric"] label[data-testid="stMetricLabel"] {
            font-size: 0.72rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: #475569 !important;
        }
        div[data-testid="stMetric"] label[data-testid="stMetricLabel"] p {
            color: #475569 !important;
            font-size: 0.72rem;
            font-weight: 600;
        }
        div[data-testid="stMetric"] div[data-testid="stMetricValue"] {
            font-size: 1.45rem;
            font-weight: 700;
            letter-spacing: -0.02em;
            color: #0F172A !important;
            font-variant-numeric: tabular-nums;
            margin-top: 2px;
        }
        div[data-testid="stMetric"] div[data-testid="stMetricDelta"] {
            margin-top: 4px;
            font-size: 0.8rem;
            font-weight: 600;
        }

        /* Abas (st.tabs) com visual limpo */
        button[data-baseweb="tab"] {
            font-weight: 600;
            font-size: 0.9rem;
            padding-top: 0.5rem;
            padding-bottom: 0.5rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    render_demo_banner()


def render_page_header(title: str, subtitle: str, icon: str = "overview", badge: str | None = None) -> None:
    svg = SVG_ICONS.get(icon, SVG_ICONS["overview"])
    badge_html = (
        f'<div class="page-badge"><span class="page-badge-dot"></span>{html.escape(badge)}</div>'
        if badge
        else ""
    )
    st.markdown(
        f"""
        <div class="page-hero">
            <div class="page-hero-left">
                <div class="page-icon-box">{svg}</div>
                <div>
                    <div class="page-title">{html.escape(title)}</div>
                    <div class="page-subtitle">{html.escape(subtitle)}</div>
                </div>
            </div>
            {badge_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_section_header(title: str, icon: str = "bars") -> None:
    svg = SVG_ICONS.get(icon, SVG_ICONS["bars"])
    st.markdown(
        f"""
        <div class="section-hdr">
            <span class="section-hdr-icon">{svg}</span>
            <div class="section-hdr-text">{html.escape(title)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_sidebar_brand(meta: dict[str, str] | None = None, cdi_data: str | None = None, usdbrl: float | None = None) -> None:
    with st.sidebar:
        st.markdown(
            f"""
            <div class="brand-card">
                <div class="brand-icon">{SVG_ICONS['brand']}</div>
                <div>
                    <p class="brand-title">Portfolio Studio</p>
                    <p class="brand-sub">SQLite · Yahoo Finance · BCB</p>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if meta is not None:
            yf_dt = (meta.get("ultima_sync_yahoo") or "—")[:10]
            bcb_dt = (meta.get("ultima_sync_bcb") or "—")[:10]
            cdi_lbl = cdi_data or "—"
            fx_lbl = f"R$ {usdbrl:.4f}" if usdbrl else "—"
            st.markdown(
                f"""
                <div class="sidebar-meta-grid">
                    <div class="sidebar-meta-item">
                        <div class="sidebar-meta-label">Cotações</div>
                        <div class="sidebar-meta-val">{html.escape(yf_dt)}</div>
                    </div>
                    <div class="sidebar-meta-item">
                        <div class="sidebar-meta-label">BCB / CDI</div>
                        <div class="sidebar-meta-val">{html.escape(cdi_lbl)}</div>
                    </div>
                    <div class="sidebar-meta-item">
                        <div class="sidebar-meta-label">USDBRL</div>
                        <div class="sidebar-meta-val">{html.escape(fx_lbl)}</div>
                    </div>
                    <div class="sidebar-meta-item">
                        <div class="sidebar-meta-label">Sync BCB</div>
                        <div class="sidebar-meta-val">{html.escape(bcb_dt)}</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        if not is_demo_mode() and _get_streamlit_turso_config() is not None:
            turso_err = st.session_state.get("_turso_error")
            if turso_err:
                st.caption(":material/cloud_off: Turso offline (usando cache local)")
            else:
                st.caption(":material/cloud_done: Nuvem · Turso ativo")
        render_auth_sidebar()


def _get_streamlit_turso_config() -> TursoConfig | None:
    cfg = get_turso_config()
    if cfg is not None:
        return cfg
    try:
        url = str(st.secrets.get("TURSO_DATABASE_URL", "")).strip()
        token = str(st.secrets.get("TURSO_AUTH_TOKEN", "")).strip()
        return get_turso_config(url=url, token=token)
    except Exception:
        return None


def _ensure_market_cache_for_cold_container(repo: PortfolioRepository) -> None:
    """Popula Yahoo Finance e BCB automaticamente se o contêiner estiver com cache vazio após pull."""
    with get_connection(repo.db_path) as conn:
        has_yf = conn.execute("SELECT 1 FROM precos_mercado LIMIT 1").fetchone() is not None
        has_bcb = conn.execute("SELECT 1 FROM indices_bcb LIMIT 1").fetchone() is not None
    if has_yf and has_bcb:
        return
    try:
        from carteira.market import sync_indices_bcb, sync_precos_yahoo

        if not has_yf:
            sync_precos_yahoo(repo, full_refresh=False)
        if not has_bcb:
            sync_indices_bcb(repo, full_refresh=False)
    except Exception:
        pass


def ensure_cloud_synced(repo: PortfolioRepository, force: bool = False) -> bool:
    """Sincroniza dados privados do Turso na entrada da sessão (nunca executa no Modo Demo)."""
    if is_demo_mode():
        return False
    cfg = _get_streamlit_turso_config()
    if cfg is None:
        return False
    if not force and st.session_state.get("_turso_pulled"):
        return False

    try:
        counts = pull_from_turso(repo.db_path, config=cfg)
        st.session_state["_turso_pulled"] = True
        st.session_state.pop("_turso_error", None)
        if sum(counts.values()) > 0:
            _ensure_market_cache_for_cold_container(repo)
            st.cache_data.clear()
            return True
        return False
    except Exception as exc:
        st.session_state["_turso_pulled"] = True
        st.session_state["_turso_error"] = str(exc)
        return False


def push_cloud_if_configured(repo: PortfolioRepository) -> bool:
    """Envia alterações locais ao Turso após mutações em Modo Privado."""
    if is_demo_mode():
        return False
    cfg = _get_streamlit_turso_config()
    if cfg is None:
        return False
    try:
        push_to_turso(repo.db_path, config=cfg)
        st.session_state.pop("_turso_error", None)
        return True
    except Exception as exc:
        st.session_state["_turso_error"] = str(exc)
        st.warning(f"Salvo localmente, mas falhou ao enviar ao Turso: {exc}")
        return False


def _resolve_demo_db_path() -> Path:
    env_demo = os.environ.get("CARTEIRA_DEMO_DB_PATH")
    if env_demo:
        return Path(env_demo)
    try:
        if "CARTEIRA_DEMO_DB_PATH" in st.secrets:
            sec_demo = str(st.secrets["CARTEIRA_DEMO_DB_PATH"]).strip()
            if sec_demo:
                return Path(sec_demo)
    except Exception:
        pass
    return ROOT / "data" / "demo.db"


def _resolve_private_db_path() -> Path:
    env_db = os.environ.get("CARTEIRA_DB_PATH")
    if env_db:
        return Path(env_db)
    try:
        if "CARTEIRA_DB_PATH" in st.secrets:
            sec_db = str(st.secrets["CARTEIRA_DB_PATH"]).strip()
            if sec_db:
                return Path(sec_db)
    except Exception:
        pass
    return DEFAULT_DB_PATH


def is_market_sync_stale(last_sync_iso: str | None, *, now: datetime | None = None) -> bool:
    """Retorna True se a última sincronização de mercado for vazia, inválida ou de um dia anterior (BRT)."""
    if not last_sync_iso or not str(last_sync_iso).strip():
        return True
    txt = str(last_sync_iso).strip()
    if txt.endswith("Z"):
        txt = txt[:-1] + "+00:00"
    try:
        last_dt = datetime.fromisoformat(txt)
    except ValueError:
        return True
    if last_dt.tzinfo is None:
        last_dt = last_dt.replace(tzinfo=timezone.utc)
    now_dt = now if now is not None else datetime.now(MARKET_SYNC_TZ)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=MARKET_SYNC_TZ)
    return last_dt.astimezone(MARKET_SYNC_TZ).date() < now_dt.astimezone(MARKET_SYNC_TZ).date()


def ensure_daily_market_synced(
    repo: PortfolioRepository,
    *,
    now: datetime | None = None,
) -> bool:
    """Executa sync incremental diária de mercado (Yahoo + BCB) na primeira abertura autenticada do dia."""
    if is_demo_mode():
        return False
    if os.environ.get("CARTEIRA_DISABLE_AUTO_MARKET_SYNC", "").strip().lower() in {"1", "true", "yes"}:
        return False
    if st.session_state.get("_market_auto_sync_checked"):
        return False
    st.session_state["_market_auto_sync_checked"] = True

    with get_connection(repo.db_path) as conn:
        has_ativos = conn.execute("SELECT 1 FROM ativos LIMIT 1").fetchone() is not None
        if not has_ativos:
            return False
        has_yf = conn.execute("SELECT 1 FROM precos_mercado LIMIT 1").fetchone() is not None
        has_bcb = conn.execute("SELECT 1 FROM indices_bcb LIMIT 1").fetchone() is not None

    meta = repo.get_metadados()
    need_yf = (not has_yf) or is_market_sync_stale(meta.get("ultima_sync_yahoo"), now=now)
    need_bcb = (not has_bcb) or is_market_sync_stale(meta.get("ultima_sync_bcb"), now=now)
    if not need_yf and not need_bcb:
        return False

    try:
        from carteira.market import sync_indices_bcb, sync_precos_yahoo

        with st.spinner("Atualizando cotações e índices do dia..."):
            if need_yf:
                sync_precos_yahoo(repo, full_refresh=False)
            if need_bcb:
                sync_indices_bcb(repo, full_refresh=False)
        st.cache_data.clear()
        st.session_state.pop("_market_sync_error", None)
        return True
    except Exception as exc:
        st.session_state["_market_sync_error"] = str(exc)
        return False


def get_repo() -> PortfolioRepository:
    if is_demo_mode():
        demo_path = _resolve_demo_db_path()
        if not demo_path.exists() or demo_path.stat().st_size == 0:
            from scripts.gerar_dados_demo import gerar_demo

            gerar_demo(demo_path)
        return PortfolioRepository(demo_path)

    repo = PortfolioRepository(_resolve_private_db_path())
    ensure_cloud_synced(repo)
    ensure_daily_market_synced(repo)
    return repo


def fmt_brl(val: float | None) -> str:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return "—"
    return f"R$ {val:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_num_br(val: float | None) -> str:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return "—"
    return f"{round(float(val)):,}".replace(",", ".")


def fmt_usd(val: float | None) -> str:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return "—"
    return f"US$ {val:,.2f}"


def fmt_pct(val: float | None, signed: bool = False) -> str:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return "—"
    fmt = f"{val * 100:+.2f}%" if signed else f"{val * 100:.2f}%"
    return fmt.replace(".", ",")


def _diverging_rgba_css(
    val: float,
    max_abs: float,
    max_alpha: float = 0.40,
    deadzone: float = 0.015,
) -> str:
    """Gradiente sutil divergente (verde esmeralda para positivo, coral suave para negativo)."""
    if val is None or (isinstance(val, float) and (math.isnan(val) or math.isinf(val))):
        return ""
    if max_abs <= 0:
        return ""
    ratio = min(abs(float(val)) / float(max_abs), 1.0)
    if ratio < deadzone:
        return ""
    alpha = round(0.06 + (ratio ** 0.75) * (max_alpha - 0.06), 3)
    weight = 600 if ratio > 0.55 else 400
    if val > 0:
        return f"background-color: rgba(46, 160, 107, {alpha}); font-weight: {weight};"
    return f"background-color: rgba(224, 90, 82, {alpha}); font-weight: {weight};"


def _positive_tint_css(
    val: float,
    max_val: float,
    rgb: tuple[int, int, int] = (46, 160, 107),
    max_alpha: float = 0.20,
) -> str:
    """Sombreado unidirecional sutil para colunas de magnitude."""
    if val is None or (isinstance(val, float) and (math.isnan(val) or math.isinf(val))) or val <= 0 or max_val <= 0:
        return ""
    ratio = min(float(val) / float(max_val), 1.0)
    alpha = round(0.04 + ratio * (max_alpha - 0.04), 3)
    r, g, b = rgb
    return f"background-color: rgba({r}, {g}, {b}, {alpha});"


def _signal_pill_css(val: object) -> str:
    txt = str(val or "")
    if txt.startswith("▲"):
        return "color: #0F766E; background-color: rgba(16, 185, 129, 0.14); font-weight: 600;"
    if txt.startswith("▼"):
        return "color: #B91C1C; background-color: rgba(239, 68, 68, 0.12); font-weight: 600;"
    if txt == "BESST":
        return "color: #0F766E; font-weight: 600;"
    return ""


def _is_zero_number(val: object) -> bool:
    if val is None or isinstance(val, (bool, np.bool_)):
        return False
    if isinstance(val, (int, float, np.number)):
        fval = float(val)
        return math.isfinite(fval) and abs(fval) < 1e-9
    return False


def _zero_muted_css(val: object) -> str:
    return "color: #94A3B8;" if _is_zero_number(val) else ""


def _wrap_zero_formatter(fmt: Callable | str) -> Callable[[Any], str]:
    def _fn(v: Any) -> str:
        if _is_zero_number(v):
            return "—"
        return fmt(v) if callable(fmt) else fmt.format(v)

    return _fn


def _default_zero_dash(val: Any) -> str:
    if _is_zero_number(val):
        return "—"
    try:
        if pd.isna(val):
            return "—"
    except Exception:
        pass
    if isinstance(val, (int, np.integer)):
        return f"{int(val)}"
    if isinstance(val, (float, np.floating)):
        fval = float(val)
        return f"{int(fval)}" if fval.is_integer() else f"{fval:g}".replace(".", ",")
    return str(val)


def style_financial_table(
    df: pd.DataFrame,
    diverging_cols: dict[str, float | None] | None = None,
    tint_cols: dict[str, tuple[int, int, int]] | None = None,
    signal_cols: list[str] | None = None,
    formatters: dict[str, Callable | str] | None = None,
    blank_zeros: bool = True,
):
    """Aplica gradiente condicional sutil nos extremos e formatação BR preservando ordenação numérica."""
    styler = df.style

    if diverging_cols:
        for col, cap in diverging_cols.items():
            if col not in df.columns:
                continue
            serie = pd.to_numeric(df[col], errors="coerce").dropna()
            if serie.empty:
                continue
            if cap is not None and cap > 0:
                max_abs = float(cap)
            else:
                abs_vals = serie.abs().to_numpy()
                p90 = float(np.percentile(abs_vals, 90)) if len(abs_vals) >= 4 else float(abs_vals.max())
                max_abs = max(p90 * 1.25, float(abs_vals.max()) * 0.6, 1e-6)
            styler = styler.map(lambda v, m=max_abs: _diverging_rgba_css(v, m), subset=[col])

    if tint_cols:
        for col, rgb in tint_cols.items():
            if col not in df.columns:
                continue
            serie = pd.to_numeric(df[col], errors="coerce").dropna()
            max_v = float(serie.max()) if not serie.empty else 0.0
            styler = styler.map(lambda v, m=max_v, c=rgb: _positive_tint_css(v, m, rgb=c), subset=[col])

    if signal_cols:
        for col in signal_cols:
            if col in df.columns:
                styler = styler.map(_signal_pill_css, subset=[col])

    numeric_cols = [
        c for c in df.columns
        if pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c])
    ]
    if blank_zeros and numeric_cols:
        styler = styler.map(_zero_muted_css, subset=numeric_cols)

    final_fmts: dict[str, Callable | str] = {}
    if formatters:
        for k, v in formatters.items():
            if k in df.columns:
                final_fmts[k] = _wrap_zero_formatter(v) if blank_zeros else v
    if blank_zeros:
        for col in numeric_cols:
            if col not in final_fmts:
                final_fmts[col] = _default_zero_dash

    if final_fmts:
        styler = styler.format(final_fmts, na_rep="—")

    return styler


def style_plotly(fig: go.Figure, height: int = 380, legend_top: bool = True) -> go.Figure:
    layout_kwargs = dict(
        height=height,
        margin=dict(l=16, r=16, t=44, b=16),
        hovermode="x unified",
        template="plotly_white",
        font=dict(family="Inter, -apple-system, BlinkMacSystemFont, sans-serif", size=12, color="#334155"),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        hoverlabel=dict(bgcolor="#0F172A", font_color="#F8FAFC", bordercolor="#0F172A"),
    )
    if legend_top:
        layout_kwargs["legend"] = dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1,
            bgcolor="rgba(0,0,0,0)",
        )
    fig.update_layout(**layout_kwargs)
    fig.update_xaxes(showgrid=False, linecolor="#E2E8F0", tickfont=dict(color="#64748B"))
    fig.update_yaxes(gridcolor="rgba(148, 163, 184, 0.18)", zerolinecolor="rgba(148, 163, 184, 0.35)", tickfont=dict(color="#64748B"))
    return fig
