"""Página 4 — Risco, Correlação, Drawdown, Calendário Mensal e Posições Encerradas."""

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

from app.components.theme import (  # noqa: E402
    PALETTE,
    apply_page_style,
    fmt_brl,
    fmt_pct,
    get_repo,
    render_page_header,
    render_section_header,
    render_sidebar_brand,
    style_financial_table,
    style_plotly,
)
from carteira.engine import (  # noqa: E402
    analisar_posicoes_encerradas,
    calcular_metricas_risco,
    calendario_retornos_mensais,
    consolidar_carteira,
)

st.set_page_config(
    page_title="Portfolio Studio — Risco & Encerrados",
    page_icon=":material/monitoring:",
    layout="wide",
)
apply_page_style()

repo = get_repo()
cons = consolidar_carteira(repo)
render_sidebar_brand(
    meta=repo.get_metadados(),
    cdi_data=cons["rf_resumo"].get("cdi_ultima_data"),
    usdbrl=cons["eua_resumo"].get("usdbrl_atual"),
)
ativos_all = repo.get_ativos()["ticker"].tolist()

render_page_header(
    title="Risco, Correlação & Posições Encerradas",
    subtitle="Volatilidade, Índice Sharpe, correlação entre ativos, curvas de drawdown e auditoria de ciclos encerrados.",
    icon="risk",
    badge="Análise quantitativa",
)

c_f1, c_f2 = st.columns([3, 1])
with c_f1:
    excluidos = st.multiselect(
        "Ativos excluídos da análise de risco/correlação (ex.: outliers ou watchlist)",
        options=ativos_all,
        default=[],
    )
with c_f2:
    janela_lbl = st.selectbox("Janela histórica", ["1 ano", "3 anos", "5 anos", "Máx"], index=2)
    janela_map = {"1 ano": 1, "3 anos": 3, "5 anos": 5, "Máx": None}

risco = calcular_metricas_risco(repo, ativos_excluidos=excluidos, anos_janela=janela_map[janela_lbl])

if risco and not risco["resumo"].empty:
    resumo = risco["resumo"]
    st.caption(f"Taxa livre de risco usada no Índice Sharpe (CDI anualizado recente): **{fmt_pct(risco['rf_anual'])}**")

    col_r1, col_r2 = st.columns(2)
    with col_r1:
        render_section_header("Risco × Retorno Anualizado", icon="target")
        fig_sc = px.scatter(
            resumo,
            x=resumo["volatilidade_anual"] * 100.0,
            y=resumo["retorno_anualizado"] * 100.0,
            text="ticker",
            color="sharpe",
            color_continuous_scale="Tealgrn",
            size=resumo["max_drawdown"].abs().clip(lower=0.05) * 100.0,
            labels={"x": "Volatilidade Anual (%)", "y": "Retorno Anualizado (%)", "color": "Sharpe"},
        )
        fig_sc.update_traces(textposition="top center")
        fig_sc.add_hline(y=risco["rf_anual"] * 100.0, line_dash="dot", line_color="#64748B", annotation_text="CDI")
        st.plotly_chart(style_plotly(fig_sc, height=380, legend_top=False), use_container_width=True)

    with col_r2:
        render_section_header("Matriz de Correlação dos Retornos Diários", icon="overview")
        corr = risco["correlacao"].dropna(how="all", axis=0).dropna(how="all", axis=1)
        if not corr.empty:
            fig_corr = px.imshow(
                corr,
                text_auto=".2f",
                color_continuous_scale="RdBu_r",
                zmin=-1,
                zmax=1,
                aspect="auto",
            )
            st.plotly_chart(style_plotly(fig_corr, height=380, legend_top=False), use_container_width=True)

    render_section_header("Indicadores de Risco e Retorno por Ativo", icon="bars")
    disp_r = pd.DataFrame(
        {
            "Ticker": resumo["ticker"],
            "Pregões": resumo["pregoes"],
            "Retorno Anual": resumo["retorno_anualizado"],
            "Volatilidade Anual": resumo["volatilidade_anual"],
            "Sharpe": resumo["sharpe"],
            "Max Drawdown": resumo["max_drawdown"],
            "Drawdown Atual": resumo["drawdown_atual"],
            "Retorno na Janela": resumo["retorno_acumulado_janela"],
        }
    )
    styled_r = style_financial_table(
        disp_r,
        diverging_cols={
            "Retorno Anual": 0.45,
            "Sharpe": 1.2,
            "Max Drawdown": 0.65,
            "Drawdown Atual": 0.45,
            "Retorno na Janela": 1.5,
        },
        formatters={
            "Retorno Anual": lambda v: fmt_pct(v, signed=True),
            "Volatilidade Anual": fmt_pct,
            "Sharpe": lambda v: f"{v:.2f}",
            "Max Drawdown": lambda v: fmt_pct(v, signed=True),
            "Drawdown Atual": lambda v: fmt_pct(v, signed=True),
            "Retorno na Janela": lambda v: fmt_pct(v, signed=True),
        },
    )
    st.dataframe(styled_r, use_container_width=True, hide_index=True)

    col_d1, col_d2 = st.columns(2)
    dd_df = risco["drawdowns"]
    tickers_disp = list(dd_df.columns)

    with col_d1:
        render_section_header("Curva de Drawdown (Queda desde o Topo)", icon="risk")
        sel_dd = st.multiselect(
            "Selecione os ativos para comparar Drawdown",
            options=tickers_disp,
            default=tickers_disp[: min(4, len(tickers_disp))],
        )
        if sel_dd:
            fig_dd = go.Figure()
            for tk in sel_dd:
                fig_dd.add_trace(go.Scatter(x=dd_df.index, y=dd_df[tk] * 100.0, name=tk, mode="lines"))
            fig_dd.update_yaxes(ticksuffix="%")
            st.plotly_chart(style_plotly(fig_dd, height=350), use_container_width=True)

    with col_d2:
        render_section_header("Calendário de Retornos Mensais", icon="bars")
        tk_cal = st.selectbox("Ativo para o calendário mensal", options=tickers_disp, index=0)
        cal = calendario_retornos_mensais(risco["fechamentos"], tk_cal)
        if not cal.empty:
            fig_cal = px.imshow(
                cal * 100.0,
                text_auto=".1f",
                color_continuous_scale="RdYlGn",
                color_continuous_midpoint=0,
                aspect="auto",
                labels={"color": "Retorno (%)"},
            )
            fig_cal.update_yaxes(type="category")
            st.plotly_chart(style_plotly(fig_cal, height=350, legend_top=False), use_container_width=True)
else:
    st.info("Sincronize os preços históricos no Yahoo Finance para habilitar a análise de risco.")

st.divider()

# ---- SEÇÃO 2: POSIÇÕES ENCERRADAS ----
render_section_header("Posições Encerradas — Auditoria de Ciclo Completo", icon="shield")
enc = analisar_posicoes_encerradas(repo)

if not enc["detalhes"]:
    st.info("Nenhuma posição encerrada registrada até o momento.")
else:
    tk_enc = st.selectbox("Selecione o ativo encerrado", options=list(enc["detalhes"].keys()))
    info = enc["detalhes"][tk_enc]
    rs = info["resumo"]

    e1, e2, e3, e4, e5 = st.columns(5)
    e1.metric("Total Comprado", fmt_brl(rs["valor_compras"]))
    e2.metric("Total Vendido", fmt_brl(rs["valor_vendas"]))
    e3.metric("Lucro nas Vendas (líq. taxas)", fmt_brl(rs["lucro_vendas"]), delta=f"Taxas: -{fmt_brl(rs['taxas'])}")
    e4.metric("Proventos Recebidos", fmt_brl(rs["proventos_recebidos"]))
    e5.metric("Resultado Total", fmt_brl(rs["resultado_total"]), delta=fmt_pct(rs["retorno_simples"], signed=True))

    comp_labels = ["Lucro nas Vendas"] + [f"Provento: {k}" for k in info["proventos_por_tipo"].keys()]
    comp_vals = [rs["lucro_vendas"]] + list(info["proventos_por_tipo"].values())
    fig_enc = go.Figure(
        go.Bar(
            x=comp_labels,
            y=comp_vals,
            marker_color=[PALETTE["primary"], PALETTE["positive"], PALETTE["secondary"], PALETTE["accent"]][: len(comp_vals)],
            text=[fmt_brl(v) for v in comp_vals],
            textposition="outside",
        )
    )
    fig_enc.update_layout(title=f"Composição do Resultado Total — {tk_enc} ({info['nome']})")
    fig_enc.update_yaxes(tickprefix="R$ ")
    st.plotly_chart(style_plotly(fig_enc, height=330, legend_top=False), use_container_width=True)

    t_c, t_v = st.columns(2)
    with t_c:
        render_section_header("Compras Registradas", icon="custody")
        c_df = info["compras"]
        if not c_df.empty:
            st.dataframe(
                pd.DataFrame(
                    {
                        "Data": c_df["data"].dt.strftime("%Y-%m-%d"),
                        "Qtd": c_df["quantidade"],
                        "Preço": c_df["preco_unitario"].map(fmt_brl),
                        "Taxa": c_df["taxa"].map(fmt_brl),
                        "Total": (c_df["quantidade"] * c_df["preco_unitario"]).map(fmt_brl),
                    }
                ),
                use_container_width=True,
                hide_index=True,
            )
    with t_v:
        render_section_header("Vendas Registradas", icon="dividends")
        v_df = info["vendas"]
        if not v_df.empty:
            st.dataframe(
                pd.DataFrame(
                    {
                        "Data": v_df["data"].dt.strftime("%Y-%m-%d"),
                        "Qtd": v_df["quantidade"],
                        "Preço": v_df["preco_unitario"].map(fmt_brl),
                        "Taxa": v_df["taxa"].map(fmt_brl),
                        "Total": (v_df["quantidade"] * v_df["preco_unitario"]).map(fmt_brl),
                    }
                ),
                use_container_width=True,
                hide_index=True,
            )
