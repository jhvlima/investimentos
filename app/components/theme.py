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
        @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;600;700&family=IBM+Plex+Sans:wght@400;500;600;700&display=swap');

        html, body, [class*="css"] {
            font-family: 'IBM Plex Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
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

        /* Sidebar refinada (.brand-v3 + .meta-list) */
        section[data-testid="stSidebar"] {
            border-right: 1px solid rgba(15, 23, 42, 0.08);
        }
        .brand-v3 {
            display: flex;
            flex-direction: column;
            gap: 10px;
            padding: 0.25rem 0.1rem 0.9rem 0.1rem;
            border-bottom: 1px solid rgba(15, 23, 42, 0.08);
            margin-bottom: 0.85rem;
        }
        .brand-v3-top {
            display: flex;
            align-items: center;
            justify-content: space-between;
        }
        .brand-v3-mark {
            width: 32px;
            height: 32px;
            border-radius: 8px;
            background: #0F766E;
            color: #FFFFFF;
            display: flex;
            align-items: center;
            justify-content: center;
            flex-shrink: 0;
        }
        .brand-v3-status {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            font-size: 0.75rem;
            font-weight: 600;
            color: #475569;
        }
        .brand-v3-dot {
            width: 7px;
            height: 7px;
            border-radius: 50%;
            background: #10B981;
            display: inline-block;
        }
        .brand-v3-title {
            margin: 0 !important;
            padding: 0 !important;
            font-size: 1.22rem;
            font-weight: 700;
            letter-spacing: -0.03em;
            line-height: 1.1;
            color: #0F172A;
        }
        .brand-v3-title span {
            color: #0F766E;
        }
        .meta-list {
            background: #F8FAFC;
            border: 1px solid #E2E8F0;
            border-radius: 10px;
            overflow: hidden;
            margin: 0.35rem 0 1rem 0;
        }
        .meta-list-row {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
            padding: 7px 11px;
        }
        .meta-list-row + .meta-list-row {
            border-top: 1px solid #E2E8F0;
        }
        .meta-list-label {
            font-size: 0.75rem;
            font-weight: 500;
            color: #475569;
        }
        .meta-list-val {
            font-size: 0.8125rem;
            font-weight: 600;
            color: #0F172A;
            font-variant-numeric: tabular-nums;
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
            color: #475569;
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
            font-family: 'IBM Plex Mono', ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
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
            font-family: 'IBM Plex Mono', ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
            font-size: 0.84rem;
            color: #0F172A;
            background: #F8FAFC;
            border: 1px solid #E2E8F0;
            border-radius: 6px;
            padding: 0.18rem 0.55rem;
        }

        /* Cards KPI (st.metric): estilo .kpi-v2 suave e uniforme */
        div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] > div,
        div[data-testid="stMetric"] {
            height: 100%;
        }
        div[data-testid="stMetric"] {
            background: rgba(13, 148, 136, 0.07) !important;
            border: 1px solid rgba(13, 148, 136, 0.22) !important;
            border-radius: 12px;
            padding: 0.95rem 1.05rem;
            min-height: 112px;
            box-shadow: none !important;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
            gap: 6px;
        }
        div[data-testid="stMetric"] label[data-testid="stMetricLabel"] {
            font-size: 0.76rem;
            font-weight: 600;
            text-transform: none;
            letter-spacing: 0.01em;
            color: #0F766E !important;
        }
        div[data-testid="stMetric"] label[data-testid="stMetricLabel"] p {
            color: #0F766E !important;
            font-size: 0.76rem;
            font-weight: 600;
        }
        div[data-testid="stMetric"] div[data-testid="stMetricValue"] {
            font-size: 1.48rem;
            font-weight: 700;
            letter-spacing: -0.03em;
            color: #0F172A !important;
            font-variant-numeric: tabular-nums;
            line-height: 1.15;
            margin-top: 2px;
        }
        div[data-testid="stMetric"] div[data-testid="stMetricDelta"] {
            margin-top: 4px;
            font-size: 0.75rem;
            font-weight: 600;
            font-variant-numeric: tabular-nums;
            background: rgba(255, 255, 255, 0.80);
            border-radius: 999px;
            padding: 2px 9px;
            width: fit-content;
            max-width: 100%;
            display: inline-flex;
            align-items: center;
            gap: 4px;
        }

        /* Painéis de tabela unificados (.tbl-bar-panel) */
        .tbl-bar-panel {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 14px;
            overflow: hidden;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
            margin: 0.45rem 0 1.25rem 0;
        }
        .tbl-bar-hdr {
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 15px 20px;
            background: rgba(13, 148, 136, 0.06);
            border-bottom: 1px solid #E2E8F0;
            gap: 12px;
            flex-wrap: wrap;
        }
        .tbl-bar-title-wrap {
            display: flex;
            align-items: center;
            gap: 8px;
        }
        .tbl-bar-title-wrap svg {
            width: 17px;
            height: 17px;
            color: #0F766E;
            flex-shrink: 0;
        }
        .tbl-bar-title {
            margin: 0 !important;
            padding: 0 !important;
            font-size: 0.98rem;
            font-weight: 700;
            color: #0F172A;
            letter-spacing: -0.01em;
        }
        .tbl-bar-meta {
            font-size: 0.75rem;
            font-weight: 600;
            color: #0F766E;
            font-variant-numeric: tabular-nums;
            white-space: nowrap;
        }
        .tbl-bar-scroll {
            overflow-x: auto;
        }
        table.tbl-bar {
            width: 100%;
            border-collapse: collapse;
            font-size: 0.85rem;
            font-variant-numeric: tabular-nums;
            margin: 0;
        }
        .tbl-bar thead th {
            text-align: left;
            font-size: 0.75rem;
            font-weight: 600;
            text-transform: none;
            letter-spacing: 0;
            color: #475569;
            background: #FFFFFF;
            padding: 12px 16px 8px 16px;
            border: none;
            border-bottom: 1px solid #E2E8F0;
            white-space: nowrap;
        }
        .tbl-bar thead th.num,
        .tbl-bar tbody td.num {
            text-align: right;
        }
        .tbl-bar tbody td {
            padding: 12px 16px;
            border: none;
            border-bottom: 1px solid #F1F5F9;
            color: #0F172A;
            vertical-align: middle;
            white-space: nowrap;
            background: #FFFFFF;
        }
        .tbl-bar tbody tr:hover td {
            background: #F8FAFC;
        }
        .tbl-bar tbody tr:last-child td {
            border-bottom: none;
        }
        .tbl-bar tbody tr.tbl-bar-total td {
            background: #F8FAFC;
            border-top: 1px solid #CBD5E1;
            border-bottom: none;
            font-weight: 700;
        }
        .tbl-bar .cls-name {
            font-weight: 600;
            color: #0F172A;
        }
        .weight-cell {
            min-width: 120px;
        }
        .weight-wrap {
            display: flex;
            flex-direction: column;
            gap: 5px;
        }
        .weight-pct {
            font-size: 0.78rem;
            font-weight: 600;
            color: #334155;
        }
        .weight-track {
            width: 100%;
            height: 6px;
            background: #F1F5F9;
            border-radius: 999px;
            overflow: hidden;
        }
        .weight-fill {
            height: 100%;
            border-radius: 999px;
        }
        .weight-fill.teal {
            background: #0D9488;
        }
        .asset-stack {
            display: flex;
            flex-direction: column;
            gap: 2px;
        }
        .asset-ticker {
            font-weight: 700;
            color: #0F172A;
            font-size: 0.88rem;
        }
        .asset-sector {
            font-size: 0.75rem;
            color: #475569;
        }
        .pm-stack {
            display: flex;
            flex-direction: column;
            align-items: flex-end;
            gap: 2px;
        }
        .pm-main {
            font-weight: 600;
            color: #0F172A;
        }
        .pm-sub {
            font-size: 0.75rem;
            color: #475569;
        }
        .res-stack {
            display: flex;
            flex-direction: column;
            align-items: flex-end;
            gap: 2px;
        }
        .res-pos {
            font-weight: 700;
            color: #047857;
            font-size: 0.85rem;
        }
        .res-neg {
            font-weight: 700;
            color: #B91C1C;
            font-size: 0.85rem;
        }
        .res-sub {
            font-size: 0.75rem;
            font-weight: 600;
            color: #475569;
        }
        .txt-pos {
            color: #047857;
            font-weight: 600;
        }
        .txt-neg {
            color: #B91C1C;
            font-weight: 600;
        }
        .dd-wrap {
            display: inline-flex;
            align-items: center;
            justify-content: flex-end;
            gap: 8px;
        }
        .dd-track {
            width: 64px;
            height: 6px;
            background: #F1F5F9;
            border-radius: 999px;
            overflow: hidden;
        }
        .dd-fill {
            display: block;
            height: 100%;
            border-radius: 999px;
            background: #DC2626;
            margin-left: auto;
        }

        /* Régua de Preço-Teto Barsi (.ruler-panel) */
        .ruler-panel {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 14px;
            padding: 20px;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
            margin: 0.5rem 0 1.25rem 0;
        }
        .ruler-hdr {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 12px;
            padding-bottom: 12px;
            margin-bottom: 6px;
            border-bottom: 1px solid #E2E8F0;
            flex-wrap: wrap;
        }
        .ruler-hdr-left {
            display: flex;
            align-items: center;
            gap: 8px;
        }
        .ruler-hdr-left svg {
            width: 17px;
            height: 17px;
            color: #0F766E;
            flex-shrink: 0;
        }
        .ruler-title {
            margin: 0 !important;
            padding: 0 !important;
            font-size: 0.98rem;
            font-weight: 700;
            color: #0F172A;
        }
        .ruler-legend {
            display: flex;
            align-items: center;
            gap: 14px;
            font-size: 0.75rem;
            color: #475569;
        }
        .rl-item {
            display: inline-flex;
            align-items: center;
            gap: 5px;
        }
        .rl-dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: #0D9488;
            display: inline-block;
        }
        .rl-line {
            width: 2px;
            height: 12px;
            background: #0F172A;
            display: inline-block;
        }
        .ruler-row {
            display: grid;
            grid-template-columns: minmax(150px, 1fr) minmax(220px, 2.2fr) minmax(130px, 0.9fr) auto;
            align-items: center;
            gap: 20px;
            padding: 14px 6px;
            border-bottom: 1px solid #F1F5F9;
            font-variant-numeric: tabular-nums;
        }
        .ruler-row:last-child {
            border-bottom: none;
        }
        .r-ticker {
            font-size: 0.94rem;
            font-weight: 700;
            color: #0F172A;
            display: inline-flex;
            align-items: center;
            gap: 6px;
        }
        .r-besst {
            font-size: 0.68rem;
            font-weight: 700;
            color: #0F766E;
            background: rgba(13, 148, 136, 0.10);
            border-radius: 999px;
            padding: 1px 7px;
        }
        .r-sub {
            font-size: 0.75rem;
            color: #475569;
            margin-top: 2px;
        }
        .r-track-wrap {
            display: flex;
            flex-direction: column;
            gap: 6px;
        }
        .r-track {
            position: relative;
            height: 8px;
            border-radius: 999px;
            background: linear-gradient(90deg, rgba(13, 148, 136, 0.16) 0%, rgba(13, 148, 136, 0.16) 75%, rgba(220, 38, 38, 0.14) 75%, rgba(220, 38, 38, 0.14) 100%);
        }
        .r-ceiling {
            position: absolute;
            left: 75%;
            top: -5px;
            bottom: -5px;
            width: 2px;
            background: #0F172A;
            border-radius: 1px;
        }
        .r-marker {
            position: absolute;
            top: 50%;
            width: 14px;
            height: 14px;
            border-radius: 50%;
            background: #0D9488;
            border: 2.5px solid #FFFFFF;
            box-shadow: 0 1px 4px rgba(15, 23, 42, 0.25);
            transform: translate(-50%, -50%);
        }
        .r-marker.neg {
            background: #DC2626;
        }
        .r-labels {
            display: flex;
            justify-content: space-between;
            font-size: 0.75rem;
            color: #475569;
        }
        .r-nums {
            text-align: right;
        }
        .r-margin {
            font-size: 0.92rem;
            font-weight: 700;
            color: #047857;
        }
        .r-margin.neg {
            color: #B91C1C;
        }
        .r-pill-buy, .r-pill-wait {
            min-width: 82px;
            justify-content: center;
            display: inline-flex;
            align-items: center;
            padding: 4px 10px;
            border-radius: 999px;
            font-size: 0.75rem;
            font-weight: 700;
        }
        .r-pill-buy {
            background: rgba(13, 148, 136, 0.12);
            color: #0F766E;
        }
        .r-pill-wait {
            background: #F1F5F9;
            color: #475569;
        }
        @media (max-width: 860px) {
            .ruler-row {
                grid-template-columns: 1fr 1fr;
                gap: 10px;
            }
        }

        /* Linha do tempo de aportes (.ap-tl-panel) */
        .ap-tl-panel {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 14px;
            padding: 18px 20px;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
            margin: 0.35rem 0 1rem 0;
        }
        .ap-tl-hdr {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 10px;
            margin-bottom: 12px;
        }
        .ap-tl-title-wrap {
            display: flex;
            align-items: center;
            gap: 8px;
        }
        .ap-tl-title-wrap svg {
            width: 17px;
            height: 17px;
            color: #0F766E;
            flex-shrink: 0;
        }
        .ap-tl-title {
            margin: 0 !important;
            padding: 0 !important;
            font-size: 0.96rem;
            font-weight: 700;
            color: #0F172A;
        }
        .ap-tl-count {
            font-size: 0.75rem;
            font-weight: 600;
            color: #475569;
        }
        .ap-tl-list {
            display: flex;
            flex-direction: column;
            border-left: 2px solid #E2E8F0;
            margin-left: 6px;
            padding-left: 16px;
            max-height: 360px;
            overflow-y: auto;
        }
        .ap-tl-item {
            position: relative;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 12px;
            padding: 10px 0;
            border-bottom: 1px solid #F1F5F9;
            font-variant-numeric: tabular-nums;
        }
        .ap-tl-item:last-child {
            border-bottom: none;
        }
        .ap-tl-item::before {
            content: "";
            position: absolute;
            left: -21px;
            top: 50%;
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: #0D9488;
            border: 2px solid #FFFFFF;
            transform: translateY(-50%);
        }
        .ap-tl-date {
            font-size: 0.86rem;
            font-weight: 600;
            color: #0F172A;
        }
        .ap-tl-sub {
            font-size: 0.75rem;
            color: #475569;
            margin-top: 2px;
        }
        .ap-tl-val {
            font-size: 0.9rem;
            font-weight: 700;
            color: #0F172A;
            white-space: nowrap;
        }
        .ap-tl-foot {
            margin-top: 12px;
            padding: 10px 14px;
            border-radius: 10px;
            background: #F8FAFC;
            border: 1px solid #E2E8F0;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
            font-variant-numeric: tabular-nums;
        }
        .ap-tl-foot-lbl {
            font-size: 0.78rem;
            color: #475569;
            font-weight: 600;
        }
        .ap-tl-foot-val {
            font-size: 0.94rem;
            font-weight: 700;
            color: #0F766E;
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
        status_label = "Demo" if is_demo_mode() else "Privado"
        brand_mark = (
            '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            '<path d="M3 17l6-6 4 4 8-8"></path><path d="M17 7h4v4"></path></svg>'
        )
        brand_html = (
            '<div class="brand-v3">'
            '<div class="brand-v3-top">'
            f'<div class="brand-v3-mark" aria-hidden="true">{brand_mark}</div>'
            f'<span class="brand-v3-status"><span class="brand-v3-dot"></span>{html.escape(status_label)}</span>'
            '</div>'
            '<p class="brand-v3-title">Portfolio <span>Studio</span></p>'
            '</div>'
        )
        st.markdown(brand_html, unsafe_allow_html=True)
        if meta is not None:
            yf_dt = (meta.get("ultima_sync_yahoo") or "—")[:10]
            bcb_dt = (meta.get("ultima_sync_bcb") or "—")[:10]
            cdi_lbl = cdi_data or "—"
            fx_lbl = f"R$ {usdbrl:.4f}".replace(".", ",") if usdbrl else "—"
            rows = [
                ("CDI BCB", cdi_lbl),
                ("USD / BRL", fx_lbl),
                ("Cotações", yf_dt),
                ("Sync BCB", bcb_dt),
            ]
            meta_html = (
                '<div class="meta-list">'
                + "".join(
                    f'<div class="meta-list-row">'
                    f'<span class="meta-list-label">{html.escape(lbl)}</span>'
                    f'<span class="meta-list-val">{html.escape(str(val))}</span>'
                    f'</div>'
                    for lbl, val in rows
                )
                + '</div>'
            )
            st.markdown(meta_html, unsafe_allow_html=True)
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
        font=dict(family="IBM Plex Sans, -apple-system, BlinkMacSystemFont, sans-serif", size=12, color="#334155"),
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


CLASSE_LABELS: dict[str, str] = {
    "ACAO_BR": "Ações B3",
    "ACAO_US": "Ações EUA",
    "RENDA_FIXA": "Renda Fixa",
    "CRIPTO": "Cripto",
}


def fmt_classe(code: object) -> str:
    txt = str(code or "").strip()
    return CLASSE_LABELS.get(txt, txt or "—")


def _safe_float(val: object, default: float = 0.0) -> float:
    try:
        if val is None or pd.isna(val):
            return default
        fval = float(val)
        return fval if math.isfinite(fval) else default
    except Exception:
        return default


def _fmt_signed_brl(val: float) -> str:
    prefix = "+" if val > 0 else ""
    return f"{prefix}{fmt_brl(val)}"


def render_class_summary_table(classes_df: pd.DataFrame) -> None:
    """Renderiza o Resumo Consolidado por Classe com barra de peso integrada (.tbl-bar-panel)."""
    if classes_df is None or classes_df.empty:
        return

    rows_html: list[str] = []
    tot_custo = 0.0
    tot_atual = 0.0
    tot_aberto = 0.0
    tot_geral = 0.0
    n_classes = 0

    for _, row in classes_df.iterrows():
        classe = str(row.get("classe", "—"))
        val_atual = _safe_float(row.get("valor_atual"))
        custo = _safe_float(row.get("custo_aberto"))
        peso = max(0.0, _safe_float(row.get("peso")))
        lucro_ab = _safe_float(row.get("lucro_aberto"))
        lucro_tot = _safe_float(row.get("lucro_total"))
        rent_ab = _safe_float(row.get("rentabilidade_aberta"))
        color = CLASS_COLORS.get(classe, PALETTE["primary"])
        bar_w = min(100.0, peso * 100.0)

        tot_custo += custo
        tot_atual += val_atual
        tot_aberto += lucro_ab
        tot_geral += lucro_tot
        if val_atual > 0:
            n_classes += 1

        res_cls = "res-pos" if lucro_ab >= 0 else "res-neg"
        tot_cls = "txt-pos" if lucro_tot >= 0 else "txt-neg"
        rows_html.append(
            f'<tr>'
            f'<td class="cls-name">{html.escape(classe)}</td>'
            f'<td class="weight-cell"><div class="weight-wrap">'
            f'<span class="weight-pct">{html.escape(fmt_pct(peso))}</span>'
            f'<div class="weight-track"><div class="weight-fill" style="width:{bar_w:.2f}%;background:{color}"></div></div>'
            f'</div></td>'
            f'<td class="num">{html.escape(fmt_brl(custo))}</td>'
            f'<td class="num" style="font-weight:700">{html.escape(fmt_brl(val_atual))}</td>'
            f'<td class="num"><div class="res-stack">'
            f'<span class="{res_cls}">{html.escape(_fmt_signed_brl(lucro_ab))}</span>'
            f'<span class="res-sub">{html.escape(fmt_pct(rent_ab, signed=True))}</span>'
            f'</div></td>'
            f'<td class="num {tot_cls}">{html.escape(_fmt_signed_brl(lucro_tot))}</td>'
            f'</tr>'
        )

    tot_rent = (tot_aberto / tot_custo) if tot_custo > 0 else 0.0
    tot_ab_cls = "res-pos" if tot_aberto >= 0 else "res-neg"
    tot_gen_cls = "txt-pos" if tot_geral >= 0 else "txt-neg"
    rows_html.append(
        f'<tr class="tbl-bar-total">'
        f'<td>TOTAL</td>'
        f'<td>100,00%</td>'
        f'<td class="num">{html.escape(fmt_brl(tot_custo))}</td>'
        f'<td class="num">{html.escape(fmt_brl(tot_atual))}</td>'
        f'<td class="num"><div class="res-stack">'
        f'<span class="{tot_ab_cls}">{html.escape(_fmt_signed_brl(tot_aberto))}</span>'
        f'<span class="res-sub">{html.escape(fmt_pct(tot_rent, signed=True))}</span>'
        f'</div></td>'
        f'<td class="num {tot_gen_cls}">{html.escape(_fmt_signed_brl(tot_geral))}</td>'
        f'</tr>'
    )

    plural = "classe" if n_classes == 1 else "classes"
    table_html = (
        '<section class="tbl-bar-panel">'
        '<div class="tbl-bar-hdr">'
        f'<div class="tbl-bar-title-wrap">{SVG_ICONS["custody"]}'
        '<h2 class="tbl-bar-title">Resumo Consolidado por Classe</h2></div>'
        f'<span class="tbl-bar-meta">{n_classes} {plural} · 100%</span>'
        '</div>'
        '<div class="tbl-bar-scroll"><table class="tbl-bar">'
        '<thead><tr>'
        '<th>Classe</th><th>Peso</th><th class="num">Custo Aberto</th>'
        '<th class="num">Valor Atual</th><th class="num">Resultado Aberto</th>'
        '<th class="num">Lucro Total</th>'
        '</tr></thead>'
        f'<tbody>{"".join(rows_html)}</tbody>'
        '</table></div></section>'
    )
    st.markdown(table_html, unsafe_allow_html=True)


def render_b3_positions_table(vis_df: pd.DataFrame) -> None:
    """Renderiza posições B3 unificadas com barra de peso e PM/Qtd empilhados (.tbl-bar-panel)."""
    if vis_df is None or vis_df.empty:
        return

    df_ord = vis_df.sort_values("valor_atual", ascending=False)
    tot_custo = sum(_safe_float(v) for v in df_ord["custo_atual"])
    tot_atual = sum(_safe_float(v) for v in df_ord["valor_atual"])
    tot_pl = sum(_safe_float(v) for v in df_ord["lucro_nao_realizado"])
    tot_rent = (tot_pl / tot_custo) if tot_custo > 0 else 0.0

    rows_html: list[str] = []
    for _, row in df_ord.iterrows():
        ticker = str(row.get("ticker", "—"))
        setor = str(row.get("setor") or "—")
        status = str(row.get("status") or "")
        qtd = _safe_float(row.get("quantidade"))
        pm = _safe_float(row.get("preco_medio"))
        preco = _safe_float(row.get("cotacao_atual"))
        val_atual = _safe_float(row.get("valor_atual"))
        peso = max(0.0, _safe_float(row.get("peso_carteira")))
        pl = _safe_float(row.get("lucro_nao_realizado"))
        rent = _safe_float(row.get("rentabilidade_preco"))
        bar_w = min(100.0, peso * 100.0)
        bar_style = f"width:{bar_w:.2f}%" if pl >= 0 else f"width:{bar_w:.2f}%;background:#64748B"
        res_cls = "res-pos" if pl >= 0 else "res-neg"
        sub_txt = setor if status in ("", "ABERTA") else f"{setor} · {status.title()}"

        rows_html.append(
            f'<tr>'
            f'<td><div class="asset-stack">'
            f'<span class="asset-ticker">{html.escape(ticker)}</span>'
            f'<span class="asset-sector">{html.escape(sub_txt)}</span>'
            f'</div></td>'
            f'<td class="weight-cell"><div class="weight-wrap">'
            f'<span class="weight-pct">{html.escape(fmt_pct(peso))}</span>'
            f'<div class="weight-track"><div class="weight-fill teal" style="{bar_style}"></div></div>'
            f'</div></td>'
            f'<td class="num"><div class="pm-stack">'
            f'<span class="pm-main">{html.escape(fmt_brl(pm) if pm > 0 else "—")}</span>'
            f'<span class="pm-sub">{html.escape(f"{qtd:,.0f} un".replace(",", ".") if qtd > 0 else "—")}</span>'
            f'</div></td>'
            f'<td class="num">{html.escape(fmt_brl(preco) if preco > 0 else "—")}</td>'
            f'<td class="num" style="font-weight:700">{html.escape(fmt_brl(val_atual) if val_atual > 0 else "—")}</td>'
            f'<td class="num"><div class="res-stack">'
            f'<span class="{res_cls}">{html.escape(_fmt_signed_brl(pl) if abs(pl) >= 1e-9 else "—")}</span>'
            f'<span class="res-sub">{html.escape(fmt_pct(rent, signed=True) if abs(rent) >= 1e-9 else "—")}</span>'
            f'</div></td>'
            f'</tr>'
        )

    tot_res_cls = "res-pos" if tot_pl >= 0 else "res-neg"
    rows_html.append(
        f'<tr class="tbl-bar-total">'
        f'<td>TOTAL</td><td>100,00%</td><td class="num">—</td><td class="num">—</td>'
        f'<td class="num">{html.escape(fmt_brl(tot_atual))}</td>'
        f'<td class="num"><div class="res-stack">'
        f'<span class="{tot_res_cls}">{html.escape(_fmt_signed_brl(tot_pl))}</span>'
        f'<span class="res-sub">{html.escape(fmt_pct(tot_rent, signed=True))}</span>'
        f'</div></td></tr>'
    )

    n_rows = len(df_ord)
    lbl = "ativo" if n_rows == 1 else "ativos"
    table_html = (
        '<section class="tbl-bar-panel">'
        '<div class="tbl-bar-hdr">'
        f'<div class="tbl-bar-title-wrap">{SVG_ICONS["bars"]}'
        '<h2 class="tbl-bar-title">Posições — Ações B3</h2></div>'
        f'<span class="tbl-bar-meta">{n_rows} {lbl} · {html.escape(fmt_brl(tot_atual))}</span>'
        '</div>'
        '<div class="tbl-bar-scroll"><table class="tbl-bar">'
        '<thead><tr>'
        '<th>Ativo</th><th>Peso B3</th><th class="num">PM · Qtd</th>'
        '<th class="num">Preço Atual</th><th class="num">Valor Atual</th><th class="num">Resultado</th>'
        '</tr></thead>'
        f'<tbody>{"".join(rows_html)}</tbody>'
        '</table></div></section>'
    )
    st.markdown(table_html, unsafe_allow_html=True)


def render_barsi_ruler(barsi_df: pd.DataFrame, yield_pct: float, anos_dpa: int) -> None:
    """Renderiza a Régua de Preço-Teto do Método Barsi (.ruler-panel)."""
    if barsi_df is None or barsi_df.empty:
        return

    df_ord = barsi_df.sort_values("margem_seguranca", ascending=False)
    rows_html: list[str] = []
    for _, row in df_ord.iterrows():
        ticker = str(row.get("ticker", "—"))
        is_besst = bool(row.get("besst", False))
        dpa = _safe_float(row.get("dpa_mercado_5a"))
        dy_12m = _safe_float(row.get("dy_12m_mercado"))
        atual = _safe_float(row.get("cotacao_atual"))
        teto = _safe_float(row.get("preco_teto"))
        margem = _safe_float(row.get("margem_seguranca"))
        abaixo = bool(row.get("abaixo_teto", margem >= 0))

        ratio = (atual / teto) if teto > 0 else 1.0
        left_pct = min(96.0, max(4.0, ratio * 75.0))
        marker_cls = "r-marker" if abaixo else "r-marker neg"
        margin_cls = "r-margin" if abaixo else "r-margin neg"
        pill_cls = "r-pill-buy" if abaixo else "r-pill-wait"
        pill_lbl = "Comprar" if abaixo else "Aguardar"
        if not abaixo:
            status_txt = "Acima do teto"
        elif margem < 0.10:
            status_txt = "Perto do teto"
        else:
            status_txt = "Abaixo do teto"

        besst_tag = '<span class="r-besst">BESST</span>' if is_besst else ""
        rows_html.append(
            f'<div class="ruler-row">'
            f'<div><div class="r-ticker">{html.escape(ticker)}{besst_tag}</div>'
            f'<div class="r-sub">DPA {html.escape(fmt_brl(dpa))} · DY 12m {html.escape(fmt_pct(dy_12m))}</div></div>'
            f'<div class="r-track-wrap">'
            f'<div class="r-track"><div class="r-ceiling" aria-hidden="true"></div>'
            f'<div class="{marker_cls}" style="left:{left_pct:.1f}%" aria-hidden="true"></div></div>'
            f'<div class="r-labels"><span>Atual {html.escape(fmt_brl(atual))}</span>'
            f'<span>Teto {html.escape(fmt_brl(teto))}</span></div></div>'
            f'<div class="r-nums"><div class="{margin_cls}">{html.escape(fmt_pct(margem, signed=True))}</div>'
            f'<div class="r-sub">{html.escape(status_txt)}</div></div>'
            f'<span class="{pill_cls}">{pill_lbl}</span>'
            f'</div>'
        )

    title_txt = f"Método Barsi — Régua de Preço-Teto (DY {yield_pct:.1f}% · DPA {anos_dpa}a)"
    panel_html = (
        '<section class="ruler-panel">'
        '<div class="ruler-hdr">'
        f'<div class="ruler-hdr-left">{SVG_ICONS["target"]}'
        f'<h2 class="ruler-title">{html.escape(title_txt)}</h2></div>'
        '<div class="ruler-legend">'
        '<span class="rl-item"><span class="rl-dot"></span>Atual</span>'
        '<span class="rl-item"><span class="rl-line"></span>Teto</span>'
        '</div></div>'
        f'<div>{"".join(rows_html)}</div>'
        '</section>'
    )
    st.markdown(panel_html, unsafe_allow_html=True)


def render_risk_metrics_table(resumo_df: pd.DataFrame, janela_lbl: str) -> None:
    """Renderiza Métricas de Risco × Retorno com barra proporcional de drawdown (.tbl-bar-panel)."""
    if resumo_df is None or resumo_df.empty:
        return

    df_ord = resumo_df.sort_values("sharpe", ascending=False)
    max_dd_abs = max((abs(_safe_float(v)) for v in df_ord["max_drawdown"]), default=0.30)
    scale_dd = max(max_dd_abs, 0.25)

    rows_html: list[str] = []
    for _, row in df_ord.iterrows():
        ticker = str(row.get("ticker", "—"))
        pregoes = int(_safe_float(row.get("pregoes")))
        ret = _safe_float(row.get("retorno_anualizado"))
        vol = _safe_float(row.get("volatilidade_anual"))
        sharpe = _safe_float(row.get("sharpe"))
        max_dd = _safe_float(row.get("max_drawdown"))
        dd_atual = _safe_float(row.get("drawdown_atual"))
        dd_w = min(100.0, (abs(max_dd) / scale_dd) * 100.0)

        ret_cls = "txt-pos" if ret > 0 else ("txt-neg" if ret < 0 else "")
        sh_cls = "txt-pos" if sharpe >= 0.2 else ("txt-neg" if sharpe < 0 else "")
        dd_cur_cls = "txt-neg" if dd_atual < -0.005 else ""
        rows_html.append(
            f'<tr>'
            f'<td><div class="asset-stack"><span class="asset-ticker">{html.escape(ticker)}</span>'
            f'<span class="asset-sector">{pregoes} pregões</span></div></td>'
            f'<td class="num {ret_cls}">{html.escape(fmt_pct(ret, signed=True))}</td>'
            f'<td class="num">{html.escape(fmt_pct(vol))}</td>'
            f'<td class="num {sh_cls}">{html.escape(f"{sharpe:.2f}".replace(".", ","))}</td>'
            f'<td class="num"><span class="dd-wrap">'
            f'<span class="dd-track"><span class="dd-fill" style="width:{dd_w:.1f}%"></span></span>'
            f'<span class="txt-neg">{html.escape(fmt_pct(max_dd, signed=True))}</span>'
            f'</span></td>'
            f'<td class="num {dd_cur_cls}">{html.escape(fmt_pct(dd_atual, signed=True))}</td>'
            f'</tr>'
        )

    table_html = (
        '<section class="tbl-bar-panel">'
        '<div class="tbl-bar-hdr">'
        f'<div class="tbl-bar-title-wrap">{SVG_ICONS["bars"]}'
        '<h2 class="tbl-bar-title">Métricas de Risco × Retorno</h2></div>'
        f'<span class="tbl-bar-meta">Janela: {html.escape(janela_lbl)}</span>'
        '</div>'
        '<div class="tbl-bar-scroll"><table class="tbl-bar">'
        '<thead><tr>'
        '<th>Ticker</th><th class="num">Retorno Anual</th><th class="num">Volatilidade</th>'
        '<th class="num">Sharpe</th><th class="num">Max Drawdown</th><th class="num">Drawdown Atual</th>'
        '</tr></thead>'
        f'<tbody>{"".join(rows_html)}</tbody>'
        '</table></div></section>'
    )
    st.markdown(table_html, unsafe_allow_html=True)


def render_closed_positions_table(detalhes: dict) -> None:
    """Renderiza resumo consolidado de Posições Encerradas (.tbl-bar-panel) com linha de total."""
    if not detalhes:
        return

    rows_html: list[str] = []
    tot_inv = 0.0
    tot_rec = 0.0
    tot_res = 0.0

    for ticker, info in detalhes.items():
        rs = info.get("resumo", {})
        inv = _safe_float(rs.get("valor_compras"))
        vendas = _safe_float(rs.get("valor_vendas"))
        proventos = _safe_float(rs.get("proventos_recebidos"))
        rec = vendas + proventos
        res_tot = _safe_float(rs.get("resultado_total"))
        rent = _safe_float(rs.get("retorno_simples"))
        tot_inv += inv
        tot_rec += rec
        tot_res += res_tot

        datas: list[pd.Timestamp] = []
        for k in ("compras", "vendas"):
            df_k = info.get(k)
            if df_k is not None and not df_k.empty and "data" in df_k.columns:
                datas.extend(pd.to_datetime(df_k["data"], errors="coerce").dropna().tolist())
        if datas:
            y_min, y_max = min(datas).year, max(datas).year
            periodo = f"{y_min}" if y_min == y_max else f"{y_min}–{y_max}"
        else:
            periodo = "—"

        res_cls = "txt-pos" if res_tot >= 0 else "txt-neg"
        rows_html.append(
            f'<tr>'
            f'<td><strong>{html.escape(str(ticker))}</strong></td>'
            f'<td>{html.escape(periodo)}</td>'
            f'<td class="num">{html.escape(fmt_brl(inv))}</td>'
            f'<td class="num">{html.escape(fmt_brl(rec))}</td>'
            f'<td class="num {res_cls}">{html.escape(_fmt_signed_brl(res_tot))}</td>'
            f'<td class="num {res_cls}">{html.escape(fmt_pct(rent, signed=True))}</td>'
            f'</tr>'
        )

    tot_rent = (tot_res / tot_inv) if tot_inv > 0 else 0.0
    tot_cls = "txt-pos" if tot_res >= 0 else "txt-neg"
    rows_html.append(
        f'<tr class="tbl-bar-total">'
        f'<td>TOTAL</td><td>—</td>'
        f'<td class="num">{html.escape(fmt_brl(tot_inv))}</td>'
        f'<td class="num">{html.escape(fmt_brl(tot_rec))}</td>'
        f'<td class="num {tot_cls}">{html.escape(_fmt_signed_brl(tot_res))}</td>'
        f'<td class="num {tot_cls}">{html.escape(fmt_pct(tot_rent, signed=True))}</td>'
        f'</tr>'
    )

    n = len(detalhes)
    lbl = "ciclo encerrado" if n == 1 else "ciclos encerrados"
    table_html = (
        '<section class="tbl-bar-panel">'
        '<div class="tbl-bar-hdr">'
        f'<div class="tbl-bar-title-wrap">{SVG_ICONS["shield"]}'
        '<h2 class="tbl-bar-title">Posições Encerradas (Ciclos Auditados)</h2></div>'
        f'<span class="tbl-bar-meta">{n} {lbl}</span>'
        '</div>'
        '<div class="tbl-bar-scroll"><table class="tbl-bar">'
        '<thead><tr>'
        '<th>Ticker</th><th>Período</th><th class="num">Investido</th>'
        '<th class="num">Recebido</th><th class="num">Lucro Realizado</th><th class="num">Rentab.</th>'
        '</tr></thead>'
        f'<tbody>{"".join(rows_html)}</tbody>'
        '</table></div></section>'
    )
    st.markdown(table_html, unsafe_allow_html=True)


def render_aportes_timeline(ap_df: pd.DataFrame, filtro_corr: str = "Todas") -> None:
    """Renderiza o Histórico de Aportes em linha do tempo cronológica (.ap-tl-panel)."""
    if ap_df is None or ap_df.empty:
        return

    df_ord = ap_df.sort_values("data", ascending=False)
    items_html: list[str] = []
    total_brl = 0.0
    for _, row in df_ord.iterrows():
        dt_raw = pd.to_datetime(row.get("data"), errors="coerce")
        dt_lbl = dt_raw.strftime("%d/%m/%Y") if pd.notna(dt_raw) else "—"
        corretora = str(row.get("corretora") or "—")
        classe = fmt_classe(row.get("classe"))
        val_brl = _safe_float(row.get("valor_brl"))
        val_usd = _safe_float(row.get("valor_usd"))
        total_brl += val_brl
        sub_parts = [corretora, classe]
        if val_usd > 0:
            sub_parts.append(fmt_usd(val_usd))
        items_html.append(
            f'<div class="ap-tl-item">'
            f'<div><div class="ap-tl-date">{html.escape(dt_lbl)}</div>'
            f'<div class="ap-tl-sub">{html.escape(" · ".join(sub_parts))}</div></div>'
            f'<span class="ap-tl-val">{html.escape(fmt_brl(val_brl))}</span>'
            f'</div>'
        )

    n = len(df_ord)
    media = (total_brl / n) if n > 0 else 0.0
    lbl = "transferência" if n == 1 else "transferências"
    title = "Histórico de Aportes" if filtro_corr == "Todas" else f"Histórico de Aportes — {filtro_corr}"
    panel_html = (
        '<div class="ap-tl-panel">'
        '<div class="ap-tl-hdr">'
        f'<div class="ap-tl-title-wrap">{SVG_ICONS["deposits"]}'
        f'<h2 class="ap-tl-title">{html.escape(title)}</h2></div>'
        f'<span class="ap-tl-count">{n} {lbl}</span>'
        '</div>'
        f'<div class="ap-tl-list">{"".join(items_html)}</div>'
        '<div class="ap-tl-foot">'
        f'<span class="ap-tl-foot-lbl">Total · Média {html.escape(fmt_brl(media))}</span>'
        f'<span class="ap-tl-foot-val">{html.escape(fmt_brl(total_brl))}</span>'
        '</div></div>'
    )
    st.markdown(panel_html, unsafe_allow_html=True)
