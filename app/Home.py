"""Página 1 — Visão Geral Consolidada da Carteira de Investimentos."""

from __future__ import annotations

from pathlib import Path
import sys

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.components.auth import is_demo_mode  # noqa: E402
from app.components.theme import (  # noqa: E402
    CLASS_COLORS,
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
from carteira.db import PortfolioRepository  # noqa: E402
from carteira.engine import (  # noqa: E402
    analisar_proventos,
    consolidar_carteira,
    construir_serie_patrimonial,
)

st.set_page_config(
    page_title="Portfolio Studio — Visão Geral",
    page_icon=":material/dashboard:",
    layout="wide",
)
apply_page_style()


@st.cache_data(ttl=120)
def load_overview_data(db_path: str):
    repo = PortfolioRepository(Path(db_path))
    cons = consolidar_carteira(repo)
    serie, bench = construir_serie_patrimonial(repo)
    prov = analisar_proventos(repo)
    meta = repo.get_metadados()
    return cons, serie, bench, prov, meta


active_repo = get_repo()
cons, serie, bench, prov, meta = load_overview_data(str(active_repo.db_path))
tot = cons["totais"]
classes = cons["classes"]

render_sidebar_brand(
    meta=meta,
    cdi_data=cons["rf_resumo"].get("cdi_ultima_data"),
    usdbrl=cons["eua_resumo"].get("usdbrl_atual"),
)
with st.sidebar:
    if st.button("Recarregar dados", icon=":material/refresh:", width="stretch"):
        st.session_state["_turso_pulled"] = False
        st.cache_data.clear()
        st.rerun()

render_page_header(
    title="Visão Geral Consolidada",
    subtitle="Patrimônio multi-classe (Ações B3, Renda Fixa pós-IR, Ações EUA em BRL e Cripto) com alocação normalizada em 100%.",
    icon="overview",
    badge="Modo Demo · Fictício" if is_demo_mode() else "4 classes consolidadas",
)

if (
    not is_demo_mode()
    and cons["b3"].empty
    and cons["eua"].empty
    and cons["rf"].empty
    and cons["cripto"].empty
):
    st.info(
        "Banco local inicializado e vazio. Importe sua planilha/extrato em **Lançamentos e Importação** "
        "ou carregue uma carteira fictícia para explorar todas as visualizações agora.",
        icon=":material/info:",
    )
    if st.button("Carregar dados de demonstração", icon=":material/play_arrow:", type="primary"):
        from scripts.gerar_dados_demo import gerar_demo

        gerar_demo(active_repo.db_path)
        st.cache_data.clear()
        st.rerun()

# KPIs principais
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Patrimônio Investido", fmt_brl(tot["patrimonio_total"]), help="Soma das 4 classes (RF líquida de IR estimado).")
c2.metric("Patrimônio + Caixa", fmt_brl(tot["patrimonio_com_caixa"]), help="Inclui saldo em conta corretora B3 e caixa USD.")
c3.metric(
    "Resultado Total Geral",
    fmt_brl(tot["lucro_geral"]),
    delta=f"Realizado + Prov.: {fmt_brl(tot['lucro_realizado_total'] + tot['proventos_totais'])}",
)
c4.metric(
    "Proventos (12m)",
    fmt_brl(prov["total_12m"]),
    delta=f"Média: {fmt_brl(prov['media_mensal_12m'])}/mês",
)
c5.metric(
    "XIRR Anualizado",
    fmt_pct(tot["xirr"]) if tot["xirr"] is not None else "—",
    help="Taxa Interna de Retorno anualizada considerando todos os fluxos de caixa reais.",
)

st.divider()

# Filtro de janela temporal
janela_op = st.radio(
    "Janela dos gráficos temporais",
    options=["6M", "1A", "2A", "Máx"],
    index=2,
    horizontal=True,
)


def _filtrar_janela(df: pd.DataFrame, opt: str) -> pd.DataFrame:
    if df.empty or opt == "Máx":
        return df
    dt_max = df["data"].max()
    offset = {"6M": pd.DateOffset(months=6), "1A": pd.DateOffset(years=1), "2A": pd.DateOffset(years=2)}[opt]
    return df[df["data"] >= dt_max - offset].copy()


col_ev, col_bench = st.columns(2)

with col_ev:
    render_section_header("Evolução Patrimonial por Classe", icon="bars")
    if not serie.empty:
        s_filt = _filtrar_janela(serie, janela_op)
        fig_ev = go.Figure()
        for col, label in [
            ("acoes_br", "Ações B3"),
            ("renda_fixa", "Renda Fixa"),
            ("acoes_eua", "Ações EUA"),
            ("cripto", "Cripto"),
        ]:
            fig_ev.add_trace(
                go.Scatter(
                    x=s_filt["data"],
                    y=s_filt[col],
                    name=label,
                    stackgroup="one",
                    mode="lines",
                    line=dict(width=1.4, color=CLASS_COLORS[label]),
                )
            )
        fig_ev.update_yaxes(tickprefix="R$ ", separatethousands=True)
        st.plotly_chart(style_plotly(fig_ev, height=370), width="stretch")
    else:
        st.info("Sem histórico de preços suficiente para montar a série patrimonial.")

with col_bench:
    render_section_header("Rentabilidade Base 100 — Carteira (TWR) vs. Benchmarks", icon="risk")
    if not bench.empty:
        b_filt = _filtrar_janela(bench, janela_op).copy()
        cols_plot = [c for c in ["Carteira (TWR)", "CDI", "Ibovespa", "S&P 500 (USD)"] if c in b_filt.columns]
        for c in cols_plot:
            first_val = b_filt[c].dropna().iloc[0] if not b_filt[c].dropna().empty else 100.0
            if first_val > 0:
                b_filt[c] = 100.0 * (b_filt[c] / first_val)

        fig_b = go.Figure()
        cores_b = {
            "Carteira (TWR)": PALETTE["primary"],
            "CDI": PALETTE["secondary"],
            "Ibovespa": PALETTE["accent"],
            "S&P 500 (USD)": PALETTE["purple"],
        }
        for c in cols_plot:
            fig_b.add_trace(
                go.Scatter(
                    x=b_filt["data"],
                    y=b_filt[c],
                    name=c,
                    mode="lines",
                    line=dict(width=2.6 if c == "Carteira (TWR)" else 1.7, color=cores_b.get(c)),
                )
            )
        fig_b.add_hline(y=100, line_dash="dot", line_color="#94A3B8")
        st.plotly_chart(style_plotly(fig_b, height=370), width="stretch")
    else:
        st.info("Execute a sincronização de mercado para gerar os benchmarks.")

# Alocação por classe e setor
def _format_donut(fig: go.Figure) -> go.Figure:
    """Aplica visual limpo aos gráficos de rosca: apenas % dentro das fatias e nomes na legenda."""
    fig.update_traces(
        textinfo="percent",
        texttemplate="%{percent:.1%}",
        textposition="inside",
        insidetextorientation="horizontal",
        textfont=dict(size=12, color="#FFFFFF"),
        marker=dict(line=dict(color="#FFFFFF", width=2)),
        hovertemplate="<b>%{label}</b><br>R$ %{value:,.2f} (%{percent:.2%})<extra></extra>",
    )
    styled = style_plotly(fig, height=340, legend_top=False)
    styled.update_layout(
        uniformtext_minsize=11,
        uniformtext_mode="hide",
        legend=dict(
            orientation="v",
            yanchor="middle",
            y=0.5,
            xanchor="left",
            x=1.02,
            font=dict(size=12),
        ),
    )
    return styled


col_a1, col_a2 = st.columns(2)

with col_a1:
    render_section_header("Alocação por Classe", icon="target")
    cls_abertas = classes[classes["valor_atual"] > 0]
    if not cls_abertas.empty:
        fig_cls = px.pie(
            cls_abertas,
            names="classe",
            values="valor_atual",
            hole=0.56,
            color="classe",
            color_discrete_map=CLASS_COLORS,
        )
        st.plotly_chart(_format_donut(fig_cls), width="stretch")
    else:
        st.info("Sem posições abertas.")

with col_a2:
    render_section_header("Alocação por Setor", icon="overview")
    setor_parts = []
    b3_open = cons["b3"][cons["b3"]["valor_atual"] > 0] if not cons["b3"].empty else pd.DataFrame()
    if not b3_open.empty:
        setor_parts.append(b3_open[["setor", "valor_atual"]])
    if not cons["eua"].empty:
        setor_parts.append(cons["eua"][["setor", "valor_atual_brl"]].rename(columns={"valor_atual_brl": "valor_atual"}))
    if not cons["cripto"].empty:
        setor_parts.append(
            pd.DataFrame([{"setor": "Criptoativos", "valor_atual": cons["cripto"]["valor_liquido_brl"].sum()}])
        )
    if cons["rf_resumo"].get("valor_liquido_atual", 0) > 0:
        setor_parts.append(
            pd.DataFrame([{"setor": "Renda Fixa", "valor_atual": cons["rf_resumo"]["valor_liquido_atual"]}])
        )
    if setor_parts:
        setor_df = (
            pd.concat(setor_parts, ignore_index=True)
            .groupby("setor", as_index=False)["valor_atual"]
            .sum()
            .sort_values("valor_atual", ascending=False)
        )
        fig_set = px.pie(
            setor_df,
            names="setor",
            values="valor_atual",
            hole=0.56,
            color_discrete_sequence=[
                "#0D9488", "#2563EB", "#7C3AED", "#D97706",
                "#059669", "#4F46E5", "#0284C7", "#DB2777",
                "#65A30D", "#EA580C", "#0891B2", "#64748B",
            ],
        )
        st.plotly_chart(_format_donut(fig_set), width="stretch")

# Tabela consolidada com gradiente sutil nos extremos
render_section_header("Resumo Consolidado por Classe", icon="custody")
tbl = classes[
    ["classe", "valor_atual", "peso", "custo_aberto", "lucro_aberto", "lucro_realizado_e_proventos", "lucro_total", "rentabilidade_aberta"]
].rename(
    columns={
        "classe": "Classe",
        "valor_atual": "Valor Atual",
        "peso": "Peso",
        "custo_aberto": "Custo Aberto",
        "lucro_aberto": "Lucro Aberto",
        "lucro_realizado_e_proventos": "Realizado + Proventos",
        "lucro_total": "Lucro Total",
        "rentabilidade_aberta": "Rent. Aberta",
    }
)
styled_tbl = style_financial_table(
    tbl,
    diverging_cols={
        "Lucro Aberto": None,
        "Realizado + Proventos": None,
        "Lucro Total": None,
        "Rent. Aberta": 0.40,
    },
    tint_cols={"Valor Atual": (13, 148, 136)},
    formatters={
        "Valor Atual": fmt_brl,
        "Peso": fmt_pct,
        "Custo Aberto": fmt_brl,
        "Lucro Aberto": fmt_brl,
        "Realizado + Proventos": fmt_brl,
        "Lucro Total": fmt_brl,
        "Rent. Aberta": lambda v: fmt_pct(v, signed=True),
    },
)
st.dataframe(styled_tbl, width="stretch", hide_index=True)

with st.expander("Metodologia de cálculo e conciliação contábil", icon=":material/verified:"):
    st.markdown(
        """
        - **Consolidação multi-classe (soma = 100%)**: consolida Ações B3, Renda Fixa líquida, Ações EUA (em BRL) e Cripto na mesma base.
        - **Renda Fixa na curva oficial (BCB)**: pós-fixados capitalizados diariamente pelo CDI oficial (SGS 12) e prefixados pela curva composta base 252, com cálculo automático de IR regressivo e IOF.
        - **Ações EUA a mercado e câmbio FIFO**: marcação a mercado via cotação atual × `USDBRL=X`, com custo em reais calculado pelo VET FIFO das remessas.
        - **Ações B3 com preço médio cronológico**: baixa proporcional do custo médio nas vendas, suporte a grupamentos/bonificações e tratamento limpo de ativos em watchlist.
        - **Proventos deduplicados**: importação idempotente de extratos B3 por hash, filtrando créditos válidos sem duplicidade e sem corte de período.
        """
    )
