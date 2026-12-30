"""Página 3 — Proventos Recebidos e Método Barsi Corrigido."""

from __future__ import annotations

from pathlib import Path
import sys

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.components.auth import is_demo_mode  # noqa: E402
from app.components.inline_entry import render_inline_proventos_table  # noqa: E402
from app.components.theme import (  # noqa: E402
    PALETTE,
    apply_page_style,
    fmt_brl,
    fmt_pct,
    get_repo,
    render_barsi_ruler,
    render_page_header,
    render_section_header,
    render_sidebar_brand,
    style_financial_table,
    style_plotly,
)
from carteira.engine import analisar_proventos, calcular_barsi, consolidar_carteira  # noqa: E402

st.set_page_config(
    page_title="Portfolio Studio — Proventos & Barsi",
    page_icon=":material/payments:",
    layout="wide",
)
apply_page_style()

repo = get_repo()
prov = analisar_proventos(repo)
cons = consolidar_carteira(repo)
render_sidebar_brand(
    meta=repo.get_metadados(),
    cdi_data=cons["rf_resumo"].get("cdi_ultima_data"),
    usdbrl=cons["eua_resumo"].get("usdbrl_atual"),
)

render_page_header(
    title="Proventos & Método Barsi",
    subtitle="Renda passiva deduplicada por tipo, Yield on Cost e preço-teto baseado no DPA médio de mercado.",
    icon="dividends",
    badge="DPA de mercado · 5 anos",
)

# ---- SEÇÃO 1: PROVENTOS ----
render_section_header("1. Renda Passiva Recebida", icon="dividends")
anual = prov["anual"]
melhor_ano_val = float(anual["TOTAL"].max()) if not anual.empty else 0.0
melhor_ano_lbl = int(anual.loc[anual["TOTAL"].idxmax(), "ano"]) if not anual.empty else "—"

k1, k2, k3, k4 = st.columns(4)
k1.metric("Total Acumulado", fmt_brl(prov["total_geral"]))
k2.metric("Últimos 12 Meses", fmt_brl(prov["total_12m"]))
k3.metric("Média Mensal (12m)", fmt_brl(prov["media_mensal_12m"]))
k4.metric("Melhor Ano", fmt_brl(melhor_ano_val), delta=f"Ano: {melhor_ano_lbl}")

col_p1, col_p2 = st.columns(2)

with col_p1:
    render_section_header("Proventos por Ano (Dividendo vs. JCP vs. Rendimento)", icon="bars")
    if not anual.empty:
        fig_an = go.Figure()
        for tipo, cor, label in [
            ("DIVIDENDO", PALETTE["primary"], "Dividendo"),
            ("JCP", PALETTE["secondary"], "JCP"),
            ("RENDIMENTO", PALETTE["accent"], "Rendimento"),
            ("LEILAO_FRACAO", PALETTE["muted"], "Leilão Fração"),
        ]:
            if tipo in anual.columns and anual[tipo].sum() > 0:
                fig_an.add_trace(
                    go.Bar(x=anual["ano"].astype(str), y=anual[tipo], name=label, marker_color=cor)
                )
        fig_an.update_layout(barmode="stack")
        fig_an.update_yaxes(tickprefix="R$ ")
        st.plotly_chart(style_plotly(fig_an, height=350), width="stretch")

with col_p2:
    render_section_header("Evolução Acumulada de Proventos", icon="risk")
    acum = prov["acumulado"]
    if not acum.empty:
        fig_ac = go.Figure()
        fig_ac.add_trace(
            go.Scatter(
                x=acum["data"],
                y=acum["acumulado"],
                mode="lines",
                fill="tozeroy",
                fillcolor="rgba(16, 185, 129, 0.14)",
                name="Acumulado",
                line=dict(color=PALETTE["positive"], width=2.2),
            )
        )
        fig_ac.update_yaxes(tickprefix="R$ ")
        st.plotly_chart(style_plotly(fig_ac, height=350), width="stretch")

# Gráfico mensal interativo
mensal = prov["mensal"]
if not mensal.empty:
    render_section_header("Histórico Mensal de Proventos", icon="bars")
    agrupar_por = st.radio("Agrupar barras mensais por", ["Ativo (Ticker)", "Tipo de Provento"], horizontal=True)
    col_cor = "ticker" if agrupar_por.startswith("Ativo") else "tipo"
    m_grp = mensal.groupby(["ano_mes", col_cor], as_index=False)["valor_total"].sum()
    fig_m = px.bar(m_grp, x="ano_mes", y="valor_total", color=col_cor, labels={"ano_mes": "Mês", "valor_total": "R$"})
    fig_m.update_yaxes(tickprefix="R$ ")
    st.plotly_chart(style_plotly(fig_m, height=330), width="stretch")

# Tabela por ativo + YoC com gradiente sutil
por_ativo = prov["por_ativo"]
if not por_ativo.empty:
    render_section_header("Proventos e Yield on Cost (YoC) por Ativo", icon="custody")
    disp_pa = pd.DataFrame(
        {
            "Ticker": por_ativo["ticker"],
            "Empresa": por_ativo["nome"],
            "Status": por_ativo["status"],
            "Dividendos": por_ativo["DIVIDENDO"],
            "JCP": por_ativo["JCP"],
            "Rendimentos": por_ativo["RENDIMENTO"],
            "Leilão Fração": por_ativo["LEILAO_FRACAO"],
            "Total": por_ativo["total"],
            "Últimos 12m": por_ativo["proventos_12m"],
            "YoC 12m": por_ativo["yoc_12m"],
            "YoC Total": por_ativo["yoc_total"],
        }
    )
    styled_pa = style_financial_table(
        disp_pa,
        tint_cols={
            "Total": (46, 160, 107),
            "Últimos 12m": (46, 160, 107),
            "YoC 12m": (13, 148, 136),
            "YoC Total": (13, 148, 136),
        },
        formatters={
            "Dividendos": fmt_brl,
            "JCP": fmt_brl,
            "Rendimentos": fmt_brl,
            "Leilão Fração": fmt_brl,
            "Total": fmt_brl,
            "Últimos 12m": fmt_brl,
            "YoC 12m": fmt_pct,
            "YoC Total": fmt_pct,
        },
    )
    st.dataframe(styled_pa, width="stretch", hide_index=True)

if not is_demo_mode():
    render_inline_proventos_table(repo, key="inline_proventos")

st.divider()

# ---- SEÇÃO 2: MÉTODO BARSI CORRIGIDO ----
render_section_header("2. Método Barsi — Preço-Teto com DPA de Mercado", icon="target")
st.caption(
    "O DPA médio utiliza dividendos de mercado do Yahoo Finance na janela selecionada, evitando distorções em ativos comprados recentemente."
)

c_ctrl1, c_ctrl2, c_ctrl3, c_ctrl4 = st.columns([2, 1, 1, 1])
with c_ctrl1:
    yield_pct = st.slider("Dividend Yield mínimo desejado (%)", min_value=4.0, max_value=12.0, value=6.0, step=0.5)
with c_ctrl2:
    anos_dpa = st.selectbox("Janela do DPA", options=[3, 5, 7], index=1)
with c_ctrl3:
    so_besst = st.checkbox("Somente BESST", value=False)
with c_ctrl4:
    ocultar_enc = st.checkbox("Ocultar encerradas", value=True)

barsi = calcular_barsi(repo, yield_alvo=yield_pct / 100.0, anos=anos_dpa)
if not barsi.empty:
    b_vis = barsi.copy()
    if so_besst:
        b_vis = b_vis[b_vis["besst"]]
    if ocultar_enc:
        b_vis = b_vis[b_vis["status"] != "ENCERRADA"]

    if not b_vis.empty:
        render_barsi_ruler(b_vis, yield_pct=yield_pct, anos_dpa=anos_dpa)

        b_ord = b_vis.sort_values("margem_seguranca", ascending=True)
        cores = ["rgba(16, 185, 129, 0.82)" if m >= 0 else "rgba(239, 68, 68, 0.78)" for m in b_ord["margem_seguranca"]]
        fig_barsi = go.Figure()
        fig_barsi.add_trace(
            go.Bar(
                y=b_ord["ticker"],
                x=b_ord["margem_seguranca"] * 100.0,
                orientation="h",
                marker_color=cores,
                text=[f"{v * 100:+.1f}%" for v in b_ord["margem_seguranca"]],
                textposition="outside",
                hovertemplate="<b>%{y}</b><br>Margem de Segurança: %{x:.1f}%<extra></extra>",
            )
        )
        fig_barsi.add_vline(x=0, line_color="#334155", line_width=1.4)
        fig_barsi.update_layout(
            title=f"Margem de Segurança (%) — Preço-Teto para {yield_pct:.1f}% a.a. (DPA {anos_dpa} anos)",
            xaxis_title="Margem de Segurança (%)",
        )
        st.plotly_chart(style_plotly(fig_barsi, height=max(310, 42 * len(b_ord)), legend_top=False), width="stretch")

        with st.expander("Tabela detalhada (DPA Pessoal vs. Mercado)", icon=":material/table_view:"):
            col_dpa_m = f"DPA Mercado ({anos_dpa}a)"
            col_dpa_p = f"DPA Pessoal ({anos_dpa}a)"
            col_teto = f"Preço-Teto ({yield_pct:.1f}%)"
            disp_b = pd.DataFrame(
                {
                    "Ticker": b_vis["ticker"],
                    "Empresa": b_vis["nome"],
                    "Setor": b_vis["setor"],
                    "BESST": b_vis["besst"].map(lambda x: "BESST" if x else "—"),
                    "Status": b_vis["status"],
                    col_dpa_m: b_vis["dpa_mercado_5a"],
                    col_dpa_p: b_vis["dpa_pessoal_5a"],
                    col_teto: b_vis["preco_teto"],
                    "Cotação Atual": b_vis["cotacao_atual"],
                    "Margem": b_vis["margem_seguranca"],
                    "DY 12m Mercado": b_vis["dy_12m_mercado"],
                    "Sinal": b_vis["abaixo_teto"].map(lambda ok: "▲ Abaixo do teto" if ok else "▼ Acima do teto"),
                }
            )
            styled_b = style_financial_table(
                disp_b,
                diverging_cols={"Margem": 0.65},
                tint_cols={"DY 12m Mercado": (46, 160, 107)},
                signal_cols=["BESST", "Sinal"],
                formatters={
                    col_dpa_m: fmt_brl,
                    col_dpa_p: fmt_brl,
                    col_teto: fmt_brl,
                    "Cotação Atual": fmt_brl,
                    "Margem": lambda v: fmt_pct(v, signed=True),
                    "DY 12m Mercado": fmt_pct,
                },
            )
            st.dataframe(styled_b, width="stretch", hide_index=True)
    else:
        st.info("Nenhum ativo corresponde aos filtros selecionados.")
