"""Página 7 — Controle Financeiro Pessoal (Patrimônio, Fluxo Histórico, Planejado, Gastos Reais e Controle)."""

from __future__ import annotations

from datetime import date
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
from app.components.inline_entry import (  # noqa: E402
    render_inline_controle_resumo_table,
    render_inline_gastos_table,
    render_inline_renda_planejada_table,
)
from app.components.theme import (  # noqa: E402
    PALETTE,
    apply_page_style,
    fmt_brl,
    fmt_pct,
    get_repo,
    push_cloud_if_configured,
    render_page_header,
    render_section_header,
    render_sidebar_brand,
    style_financial_table,
    style_plotly,
)
from carteira.engine import analisar_controle_financeiro, consolidar_carteira  # noqa: E402
from carteira.ingest import MESES_NOMES, migrar_controle_financeiro  # noqa: E402

st.set_page_config(
    page_title="Portfolio Studio — Controle Financeiro",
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

# Descobre anos disponíveis antes da renderização do painel principal
cf_init = analisar_controle_financeiro(repo)
anos_disp = cf_init["anos_orcamento"] or [date.today().year]
anos_ctrl_disp = cf_init["anos_controle"]

render_page_header(
    title="Controle Financeiro Pessoal",
    subtitle=(
        "Visão unificada do seu patrimônio investido, saldos em conta e auditoria histórica (desde 2024), "
        "organizada entre Planejado, Gastos Reais e Maiores Gastos."
    ),
    icon="dividends",
    badge="Patrimônio · Fluxo · Orçamento",
)

# ---- PAINEL PRINCIPAL: AUDITORIA HISTÓRICA + PATRIMÔNIO POR ATIVO E CONTAS ----
anos_aud_sel = (
    st.session_state.get("aud_anos_controle_sel")
    if "aud_anos_controle_sel" in st.session_state
    else anos_ctrl_disp
)
# Limpa seleção caso o banco tenha mudado (ex.: alternância Demo -> Privado)
anos_aud_valid = [a for a in (anos_aud_sel or []) if a in anos_ctrl_disp] or anos_ctrl_disp

# Seletor de ano de referência fica logo abaixo; primeiro consolidamos com o ano mais recente e os anos da auditoria
ano_padrao = anos_disp[0]
cf_top = analisar_controle_financeiro(repo, ano=ano_padrao, anos_auditoria=anos_aud_valid)
pat = cf_top["patrimonio"]
aud = cf_top["auditoria"]

anos_sel_lbl = (
    f"{min(anos_aud_valid)}–{max(anos_aud_valid)}"
    if len(anos_aud_valid) > 1
    else (str(anos_aud_valid[0]) if anos_aud_valid else "Sem registros")
)
pct_nao_calc = (
    (aud["saidas_desconhecidas"] / aud["total_recebido"])
    if aud["total_recebido"] > 0
    else 0.0
)

k1, k2, k3, k4, k5 = st.columns(5)
k1.metric(
    "Patrimônio Total",
    fmt_brl(pat["patrimonio_liquido_total"]),
    delta=f"Invest.: {fmt_brl(pat['total_investido'])} + Conta",
    help="Soma ao vivo de B3, Renda Fixa líquida, EUA, Cripto e Saldo em Conta Corrente.",
)
k2.metric(
    "Total Recebido (Histórico)",
    fmt_brl(aud["total_recebido"]),
    delta=f"Período: {anos_sel_lbl}",
)
k3.metric(
    "Maiores Gastos Documentados",
    fmt_brl(aud["total_gasto_registrado"]),
    delta=f"Período: {anos_sel_lbl}",
    help="Soma dos gastos expressivos e recorrentes registrados na aba Controle.",
)
k4.metric(
    "Saídas Conhecidas",
    fmt_brl(aud["saidas_conhecidas"]),
    help="Patrimônio Total (Ativos + Conta Corrente) + Maiores Gastos Documentados.",
)
k5.metric(
    "Saídas Não Calculadas",
    fmt_brl(aud["saidas_desconhecidas"]),
    delta=f"{fmt_pct(pct_nao_calc)} do recebido" if aud["total_recebido"] > 0 else None,
    help="Parcela do Total Recebido gasta no dia a dia (alimentação, transporte, pequenos gastos) sem registro detalhado.",
)

col_pat, col_aud = st.columns([1.05, 1.35])

with col_pat:
    render_section_header("Patrimônio por Tipo de Ativo e Contas", icon="overview")
    pat_rows = pd.DataFrame(
        [
            {"Item": "Ações B3", "Valor": pat["acoes_br"]},
            {"Item": "Renda Fixa (Líquido Pós-IR)", "Valor": pat["renda_fixa"]},
            {"Item": "Ações EUA (BRL)", "Valor": pat["acoes_eua"]},
            {"Item": "Cripto (Líquido)", "Valor": pat["cripto"]},
            {"Item": "Valor em Conta Corrente", "Valor": pat["valor_em_conta_corrente"]},
            {"Item": "TOTAL GERAL", "Valor": pat["patrimonio_liquido_total"]},
        ]
    )
    pat_rows["Participação"] = (
        pat_rows["Valor"] / pat["patrimonio_liquido_total"]
        if pat["patrimonio_liquido_total"] > 0
        else 0.0
    )
    if pat["patrimonio_liquido_total"] > 0:
        pat_rows.loc[pat_rows["Item"] == "TOTAL GERAL", "Participação"] = 1.0

    styled_pat = style_financial_table(
        pat_rows,
        tint_cols={"Valor": (13, 148, 136)},
        formatters={"Valor": fmt_brl, "Participação": fmt_pct},
    )
    st.dataframe(styled_pat, width="stretch", hide_index=True)
    if pat.get("saldo_conta_corretora", 0.0) > 0:
        st.caption(
            f"Caixa separado em corretora (B3/Rico): **{fmt_brl(pat['saldo_conta_corretora'])}** "
            "(acompanhado na página **Aportes e Corretoras**)."
        )

with col_aud:
    render_section_header("Auditoria de Fluxo Acumulado (Receitas vs. Saídas)", icon="risk")
    if anos_ctrl_disp:
        anos_sel_widget = st.multiselect(
            "Anos incluídos na Auditoria de Fluxo",
            options=anos_ctrl_disp,
            default=anos_aud_valid,
            key="aud_anos_controle_sel",
            help="Consolida os totais recebidos e maiores gastos documentados desde 2024.",
        )
        if anos_sel_widget != anos_aud_valid:
            cf_top = analisar_controle_financeiro(repo, ano=ano_padrao, anos_auditoria=anos_sel_widget)
            aud = cf_top["auditoria"]

        fig_aud = go.Figure()
        fig_aud.add_trace(
            go.Bar(
                y=["Fluxo Acumulado"],
                x=[aud["total_recebido"]],
                name="Total Recebido",
                orientation="h",
                marker_color=PALETTE["secondary"],
            )
        )
        fig_aud.add_trace(
            go.Bar(
                y=["Composição das Saídas"],
                x=[pat["patrimonio_liquido_total"]],
                name="Patrimônio + Conta",
                orientation="h",
                marker_color=PALETTE["primary"],
            )
        )
        fig_aud.add_trace(
            go.Bar(
                y=["Composição das Saídas"],
                x=[aud["total_gasto_registrado"]],
                name="Maiores Gastos Doc.",
                orientation="h",
                marker_color=PALETTE["accent"],
            )
        )
        fig_aud.add_trace(
            go.Bar(
                y=["Composição das Saídas"],
                x=[max(0.0, aud["saidas_desconhecidas"])],
                name="Não Calculadas",
                orientation="h",
                marker_color="#94A3B8",
            )
        )
        fig_aud.update_layout(barmode="stack")
        fig_aud.update_xaxes(tickprefix="R$ ")
        st.plotly_chart(style_plotly(fig_aud, height=260), width="stretch")
    else:
        st.info("Cadastre ou importe o histórico anual na aba Controle (Maiores Gastos) para auditar seu fluxo.")

st.divider()

# Seletor de ano para as abas Planejado e Gastos Reais
c_sel, c_info = st.columns([1.2, 3.8])
ano_sel = c_sel.selectbox("Ano de referência (Planejado / Gastos Reais)", options=anos_disp, index=0)
cf = analisar_controle_financeiro(repo, ano=int(ano_sel), anos_auditoria=aud["anos"] if anos_ctrl_disp else None)

mensal = cf["mensal"]
metas = cf["metas"]
comp = cf["comparacao"]
renda_ano_real = float(mensal["renda_real"].sum())
gasto_ano_real = float(mensal["total_gastos"].sum())
c_info.caption(
    f"Resumo de **{ano_sel}**: Renda Real **{fmt_brl(renda_ano_real)}** · "
    f"Gastos Reais Documentados **{fmt_brl(gasto_ano_real)}** · "
    f"Diferença **{fmt_brl(renda_ano_real - gasto_ano_real)}**."
)

tab_plan, tab_gastos, tab_ctrl, tab_edit = st.tabs(
    [
        ":material/calendar_month: Planejado",
        ":material/receipt_long: Gastos Reais",
        ":material/account_balance_wallet: Controle (Maiores Gastos)",
        ":material/edit_note: Configurar & Importar",
    ]
)

# ---- ABA 1: PLANEJADO ----
with tab_plan:
    st.caption(
        "Defina seus percentuais por categoria e visualize automaticamente os valores nominais mês a mês "
        "conforme sua renda mensal planejada (ou realize simulações rápidas abaixo)."
    )

    if metas.empty:
        st.info("Nenhuma meta percentual configurada para este ano. Defina os percentuais na aba Configurar & Importar.")
    else:
        renda_pos = mensal.loc[mensal["renda_planejada"] > 0, "renda_planejada"]
        if renda_pos.empty:
            renda_pos = mensal.loc[mensal["renda_real"] > 0, "renda_real"]
        renda_sim_default = float(renda_pos.mean()) if not renda_pos.empty else 5000.0

        col_sim, col_donut = st.columns([1.35, 1.0])
        with col_sim:
            render_section_header(f"Simulador Mensal de Metas ({ano_sel})", icon="target")
            renda_sim = st.number_input(
                "Simular renda mensal (R$)",
                min_value=0.0,
                value=round(renda_sim_default, 2),
                step=250.0,
                format="%.2f",
                key=f"sim_renda_{ano_sel}",
            )
            metas_ord = metas.sort_values("percentual", ascending=False).copy()
            sim_df = pd.DataFrame(
                {
                    "Categoria": metas_ord["categoria"],
                    "Meta (%)": metas_ord["percentual"],
                    "Valor Mensal (R$)": metas_ord["percentual"] * renda_sim,
                    "Projeção Anual (12m)": metas_ord["percentual"] * renda_sim * 12.0,
                }
            )
            tot_sim = pd.DataFrame(
                [
                    {
                        "Categoria": "TOTAL",
                        "Meta (%)": float(sim_df["Meta (%)"].sum()),
                        "Valor Mensal (R$)": float(sim_df["Valor Mensal (R$)"].sum()),
                        "Projeção Anual (12m)": float(sim_df["Projeção Anual (12m)"].sum()),
                    }
                ]
            )
            styled_sim = style_financial_table(
                pd.concat([sim_df, tot_sim], ignore_index=True),
                tint_cols={"Valor Mensal (R$)": (13, 148, 136)},
                formatters={
                    "Meta (%)": fmt_pct,
                    "Valor Mensal (R$)": fmt_brl,
                    "Projeção Anual (12m)": fmt_brl,
                },
            )
            st.dataframe(styled_sim, width="stretch", hide_index=True)

        with col_donut:
            render_section_header("Distribuição Percentual das Metas", icon="overview")
            fig_m = px.pie(
                metas_ord,
                names="categoria",
                values="percentual",
                hole=0.55,
                color_discrete_sequence=[
                    "#0D9488", "#2563EB", "#7C3AED", "#D97706",
                    "#059669", "#4F46E5", "#0284C7", "#64748B",
                ],
            )
            fig_m.update_traces(
                textinfo="percent",
                texttemplate="%{percent:.1%}",
                textposition="inside",
                insidetextorientation="horizontal",
                textfont=dict(size=12, color="#FFFFFF"),
                marker=dict(line=dict(color="#FFFFFF", width=2)),
                hovertemplate="<b>%{label}</b><br>%{percent:.1%}<extra></extra>",
            )
            fig_m_styled = style_plotly(fig_m, height=340, legend_top=False)
            fig_m_styled.update_layout(
                uniformtext_minsize=11,
                uniformtext_mode="hide",
                legend=dict(orientation="v", yanchor="middle", y=0.5, xanchor="left", x=1.02, font=dict(size=12)),
            )
            st.plotly_chart(fig_m_styled, width="stretch")

        render_section_header(f"Matriz Mensal Planejada — Valores Nominais ({ano_sel})", icon="bars")
        mat_p = cf["matriz_planejado"]
        tbl_p = mat_p.drop(columns=["mes"]).rename(columns={"mes_nome": "Mês", "renda_base": "Renda Base"})
        tot_p_row = {"Mês": "TOTAL ANUAL"}
        for col in tbl_p.columns:
            if col != "Mês":
                tot_p_row[col] = float(tbl_p[col].sum())
        tbl_p_final = pd.concat([tbl_p, pd.DataFrame([tot_p_row])], ignore_index=True)
        styled_p = style_financial_table(
            tbl_p_final,
            tint_cols={"Total Planejado": (13, 148, 136)},
            formatters={col: fmt_brl for col in tbl_p_final.columns if col != "Mês"},
        )
        st.dataframe(styled_p, width="stretch", hide_index=True)

        if not is_demo_mode():
            with st.expander(f"Editar Renda Planejada por Mês ({ano_sel})", icon=":material/edit_calendar:"):
                render_inline_renda_planejada_table(repo, mensal, ano=int(ano_sel), key="inline_renda_plan")

    if not comp.empty:
        st.divider()
        render_section_header(f"Planejado vs. Realizado ({ano_sel})", icon="target")
        st.caption(
            "Compara os valores planejados do ano com o que foi registrado em Gastos Reais "
            "(Ações e Bitcoin são somados na meta Investimentos)."
        )
        col_c1, col_c2 = st.columns([1.05, 1.35])
        with col_c1:
            fig_pr = go.Figure()
            fig_pr.add_trace(go.Bar(name="Planejado", x=comp["categoria"], y=comp["planejado"], marker_color="#94A3B8"))
            fig_pr.add_trace(go.Bar(name="Realizado", x=comp["categoria"], y=comp["realizado"], marker_color=PALETTE["primary"]))
            fig_pr.update_layout(barmode="group")
            fig_pr.update_yaxes(tickprefix="R$ ")
            st.plotly_chart(style_plotly(fig_pr, height=340), width="stretch")

        with col_c2:
            comp_disp = pd.DataFrame(
                {
                    "Categoria": comp["categoria"],
                    "Meta (%)": comp["meta_pct"],
                    "Real (%)": comp["real_pct"],
                    "Planejado (R$)": comp["planejado"],
                    "Realizado (R$)": comp["realizado"],
                    "Diferença": comp["diferenca"],
                    "Desvio (p.p.)": comp["desvio_pct"],
                }
            )
            styled_comp = style_financial_table(
                comp_disp,
                diverging_cols={"Diferença": None, "Desvio (p.p.)": 0.25},
                tint_cols={"Realizado (R$)": (13, 148, 136)},
                formatters={
                    "Meta (%)": fmt_pct,
                    "Real (%)": fmt_pct,
                    "Planejado (R$)": fmt_brl,
                    "Realizado (R$)": fmt_brl,
                    "Diferença": fmt_brl,
                    "Desvio (p.p.)": lambda v: fmt_pct(v, signed=True),
                },
            )
            st.dataframe(styled_comp, width="stretch", hide_index=True)

# ---- ABA 2: GASTOS REAIS ----
with tab_gastos:
    st.caption(
        "Registro mensal dos gastos reais lembrados e acompanhados ao longo do ano "
        "(não exige lançar cada gasto pequeno do dia a dia)."
    )
    matriz = cf["matriz_gastos"]
    gastos_df = cf["gastos"]
    if gastos_df.empty:
        st.info("Nenhum gasto mensal registrado para este ano.")
        if not is_demo_mode():
            render_inline_gastos_table(repo, gastos_df, ano=int(ano_sel), key="inline_gastos_cf")
    else:
        col_g1, col_g2 = st.columns(2)
        with col_g1:
            render_section_header(f"Renda vs. Gastos Reais ({ano_sel})", icon="risk")
            fig_rm = go.Figure()
            fig_rm.add_trace(go.Bar(name="Renda Real", x=mensal["mes_nome"], y=mensal["renda_real"], marker_color=PALETTE["secondary"]))
            fig_rm.add_trace(go.Bar(name="Total Gastos", x=mensal["mes_nome"], y=mensal["total_gastos"], marker_color=PALETTE["accent"]))
            fig_rm.add_trace(
                go.Scatter(
                    name="Renda Planejada",
                    x=mensal["mes_nome"],
                    y=mensal["renda_planejada"],
                    mode="lines+markers",
                    line=dict(color=PALETTE["muted"], dash="dot", width=1.8),
                )
            )
            fig_rm.update_layout(barmode="group")
            fig_rm.update_yaxes(tickprefix="R$ ")
            st.plotly_chart(style_plotly(fig_rm, height=350), width="stretch")

        with col_g2:
            render_section_header(f"Gastos Reais por Categoria ({ano_sel})", icon="bars")
            g_plot = gastos_df.copy()
            g_plot["mes_nome"] = g_plot["mes"].map(MESES_NOMES)
            ordem_meses = [MESES_NOMES[m] for m in range(1, 13)]
            fig_st = px.bar(
                g_plot,
                x="mes_nome",
                y="valor",
                color="categoria",
                category_orders={"mes_nome": ordem_meses},
                labels={"mes_nome": "Mês", "valor": "Valor (R$)", "categoria": "Categoria"},
            )
            fig_st.update_yaxes(tickprefix="R$ ")
            st.plotly_chart(style_plotly(fig_st, height=350), width="stretch")

        render_section_header(f"Tabela Completa — Gastos Reais ({ano_sel})", icon="custody")
        tbl_g = matriz.drop(columns=["mes"]).rename(columns={"mes_nome": "Mês", "renda_real": "Renda Real"})
        total_dict = {"Mês": "TOTAL"}
        for col in tbl_g.columns:
            if col != "Mês":
                total_dict[col] = float(tbl_g[col].sum())
        tbl_g_final = pd.concat([tbl_g, pd.DataFrame([total_dict])], ignore_index=True)

        fmt_g = {col: fmt_brl for col in tbl_g_final.columns if col != "Mês"}
        styled_g = style_financial_table(
            tbl_g_final,
            diverging_cols={"Saldo": None},
            tint_cols={"Total de Gastos": (217, 119, 6)},
            formatters=fmt_g,
        )
        st.dataframe(styled_g, width="stretch", hide_index=True)
        if not is_demo_mode():
            render_inline_gastos_table(repo, gastos_df, ano=int(ano_sel), key="inline_gastos_cf")

# ---- ABA 3: CONTROLE (MAIORES GASTOS DESDE 2024) ----
with tab_ctrl:
    st.caption(
        "Histórico consolidado dos maiores gastos documentados (viagens, equipamentos, compras expressivas e "
        "despesas recorrentes principais) versus renda recebida em cada mês."
    )
    res_ctrl = cf["resumo_controle"]
    res_anual = cf["resumo_anual_controle"]

    if res_anual.empty and is_demo_mode():
        st.info("Nenhum resumo anual cadastrado ainda.")
    else:
        c_an1, c_an2 = st.columns([1.15, 1.35])
        with c_an1:
            render_section_header("Comparativo Anual — Recebido vs. Maiores Gastos", icon="bars")
            if not res_anual.empty:
                fig_an = go.Figure()
                fig_an.add_trace(go.Bar(name="Total Recebido", x=res_anual["ano"].astype(str), y=res_anual["total_recebido"], marker_color=PALETTE["primary"]))
                fig_an.add_trace(go.Bar(name="Maiores Gastos", x=res_anual["ano"].astype(str), y=res_anual["total_gasto"], marker_color=PALETTE["accent"]))
                fig_an.update_layout(barmode="group")
                fig_an.update_yaxes(tickprefix="R$ ")
                st.plotly_chart(style_plotly(fig_an, height=320), width="stretch")

                res_an_disp = res_anual.rename(
                    columns={
                        "ano": "Ano",
                        "total_recebido": "Total Recebido",
                        "total_gasto": "Maiores Gastos",
                        "qtd_compras": "Meses c/ Registro",
                        "saldo_anual": "Saldo Anual",
                    }
                )
                styled_an = style_financial_table(
                    res_an_disp,
                    diverging_cols={"Saldo Anual": None},
                    tint_cols={"Maiores Gastos": (217, 119, 6)},
                    formatters={
                        "Ano": lambda a: str(int(a)),
                        "Total Recebido": fmt_brl,
                        "Maiores Gastos": fmt_brl,
                        "Saldo Anual": fmt_brl,
                    },
                )
                st.dataframe(styled_an, width="stretch", hide_index=True)
            else:
                st.info("Nenhum resumo anual cadastrado ainda.")

        with c_an2:
            render_section_header("Detalhe Mensal de Compras por Ano", icon="custody")
            anos_ctrl_opts = sorted(anos_ctrl_disp, reverse=True) if anos_ctrl_disp else [int(ano_sel)]
            ano_ctrl_sel = st.selectbox("Visualizar ano", options=anos_ctrl_opts)
            sub_ctrl = res_ctrl[res_ctrl["ano"] == ano_ctrl_sel].copy() if not res_ctrl.empty else pd.DataFrame()
            if is_demo_mode():
                disp_ctrl = pd.DataFrame(
                    {
                        "Mês": sub_ctrl["mes"].map(MESES_NOMES),
                        "Total Recebido": sub_ctrl["total_recebido"],
                        "Compras / Eventos": sub_ctrl["compras"],
                        "Total Gasto": sub_ctrl["total_gasto"],
                        "Saldo": sub_ctrl["total_recebido"] - sub_ctrl["total_gasto"],
                    }
                )
                tot_ctrl = pd.DataFrame(
                    [
                        {
                            "Mês": "TOTAL",
                            "Total Recebido": float(sub_ctrl["total_recebido"].sum()),
                            "Compras / Eventos": "",
                            "Total Gasto": float(sub_ctrl["total_gasto"].sum()),
                            "Saldo": float((sub_ctrl["total_recebido"] - sub_ctrl["total_gasto"]).sum()),
                        }
                    ]
                )
                styled_ctrl = style_financial_table(
                    pd.concat([disp_ctrl, tot_ctrl], ignore_index=True),
                    diverging_cols={"Saldo": None},
                    tint_cols={"Total Gasto": (217, 119, 6)},
                    formatters={"Total Recebido": fmt_brl, "Total Gasto": fmt_brl, "Saldo": fmt_brl},
                )
                st.dataframe(styled_ctrl, width="stretch", hide_index=True)
            else:
                render_inline_controle_resumo_table(repo, sub_ctrl, ano=int(ano_ctrl_sel), key="inline_ctrl_cf")

# ---- ABA 4: CONFIGURAR & IMPORTAR ----
with tab_edit:
    if is_demo_mode():
        st.info(
            "Modo Demonstração (somente leitura). Faça login no menu lateral para editar orçamento, "
            "metas ou importar planilhas.",
            icon=":material/lock:",
        )
    else:
        e_col1, e_col2 = st.columns(2)

        with e_col1:
            render_section_header("Registrar Renda e Gasto Mensal", icon="settings")
            with st.form("form_gasto_mensal", clear_on_submit=True):
                r1, r2 = st.columns(2)
                ano_in = r1.number_input("Ano", min_value=2020, max_value=2035, value=int(ano_sel), step=1)
                mes_in = r2.selectbox("Mês", options=list(range(1, 13)), format_func=lambda m: MESES_NOMES[m])

                r3, r4 = st.columns(2)
                renda_in = r3.number_input("Renda Real do Mês (R$, 0 p/ manter)", min_value=0.0, value=0.0, format="%.2f")
                cat_in = r4.selectbox(
                    "Categoria de Gasto",
                    options=[
                        "Ações",
                        "Bitcoin",
                        "Reserva de Emergência",
                        "Uso Livre",
                        "Doações",
                        "Educação / Cursos",
                        "Grandes Objetivos",
                        "Transporte",
                        "Viagem",
                    ],
                )
                val_gasto = st.number_input("Valor do Gasto na Categoria (R$)", min_value=0.0, value=0.0, format="%.2f")
                obs_gasto = st.text_input("Observação (opcional)")
                if st.form_submit_button("Salvar Lançamento Mensal", icon=":material/save:", type="primary"):
                    if renda_in > 0:
                        repo.upsert_orcamento_mensal(ano=int(ano_in), mes=int(mes_in), renda_real=renda_in)
                    if val_gasto > 0:
                        repo.upsert_gasto_mensal(
                            ano=int(ano_in),
                            mes=int(mes_in),
                            categoria=cat_in,
                            valor=val_gasto,
                            observacao=obs_gasto,
                            fonte="app_streamlit",
                        )
                    st.cache_data.clear()
                    push_cloud_if_configured(repo)
                    st.success(f"Lançamento salvo para {MESES_NOMES[mes_in]}/{ano_in}.")
                    st.rerun()

            render_section_header("Registrar Compra no Controle Anual", icon="custody")
            with st.form("form_controle_compra", clear_on_submit=True):
                c1, c2 = st.columns(2)
                ano_c = c1.number_input("Ano (Controle)", min_value=2020, max_value=2035, value=int(ano_sel), step=1)
                mes_c = c2.selectbox("Mês (Controle)", options=list(range(1, 13)), format_func=lambda m: MESES_NOMES[m])
                c3, c4 = st.columns(2)
                rec_c = c3.number_input("Total Recebido no Mês (R$)", min_value=0.0, value=0.0, format="%.2f")
                gasto_c = c4.number_input("Total Gasto no Mês (R$)", min_value=0.0, value=0.0, format="%.2f")
                compras_txt = st.text_input("Descrição das Compras / Eventos (ex.: notebook, viagem)")
                if st.form_submit_button("Salvar no Controle Anual", icon=":material/add_circle:", type="primary"):
                    repo.upsert_controle_resumo_mensal(int(ano_c), int(mes_c), rec_c, compras_txt, gasto_c)
                    st.cache_data.clear()
                    push_cloud_if_configured(repo)
                    st.success(f"Resumo atualizado para {MESES_NOMES[mes_c]}/{ano_c}.")
                    st.rerun()

        with e_col2:
            render_section_header("Atualizar Valor em Conta Corrente", icon="deposits")
            with st.form("form_conta_corrente"):
                novo_cc = st.number_input(
                    "Saldo em Conta Corrente (R$)",
                    min_value=0.0,
                    value=float(pat["valor_em_conta_corrente"]),
                    format="%.2f",
                )
                if st.form_submit_button("Atualizar Saldo em Conta", icon=":material/save:", type="primary"):
                    repo.set_saldo_conta("valor_em_conta_corrente", novo_cc)
                    st.cache_data.clear()
                    push_cloud_if_configured(repo)
                    st.success(f"Valor em conta corrente atualizado para {fmt_brl(novo_cc)}.")
                    st.rerun()

            render_section_header(f"Editar Metas Percentuais ({ano_sel})", icon="target")
            metas_atual = cf["metas"]
            cats_padrao = [
                "Investimentos",
                "Uso Livre",
                "Reserva de Emergência",
                "Doações",
                "Educação / Cursos",
                "Grandes Objetivos",
                "Transporte",
            ]
            meta_map_cur = dict(zip(metas_atual["categoria"], metas_atual["percentual"])) if not metas_atual.empty else {}
            with st.form("form_metas_ano"):
                novos_pcts = {}
                for cat in cats_padrao:
                    novos_pcts[cat] = st.number_input(
                        f"{cat} (%)",
                        min_value=0.0,
                        max_value=100.0,
                        value=round(float(meta_map_cur.get(cat, 0.0)) * 100.0, 2),
                        step=1.0,
                    )
                soma_pct = sum(novos_pcts.values())
                st.caption(f"Soma atual das metas: **{soma_pct:.1f}%**")
                if st.form_submit_button("Salvar Metas do Ano", icon=":material/check_circle:", type="primary"):
                    if abs(soma_pct - 100.0) > 0.1:
                        st.error(f"A soma das metas deve ser 100% (atualmente {soma_pct:.1f}%).")
                    else:
                        for cat, pct_val in novos_pcts.items():
                            repo.upsert_orcamento_meta(int(ano_sel), cat, pct_val / 100.0)
                        st.cache_data.clear()
                        push_cloud_if_configured(repo)
                        st.success(f"Metas de {ano_sel} salvas com sucesso!")
                        st.rerun()

            render_section_header("Importar Planilha Controle_Financeiro (.xlsx)", icon="settings")
            up_cf = st.file_uploader("Upload de Controle_Financeiro.xlsx", type=["xlsx"], key="up_cf")
            if up_cf is not None and st.button("Importar Controle Financeiro (Idempotente)", icon=":material/upload_file:"):
                tmp_cf = ROOT / "data" / "imports" / up_cf.name
                tmp_cf.parent.mkdir(parents=True, exist_ok=True)
                tmp_cf.write_bytes(up_cf.getvalue())
                res_cf = migrar_controle_financeiro(tmp_cf, repo)
                st.cache_data.clear()
                push_cloud_if_configured(repo)
                st.success(
                    f"Importado: {res_cf.metas} metas, {res_cf.gastos_registros} gastos e {res_cf.resumos_controle} meses de controle."
                )
                st.rerun()
