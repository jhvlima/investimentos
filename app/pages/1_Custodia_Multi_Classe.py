"""Página 2 — Custódia Multi-Classe (Ações B3, Ações EUA, Renda Fixa e Cripto)."""

from __future__ import annotations

from pathlib import Path
import sys

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.components.auth import is_demo_mode  # noqa: E402
from app.components.inline_entry import (  # noqa: E402
    render_inline_operacoes_table,
    render_inline_renda_fixa_table,
)
from app.components.theme import (  # noqa: E402
    PALETTE,
    apply_page_style,
    fmt_brl,
    fmt_pct,
    fmt_usd,
    get_repo,
    render_b3_positions_table,
    render_page_header,
    render_section_header,
    render_sidebar_brand,
    style_financial_table,
    style_plotly,
)
from carteira.engine import consolidar_carteira  # noqa: E402

st.set_page_config(
    page_title="Portfolio Studio — Custódia",
    page_icon=":material/account_balance_wallet:",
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

render_page_header(
    title="Custódia Multi-Classe",
    subtitle="Posição detalhada por ativo com destaque sutil nos extremos de rentabilidade e resultado.",
    icon="custody",
    badge="B3 · EUA · Renda Fixa · Cripto",
)

tab_b3, tab_eua, tab_rf, tab_btc = st.tabs(
    [
        ":material/candlestick_chart: Ações B3",
        ":material/public: Ações EUA",
        ":material/savings: Renda Fixa",
        ":material/currency_bitcoin: Cripto",
    ]
)

# ---- ABA 1: AÇÕES B3 ----
with tab_b3:
    b3 = cons["b3"]
    if b3.empty:
        st.info("Nenhuma ação B3 cadastrada.")
        if not is_demo_mode():
            render_inline_operacoes_table(
                repo,
                classe="ACAO_BR",
                moeda="BRL",
                default_corretora="Rico",
                key="inline_ops_b3",
                title="Histórico e Lançamento Direto — Operações B3",
            )
    else:
        abertas = b3[b3["status"] == "ABERTA"]
        aportes_b3 = repo.get_aportes_caixa("ACAO_BR")
        total_aportes_b3 = float(aportes_b3["valor_brl"].sum()) if not aportes_b3.empty else 0.0
        saldo_conta_b3 = float(cons["totais"].get("saldo_conta_b3", 0.0))
        val_b3_atual = float(abertas["valor_atual"].sum())
        carteira_corretora = val_b3_atual + saldo_conta_b3
        lucro_aporte = carteira_corretora - total_aportes_b3
        rent_aporte = (carteira_corretora / total_aportes_b3 - 1.0) if total_aportes_b3 > 0 else 0.0

        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("Valor Atual B3", fmt_brl(val_b3_atual))
        k2.metric("Saldo em Conta (Rico)", fmt_brl(saldo_conta_b3), delta=f"Carteira: {fmt_brl(carteira_corretora)}")
        k3.metric("Total Aportado (Rico)", fmt_brl(total_aportes_b3))
        k4.metric("Lucro sobre Aportes", fmt_brl(lucro_aporte), delta=fmt_pct(rent_aporte, signed=True))
        k5.metric("Lucro Total B3", fmt_brl(b3["lucro_total"].sum()), help="Soma de lucro não realizado, realizado e proventos.")

        mostrar_todas = st.checkbox("Mostrar posições encerradas e watchlist", value=True)
        vis = b3 if mostrar_todas else abertas

        render_b3_positions_table(vis)

        with st.expander("Tabela completa (Realizado, Proventos e Rent. Real)", icon=":material/table_view:"):
            disp_num = pd.DataFrame(
                {
                    "Empresa": vis["nome"],
                    "Sigla": vis["ticker"],
                    "Setor": vis["setor"],
                    "Preço Médio": vis["preco_medio"],
                    "Qntd.": vis["quantidade"],
                    "Custo Aberto": vis["custo_atual"],
                    "Cotação Atual": vis["cotacao_atual"],
                    "Valor Atual": vis["valor_atual"],
                    "Peso": vis["peso_carteira"],
                    "Rent. Preço": vis["rentabilidade_preco"],
                    "Lucro Não Realizado": vis["lucro_nao_realizado"],
                    "Lucro Realizado": vis["lucro_realizado"],
                    "Proventos": vis["proventos_recebidos"],
                    "Lucro Total": vis["lucro_total"],
                    "Rent. Real": vis["rentabilidade_total"],
                }
            )
            styled_b3 = style_financial_table(
                disp_num,
                diverging_cols={
                    "Rent. Preço": 0.45,
                    "Lucro Não Realizado": 160.0,
                    "Lucro Realizado": None,
                    "Lucro Total": 350.0,
                    "Rent. Real": 0.65,
                },
                tint_cols={
                    "Custo Aberto": (46, 160, 107),
                    "Valor Atual": (46, 160, 107),
                    "Proventos": (13, 148, 136),
                },
                formatters={
                    "Preço Médio": fmt_brl,
                    "Qntd.": lambda x: f"{x:,.0f}",
                    "Custo Aberto": fmt_brl,
                    "Cotação Atual": fmt_brl,
                    "Valor Atual": fmt_brl,
                    "Peso": fmt_pct,
                    "Rent. Preço": lambda v: fmt_pct(v, signed=True),
                    "Lucro Não Realizado": fmt_brl,
                    "Lucro Realizado": fmt_brl,
                    "Proventos": fmt_brl,
                    "Lucro Total": fmt_brl,
                    "Rent. Real": lambda v: fmt_pct(v, signed=True),
                },
            )
            st.dataframe(styled_b3, width="stretch", hide_index=True)

        c_g1, c_g2 = st.columns([2, 1])
        with c_g1:
            render_section_header("Composição do Resultado por Ativo", icon="bars")
            fig_lt = go.Figure()
            fig_lt.add_trace(go.Bar(name="Não Realizado", x=vis["ticker"], y=vis["lucro_nao_realizado"], marker_color=PALETTE["secondary"]))
            fig_lt.add_trace(go.Bar(name="Realizado", x=vis["ticker"], y=vis["lucro_realizado"], marker_color=PALETTE["accent"]))
            fig_lt.add_trace(go.Bar(name="Proventos", x=vis["ticker"], y=vis["proventos_recebidos"], marker_color=PALETTE["positive"]))
            fig_lt.update_layout(barmode="relative")
            fig_lt.update_yaxes(tickprefix="R$ ")
            st.plotly_chart(style_plotly(fig_lt, height=340), width="stretch")

        with c_g2:
            render_section_header("Aportes — Corretora (Rico)", icon="deposits")
            if not aportes_b3.empty:
                ap_tbl = pd.DataFrame(
                    {
                        "Data": aportes_b3["data"].dt.strftime("%d/%m/%Y"),
                        "Corretora": aportes_b3["corretora"].replace("", "Rico"),
                        "Valor": aportes_b3["valor_brl"],
                    }
                )
                total_row = pd.DataFrame([{"Data": "TOTAL", "Corretora": "", "Valor": total_aportes_b3}])
                ap_show = pd.concat([ap_tbl, total_row], ignore_index=True)
                styled_ap = style_financial_table(
                    ap_show,
                    tint_cols={"Valor": (46, 160, 107)},
                    formatters={"Valor": fmt_brl},
                )
                st.dataframe(styled_ap, width="stretch", hide_index=True, height=300)
            else:
                st.info("Nenhum aporte registrado.")

        render_inline_operacoes_table(
            repo,
            classe="ACAO_BR",
            moeda="BRL",
            default_corretora="Rico",
            key="inline_ops_b3",
            title="Histórico e Lançamento Direto — Operações B3",
        )

# ---- ABA 2: AÇÕES EUA ----
with tab_eua:
    eua = cons["eua"]
    res_eua = cons["eua_resumo"]
    if eua.empty:
        st.info("Nenhuma ação internacional cadastrada.")
        if not is_demo_mode():
            render_inline_operacoes_table(
                repo,
                classe="ACAO_EUA",
                moeda="USD",
                default_corretora="Inter / Avenue",
                key="inline_ops_eua",
                title="Histórico e Lançamento Direto — Operações EUA",
            )
    else:
        moeda_view = st.radio("Moeda de exibição nos gráficos", ["BRL (R$)", "USD (US$)"], horizontal=True)
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Valor Atual (BRL)", fmt_brl(res_eua["total_brl"]), delta=fmt_usd(res_eua["total_usd"]))
        k2.metric("Custo (VET FIFO)", fmt_brl(res_eua["custo_brl"]), delta=fmt_usd(res_eua["custo_usd"]))
        k3.metric("USDBRL Atual", f"R$ {res_eua['usdbrl_atual']:.4f}", delta=f"Data: {res_eua.get('data_cambio') or 'n/d'}")
        k4.metric("Caixa em Dólar", fmt_usd(res_eua["caixa_usd"]), delta=fmt_brl(res_eua["caixa_brl"]))

        disp_eua = pd.DataFrame(
            {
                "Ticker": eua["ticker"],
                "Empresa": eua["nome"],
                "Qtd": eua["quantidade"],
                "PM (USD)": eua["preco_medio_usd"],
                "Cotação (USD)": eua["cotacao_usd"],
                "VET Médio": eua["vet_medio"],
                "Custo (R$)": eua["custo_brl"],
                "Atual (R$)": eua["valor_atual_brl"],
                "Lucro (USD)": eua["lucro_usd"],
                "Lucro (R$)": eua["lucro_brl"],
                "Rent. USD": eua["rentabilidade_usd"],
                "Rent. BRL": eua["rentabilidade_brl"],
            }
        )
        styled_eua = style_financial_table(
            disp_eua,
            diverging_cols={
                "Lucro (USD)": None,
                "Lucro (R$)": None,
                "Rent. USD": 0.35,
                "Rent. BRL": 0.35,
            },
            tint_cols={"Atual (R$)": (124, 58, 237)},
            formatters={
                "Qtd": lambda x: f"{x:.6f}",
                "PM (USD)": fmt_usd,
                "Cotação (USD)": fmt_usd,
                "VET Médio": lambda x: f"R$ {x:.4f}",
                "Custo (R$)": fmt_brl,
                "Atual (R$)": fmt_brl,
                "Lucro (USD)": fmt_usd,
                "Lucro (R$)": fmt_brl,
                "Rent. USD": lambda v: fmt_pct(v, signed=True),
                "Rent. BRL": lambda v: fmt_pct(v, signed=True),
            },
        )
        st.dataframe(styled_eua, width="stretch", hide_index=True)

        c1, c2 = st.columns(2)
        with c1:
            render_section_header("Decomposição do Lucro em R$ (Ativo vs. Câmbio)", icon="bars")
            fig_decomp = go.Figure()
            fig_decomp.add_trace(go.Bar(name="Efeito Ativo (USD)", x=eua["ticker"], y=eua["efeito_ativo_brl"], marker_color=PALETTE["primary"]))
            fig_decomp.add_trace(go.Bar(name="Efeito Câmbio (USDBRL)", x=eua["ticker"], y=eua["efeito_cambio_brl"], marker_color=PALETTE["purple"]))
            fig_decomp.update_layout(barmode="relative")
            fig_decomp.update_yaxes(tickprefix="R$ ")
            st.plotly_chart(style_plotly(fig_decomp, height=330), width="stretch")

        with c2:
            render_section_header(f"Custo vs. Valor Atual ({moeda_view})", icon="custody")
            fig_eua = go.Figure()
            if moeda_view.startswith("BRL"):
                fig_eua.add_trace(go.Bar(name="Custo (R$)", x=eua["ticker"], y=eua["custo_brl"], marker_color="#94A3B8"))
                fig_eua.add_trace(go.Bar(name="Atual (R$)", x=eua["ticker"], y=eua["valor_atual_brl"], marker_color=PALETTE["purple"]))
                fig_eua.update_yaxes(tickprefix="R$ ")
            else:
                fig_eua.add_trace(go.Bar(name="Custo (US$)", x=eua["ticker"], y=eua["custo_usd"], marker_color="#94A3B8"))
                fig_eua.add_trace(go.Bar(name="Atual (US$)", x=eua["ticker"], y=eua["valor_atual_usd"], marker_color=PALETTE["purple"]))
                fig_eua.update_yaxes(tickprefix="US$ ")
            fig_eua.update_layout(barmode="group")
            st.plotly_chart(style_plotly(fig_eua, height=330), width="stretch")

        render_inline_operacoes_table(
            repo,
            classe="ACAO_EUA",
            moeda="USD",
            default_corretora="Inter / Avenue",
            key="inline_ops_eua",
            title="Histórico e Lançamento Direto — Operações EUA",
        )

# ---- ABA 3: RENDA FIXA ----
with tab_rf:
    rf = cons["rf"]
    res_rf = cons["rf_resumo"]
    if rf.empty:
        st.info("Nenhum título de Renda Fixa cadastrado.")
        if not is_demo_mode():
            render_inline_renda_fixa_table(repo, pd.DataFrame(), key="inline_rf_titulos")
    else:
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Valor Líquido Atual (pós-IR)", fmt_brl(res_rf["valor_liquido_atual"]))
        k2.metric("Valor Bruto na Curva", fmt_brl(res_rf["valor_bruto_atual"]), delta=f"IR est.: -{fmt_brl(res_rf['ir_estimado'])}")
        k3.metric("Aplicado (Ativos)", fmt_brl(res_rf["total_ativo_custo"]))
        k4.metric("Lucro Realizado (Resgates)", fmt_brl(res_rf["lucro_realizado"]), delta=f"Resgatado: {fmt_brl(res_rf['total_resgatado_liquido'])}")

        ativos_rf = rf[rf["status"] == "ATIVO"]
        if is_demo_mode():
            render_section_header("Títulos Ativos", icon="shield")
            disp_rf = pd.DataFrame(
                {
                    "Compra": ativos_rf["data_compra"],
                    "Emissor": ativos_rf["emissor"],
                    "Produto": ativos_rf["produto"],
                    "Indexador": ativos_rf["tipo_indexador"],
                    "Vencimento": ativos_rf["data_vencimento"],
                    "Dias Corr.": ativos_rf["dias_corridos"],
                    "Alíq. IR": ativos_rf["aliquota_ir"],
                    "Aplicado": ativos_rf["valor_aplicado"],
                    "Bruto": ativos_rf["valor_bruto_atual"],
                    "Líquido": ativos_rf["valor_liquido_atual"],
                    "Lucro Líq.": ativos_rf["lucro_liquido_aberto"],
                    "Rent. Líq.": ativos_rf["rentabilidade_liquida"],
                }
            )
            styled_rf = style_financial_table(
                disp_rf,
                diverging_cols={"Lucro Líq.": None, "Rent. Líq.": 0.25},
                tint_cols={"Líquido": (37, 99, 235)},
                formatters={
                    "Alíq. IR": fmt_pct,
                    "Aplicado": fmt_brl,
                    "Bruto": fmt_brl,
                    "Líquido": fmt_brl,
                    "Lucro Líq.": fmt_brl,
                    "Rent. Líq.": lambda v: fmt_pct(v, signed=True),
                },
            )
            st.dataframe(styled_rf, width="stretch", hide_index=True)
        else:
            render_inline_renda_fixa_table(repo, ativos_rf, key="inline_rf_titulos")

        if not ativos_rf.empty:
            render_section_header("Aplicado vs. Bruto vs. Líquido Pós-IR", icon="bars")
            labels = ativos_rf["emissor"] + " — " + ativos_rf["produto"]
            fig_rf = go.Figure()
            fig_rf.add_trace(go.Bar(name="Aplicado", x=labels, y=ativos_rf["valor_aplicado"], marker_color="#94A3B8"))
            fig_rf.add_trace(go.Bar(name="Bruto", x=labels, y=ativos_rf["valor_bruto_atual"], marker_color=PALETTE["secondary"]))
            fig_rf.add_trace(go.Bar(name="Líquido (pós-IR)", x=labels, y=ativos_rf["valor_liquido_atual"], marker_color=PALETTE["positive"]))
            fig_rf.update_layout(barmode="group")
            fig_rf.update_yaxes(tickprefix="R$ ")
            st.plotly_chart(style_plotly(fig_rf, height=330), width="stretch")

        resg_rf = rf[rf["status"] == "RESGATADO"]
        if not resg_rf.empty:
            with st.expander(f"Títulos Resgatados ({len(resg_rf)})", icon=":material/history:"):
                disp_resg = pd.DataFrame(
                    {
                        "Compra": resg_rf["data_compra"],
                        "Resgate": resg_rf["data_resgate"],
                        "Emissor": resg_rf["emissor"],
                        "Produto": resg_rf["produto"],
                        "Aplicado": resg_rf["valor_aplicado"],
                        "Resgatado Líq.": resg_rf["valor_resgatado_liquido"],
                        "Lucro Realizado": resg_rf["lucro_realizado"],
                        "Rent. Líq.": resg_rf["rentabilidade_liquida"],
                    }
                )
                styled_resg = style_financial_table(
                    disp_resg,
                    diverging_cols={"Lucro Realizado": None, "Rent. Líq.": 0.15},
                    formatters={
                        "Aplicado": fmt_brl,
                        "Resgatado Líq.": fmt_brl,
                        "Lucro Realizado": fmt_brl,
                        "Rent. Líq.": lambda v: fmt_pct(v, signed=True),
                    },
                )
                st.dataframe(styled_resg, width="stretch", hide_index=True)

# ---- ABA 4: CRIPTO ----
with tab_btc:
    cripto = cons["cripto"]
    res_c = cons["cripto_resumo"]
    if cripto.empty:
        st.info("Nenhum criptoativo cadastrado.")
        if not is_demo_mode():
            render_inline_operacoes_table(
                repo,
                classe="CRIPTO",
                moeda="BRL",
                default_corretora="BitBank",
                key="inline_ops_cripto",
                title="Histórico e Lançamento Direto — Operações Cripto",
                taxa_moeda="BTC",
            )
    else:
        row_c = cripto.iloc[0]
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Valor Líquido Atual", fmt_brl(res_c["valor_atual_liquido"]), delta=f"{row_c['quantidade_liquida']:.8f} BTC")
        k2.metric("Custo Total", fmt_brl(res_c["custo_total"]), delta=f"PM Líq.: {fmt_brl(row_c['preco_medio_liquido'])}")
        k3.metric("Lucro Real (após taxas)", fmt_brl(res_c["lucro_real_brl"]), delta=fmt_pct(row_c["rentabilidade_real"], signed=True))
        k4.metric("Impacto Taxas (Rede/Exchange)", fmt_brl(row_c["impacto_taxas_brl"]), delta=f"{row_c['taxas_cripto']:.8f} BTC")

        disp_c = pd.DataFrame(
            {
                "Moeda": cripto["nome"],
                "Ticker": cripto["ticker"],
                "Qtd Bruta": cripto["quantidade_bruta"],
                "Taxas (BTC)": cripto["taxas_cripto"],
                "Qtd Líquida": cripto["quantidade_liquida"],
                "PM Líquido": cripto["preco_medio_liquido"],
                "Cotação Atual": cripto["cotacao_brl"],
                "Custo (R$)": cripto["custo_brl"],
                "Atual Líq. (R$)": cripto["valor_liquido_brl"],
                "Lucro Real (R$)": cripto["lucro_real_brl"],
                "Rent. Real": cripto["rentabilidade_real"],
            }
        )
        styled_c = style_financial_table(
            disp_c,
            diverging_cols={"Lucro Real (R$)": 200.0, "Rent. Real": 0.50},
            formatters={
                "Qtd Bruta": lambda x: f"{x:.8f}",
                "Taxas (BTC)": lambda x: f"{x:.8f}",
                "Qtd Líquida": lambda x: f"{x:.8f}",
                "PM Líquido": fmt_brl,
                "Cotação Atual": fmt_brl,
                "Custo (R$)": fmt_brl,
                "Atual Líq. (R$)": fmt_brl,
                "Lucro Real (R$)": fmt_brl,
                "Rent. Real": lambda v: fmt_pct(v, signed=True),
            },
        )
        st.dataframe(styled_c, width="stretch", hide_index=True)

        px_btc = repo.get_precos_mercado(["BTC-BRL"])
        ops_c = repo.get_operacoes("CRIPTO")
        if not px_btc.empty and not ops_c.empty:
            render_section_header("Cotação BTC-BRL vs. Compras e Preço Médio", icon="risk")
            dt_ini = ops_c["data"].min() - pd.Timedelta(days=15)
            px_sub = px_btc[px_btc["data"] >= dt_ini]
            compras_c = ops_c[ops_c["tipo"] == "COMPRA"]
            fig_btc = go.Figure()
            fig_btc.add_trace(go.Scatter(x=px_sub["data"], y=px_sub["close"], name="BTC-BRL", line=dict(color=PALETTE["accent"], width=2)))
            fig_btc.add_hline(y=row_c["preco_medio_liquido"], line_dash="dash", line_color=PALETTE["secondary"], annotation_text="PM Líquido")
            fig_btc.add_trace(
                go.Scatter(
                    x=compras_c["data"],
                    y=compras_c["preco_unitario"],
                    mode="markers",
                    name="Compras",
                    marker=dict(size=9, color=PALETTE["primary"], line=dict(width=1.2, color="white")),
                )
            )
            fig_btc.update_yaxes(tickprefix="R$ ")
            st.plotly_chart(style_plotly(fig_btc, height=340), width="stretch")

        render_inline_operacoes_table(
            repo,
            classe="CRIPTO",
            moeda="BRL",
            default_corretora="BitBank",
            key="inline_ops_cripto",
            title="Histórico e Lançamento Direto — Operações Cripto",
            taxa_moeda="BTC",
        )
