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
    load_cell_formulas,
    render_formula_bar,
    render_fx_placeholder,
    render_inline_gastos_table,
    render_inline_renda_real_table,
    render_sheets_planejamento_mensal,
    render_text_cell_bar,
    resolve_clicked_cell,
    save_gasto_cell,
    save_inline_renda_real,
    save_nota_mensal,
)
from app.components.theme import (  # noqa: E402
    PALETTE,
    apply_page_style,
    fmt_brl,
    fmt_num_br,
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
anos_disp = cf_init["anos_disponiveis"] or [date.today().year]
anos_aud_opcoes = sorted(anos_disp)

render_page_header(
    title="Controle Financeiro Pessoal",
    subtitle=(
        "Visão unificada do patrimônio investido, auditoria histórica (desde 2024), "
        "Planejado e planilha única de Gastos Reais."
    ),
    icon="dividends",
    badge="Patrimônio · Fluxo · Orçamento",
)

# ---- PAINEL PRINCIPAL: AUDITORIA HISTÓRICA + PATRIMÔNIO POR ATIVO E CONTAS ----
anos_aud_sel = (
    st.session_state.get("aud_anos_controle_sel")
    if "aud_anos_controle_sel" in st.session_state
    else anos_aud_opcoes
)
# Limpa seleção caso o banco tenha mudado (ex.: alternância Demo -> Privado)
anos_aud_valid = [a for a in (anos_aud_sel or []) if a in anos_aud_opcoes] or anos_aud_opcoes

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
    "Gastos Documentados",
    fmt_brl(aud["total_gasto_registrado"]),
    delta=f"Período: {anos_sel_lbl}",
    help="Soma dos gastos de consumo documentados (excluindo aportes em Ações, Bitcoin e Reserva, que já compõem o Patrimônio Total).",
)
k4.metric(
    "Saídas Conhecidas",
    fmt_brl(aud["saidas_conhecidas"]),
    help="Patrimônio Total (Ativos + Conta Corrente) + Gastos Documentados (Consumo).",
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
    if anos_aud_opcoes:
        anos_sel_widget = st.multiselect(
            "Anos incluídos na Auditoria de Fluxo",
            options=anos_aud_opcoes,
            default=anos_aud_valid,
            key="aud_anos_controle_sel",
            help="Consolida renda real e gastos de consumo documentados desde 2024.",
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
                name="Gastos Doc. (Consumo)",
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
        st.info("Cadastre ou importe o histórico anual na aba Gastos Reais para auditar seu fluxo.")

st.divider()

# Seletor de ano para as abas Planejado e Gastos Reais
c_sel, c_info = st.columns([1.2, 3.8])
ano_sel = c_sel.selectbox("Ano de referência (Planejado / Gastos Reais)", options=anos_disp, index=0)
cf = analisar_controle_financeiro(repo, ano=int(ano_sel), anos_auditoria=aud["anos"] if anos_aud_opcoes else None)

mensal = cf["mensal"]
metas = cf["metas"]
comp = cf["comparacao"]
res_anual_top = cf["resumo_anual_controle"]
row_ano_res = (
    res_anual_top[res_anual_top["ano"] == int(ano_sel)].iloc[0]
    if not res_anual_top.empty and int(ano_sel) in res_anual_top["ano"].values
    else None
)
renda_ano_real = float(row_ano_res["total_recebido"]) if row_ano_res is not None else float(mensal["renda_real"].sum())
invest_ano_real = float(row_ano_res["total_investido"]) if row_ano_res is not None else float(mensal["total_investido_mes"].sum())
consumo_ano_real = float(row_ano_res["total_consumo"]) if row_ano_res is not None else float(mensal["total_gastos"].sum() - invest_ano_real)
gasto_ano_total = float(row_ano_res["total_gasto"]) if row_ano_res is not None else float(mensal["total_gastos"].sum())
c_info.caption(
    f"Resumo de **{ano_sel}**: Renda Real **{fmt_brl(renda_ano_real)}** · "
    f"Investido **{fmt_brl(invest_ano_real)}** · "
    f"Gastos de Consumo **{fmt_brl(consumo_ano_real)}** · "
    f"Saldo **{fmt_brl(renda_ano_real - gasto_ano_total)}**."
)

tab_plan, tab_gastos, tab_edit = st.tabs(
    [
        ":material/calendar_month: Planejado",
        ":material/receipt_long: Gastos Reais",
        ":material/edit_note: Configurar & Importar",
    ]
)

# ---- ABA 1: PLANEJADO ----
with tab_plan:
    if metas.empty:
        st.info(
            f"Em {ano_sel} não há metas percentuais cadastradas — acompanhe o histórico unificado na aba Gastos Reais."
        )
    else:
        mat_p = cf["matriz_planejado"]
        metas_ord = metas.sort_values("percentual", ascending=False).copy()
        renda_base_total = float(mat_p["renda_base"].sum())

        col_res, col_donut = st.columns([1.35, 1.0])
        with col_res:
            render_section_header(f"Resumo Anual Planejado — Renda Variável ({ano_sel})", icon="target")
            res_plan_rows = []
            for rm in metas_ord.itertuples(index=False):
                cat_n = str(rm.categoria)
                pct = float(rm.percentual)
                tot_cat = float(mat_p[cat_n].sum()) if cat_n in mat_p.columns else (renda_base_total * pct)
                res_plan_rows.append(
                    {
                        "Categoria": cat_n,
                        "Meta (%)": pct,
                        "Total no Ano (R$)": tot_cat,
                        "Média Mensal (R$)": tot_cat / 12.0,
                    }
                )
            res_plan_df = pd.DataFrame(res_plan_rows)
            tot_plan_summary = pd.DataFrame(
                [
                    {
                        "Categoria": "TOTAL",
                        "Meta (%)": float(res_plan_df["Meta (%)"].sum()),
                        "Total no Ano (R$)": float(res_plan_df["Total no Ano (R$)"].sum()),
                        "Média Mensal (R$)": float(res_plan_df["Média Mensal (R$)"].sum()),
                    }
                ]
            )
            styled_res_plan = style_financial_table(
                pd.concat([res_plan_df, tot_plan_summary], ignore_index=True),
                tint_cols={"Total no Ano (R$)": (13, 148, 136)},
                formatters={
                    "Meta (%)": fmt_pct,
                    "Total no Ano (R$)": fmt_num_br,
                    "Média Mensal (R$)": fmt_num_br,
                },
            )
            st.dataframe(styled_res_plan, width="stretch", hide_index=True)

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

        render_section_header(f"Planejamento Mensal — Renda Variável por Mês ({ano_sel})", icon="bars")
        render_sheets_planejamento_mensal(repo, mensal, metas, ano=int(ano_sel), key="inline_plan_mensal")

        renda_pos = mensal.loc[mensal["renda_planejada"] > 0, "renda_planejada"]
        if renda_pos.empty:
            renda_pos = mensal.loc[mensal["renda_real"] > 0, "renda_real"]
        renda_sim_default = float(renda_pos.mean()) if not renda_pos.empty else 5000.0
        with st.expander("Simular um mês avulso (qualquer renda)", icon=":material/calculate:", expanded=False):
            renda_sim = st.number_input(
                "Simular renda mensal (R$)",
                min_value=0.0,
                value=round(renda_sim_default, 2),
                step=100.0,
                format="%.2f",
                key=f"sim_renda_{ano_sel}",
            )
            sim_df = pd.DataFrame(
                {
                    "Categoria": metas_ord["categoria"],
                    "Meta (%)": metas_ord["percentual"],
                    "Valor no Mês (R$)": metas_ord["percentual"] * renda_sim,
                }
            )
            st.dataframe(
                style_financial_table(
                    sim_df,
                    tint_cols={"Valor no Mês (R$)": (13, 148, 136)},
                    formatters={"Meta (%)": fmt_pct, "Valor no Mês (R$)": fmt_num_br},
                ),
                width="stretch",
                hide_index=True,
            )

        if not is_demo_mode():
            with st.expander(f"Iniciar planejamento de um novo ano", icon=":material/add_circle:", expanded=False):
                c_ny1, c_ny2 = st.columns([1, 1])
                novo_ano = c_ny1.number_input(
                    "Novo ano",
                    min_value=2024,
                    max_value=2035,
                    value=int(max(anos_disp)) + 1,
                    step=1,
                    key="novo_ano_plan_input",
                )
                renda_ini_ny = c_ny2.number_input(
                    "Renda inicial padrão para os 12 meses (R$)",
                    min_value=0.0,
                    value=round(renda_sim_default, 2),
                    step=100.0,
                    format="%.2f",
                    key="novo_ano_renda_ini",
                )
                if st.button("Criar planejamento do novo ano", icon=":material/check_circle:", type="primary"):
                    for rm in metas_ord.itertuples(index=False):
                        repo.upsert_orcamento_meta(int(novo_ano), str(rm.categoria), float(rm.percentual))
                    for m_idx in range(1, 13):
                        repo.upsert_orcamento_mensal(int(novo_ano), m_idx, renda_planejada=float(renda_ini_ny))
                    st.cache_data.clear()
                    push_cloud_if_configured(repo)
                    st.success(f"Ano {int(novo_ano)} criado! Selecione {int(novo_ano)} acima para ajustar cada mês.")
                    st.rerun()

    if not comp.empty:
        st.divider()
        render_section_header(f"Planejado vs. Realizado ({ano_sel})", icon="target")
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
                    "Planejado (R$)": fmt_num_br,
                    "Realizado (R$)": fmt_num_br,
                    "Diferença": fmt_num_br,
                    "Desvio (p.p.)": lambda v: fmt_pct(v, signed=True),
                },
            )
            st.dataframe(styled_comp, width="stretch", hide_index=True)

# ---- ABA 2: GASTOS REAIS (PLANILHA ÚNICA) ----
with tab_gastos:
    mat_u = cf["matriz_unificada"]
    gastos_df = cf["gastos"]
    res_anual = cf["resumo_anual_controle"]

    render_section_header(f"Planilha Única de Gastos Reais ({ano_sel})", icon="custody")
    tbl_u = mat_u.drop(columns=["mes"]).rename(
        columns={"mes_nome": "Mês", "renda_real": "Renda Real"}
    )
    tbl_u["Notas / Compras"] = tbl_u["Notas / Compras"].replace("", "—")

    total_dict: dict[str, object] = {"Mês": "TOTAL", "Notas / Compras": "—"}
    for col in tbl_u.columns:
        if col not in ("Mês", "Notas / Compras"):
            total_dict[col] = float(tbl_u[col].sum())
    tbl_u_final = pd.concat([tbl_u, pd.DataFrame([total_dict])], ignore_index=True)

    fmt_u = {
        col: fmt_num_br
        for col in tbl_u_final.columns
        if col not in ("Mês", "Notas / Compras")
    }
    styled_u = style_financial_table(
        tbl_u_final,
        diverging_cols={"Saldo": None},
        tint_cols={"Total Gastos": (217, 119, 6)},
        formatters=fmt_u,
    )
    fx_u_slot = st.container()
    ev_u = st.dataframe(
        styled_u,
        width="stretch",
        hide_index=True,
        on_select="rerun",
        selection_mode="single-cell",
        key=f"tbl_unif_sel_{ano_sel}",
    )
    clicked_u = resolve_clicked_cell(ev_u, tbl_u_final.columns)
    formulas_u = load_cell_formulas(repo)
    with fx_u_slot:
        if clicked_u is None:
            render_fx_placeholder()
        else:
            r_idx, c_name = clicked_u
            if r_idx < 0 or r_idx >= len(tbl_u_final) or c_name == "Mês":
                render_fx_placeholder()
            else:
                r_lbl = str(tbl_u_final.iloc[r_idx]["Mês"])
                if r_idx == len(tbl_u_final) - 1:
                    if c_name == "Notas / Compras":
                        render_fx_placeholder()
                    else:
                        render_formula_bar(
                            repo,
                            cell_label=f"{r_lbl}/{ano_sel} · {c_name}",
                            value=float(tbl_u_final.iloc[r_idx][c_name]),
                            cell_key=None,
                            formulas=formulas_u,
                            derived_formula="SOMA(Janeiro..Dezembro)",
                            on_save_expr=None,
                            bar_key="fx_unif_cf",
                        )
                else:
                    u_row = mat_u.iloc[r_idx]
                    m_num = int(u_row["mes"])
                    nota_cur = str(u_row["Notas / Compras"] or "")

                    if c_name == "Notas / Compras":
                        render_text_cell_bar(
                            repo,
                            cell_label=f"{r_lbl}/{ano_sel} · Notas / Compras",
                            current_text=nota_cur,
                            on_save_text=lambda txt, m=m_num: save_nota_mensal(
                                repo,
                                ano=int(ano_sel),
                                mes=m,
                                texto=txt,
                            ),
                            bar_key="fx_unif_cf",
                        )
                    elif c_name == "Renda Real":
                        render_formula_bar(
                            repo,
                            cell_label=f"{r_lbl}/{ano_sel} · Renda Real",
                            value=float(tbl_u_final.iloc[r_idx]["Renda Real"]),
                            cell_key=f"renda_real:{int(ano_sel)}:{m_num}",
                            formulas=formulas_u,
                            on_save_expr=lambda expr, m_lbl=r_lbl: save_inline_renda_real(
                                repo,
                                [{"Mês": m_lbl, "Renda Real (R$)": expr}],
                                ano=int(ano_sel),
                            ),
                            bar_key="fx_unif_cf",
                        )
                    elif c_name == "Total Gastos":
                        render_formula_bar(
                            repo,
                            cell_label=f"{r_lbl}/{ano_sel} · Total Gastos",
                            value=float(tbl_u_final.iloc[r_idx]["Total Gastos"]),
                            cell_key=None,
                            formulas=formulas_u,
                            derived_formula="SOMA das categorias do mês",
                            on_save_expr=None,
                            bar_key="fx_unif_cf",
                        )
                    elif c_name == "Saldo":
                        rec_m = float(tbl_u_final.iloc[r_idx]["Renda Real"])
                        tot_g_m = float(tbl_u_final.iloc[r_idx]["Total Gastos"])
                        render_formula_bar(
                            repo,
                            cell_label=f"{r_lbl}/{ano_sel} · Saldo",
                            value=float(tbl_u_final.iloc[r_idx]["Saldo"]),
                            cell_key=None,
                            formulas=formulas_u,
                            derived_formula=f"{fmt_brl(rec_m)} - {fmt_brl(tot_g_m)}",
                            on_save_expr=None,
                            bar_key="fx_unif_cf",
                        )
                    else:
                        target_cat = "Uso Livre" if c_name == "Gastos Registrados" else c_name
                        render_formula_bar(
                            repo,
                            cell_label=f"{r_lbl}/{ano_sel} · {c_name}",
                            value=float(tbl_u_final.iloc[r_idx][c_name]),
                            cell_key=f"gasto:{int(ano_sel)}:{m_num}:{target_cat}",
                            formulas=formulas_u,
                            on_save_expr=lambda expr, m=m_num, cat=target_cat: save_gasto_cell(
                                repo,
                                ano=int(ano_sel),
                                mes=m,
                                categoria=cat,
                                expr=expr,
                            ),
                            bar_key="fx_unif_cf",
                        )

    col_g1, col_g2 = st.columns(2)
    with col_g1:
        render_section_header(f"Renda Real vs. Total Gastos ({ano_sel})", icon="risk")
        fig_rm = go.Figure()
        fig_rm.add_trace(go.Bar(name="Renda Real", x=mat_u["mes_nome"], y=mat_u["renda_real"], marker_color=PALETTE["secondary"]))
        fig_rm.add_trace(go.Bar(name="Total Gastos", x=mat_u["mes_nome"], y=mat_u["Total Gastos"], marker_color=PALETTE["accent"]))
        fig_rm.update_layout(barmode="group")
        fig_rm.update_yaxes(tickprefix="R$ ")
        st.plotly_chart(style_plotly(fig_rm, height=340), width="stretch")

    with col_g2:
        if not gastos_df.empty:
            render_section_header(f"Composição dos Gastos por Categoria ({ano_sel})", icon="bars")
            g_plot = gastos_df[gastos_df["valor"] > 0].copy()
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
            st.plotly_chart(style_plotly(fig_st, height=340), width="stretch")
        elif not res_anual.empty:
            render_section_header("Comparativo Anual — Renda Real vs. Total Gastos", icon="bars")
            fig_an = go.Figure()
            fig_an.add_trace(go.Bar(name="Renda Real", x=res_anual["ano"].astype(str), y=res_anual["total_recebido"], marker_color=PALETTE["primary"]))
            fig_an.add_trace(go.Bar(name="Total Gastos", x=res_anual["ano"].astype(str), y=res_anual["total_gasto"], marker_color=PALETTE["accent"]))
            fig_an.update_layout(barmode="group")
            fig_an.update_yaxes(tickprefix="R$ ")
            st.plotly_chart(style_plotly(fig_an, height=340), width="stretch")
        else:
            st.info("Nenhum gasto por categoria registrado para este ano.")

    if not res_anual.empty:
        with st.expander("Comparativo Histórico Anual (Desde 2024)", icon=":material/history:"):
            c_h1, c_h2 = st.columns([1.2, 1.0])
            with c_h1:
                fig_an_h = go.Figure()
                fig_an_h.add_trace(go.Bar(name="Renda Real", x=res_anual["ano"].astype(str), y=res_anual["total_recebido"], marker_color=PALETTE["primary"]))
                fig_an_h.add_trace(go.Bar(name="Total Alocado", x=res_anual["ano"].astype(str), y=res_anual["total_gasto"], marker_color=PALETTE["accent"]))
                fig_an_h.update_layout(barmode="group")
                fig_an_h.update_yaxes(tickprefix="R$ ")
                st.plotly_chart(style_plotly(fig_an_h, height=280), width="stretch")
            with c_h2:
                res_an_disp = pd.DataFrame(
                    {
                        "Ano": res_anual["ano"],
                        "Renda Real": res_anual["total_recebido"],
                        "Investido": res_anual["total_investido"],
                        "Gastos Consumo": res_anual["total_consumo"],
                        "Total Alocado": res_anual["total_gasto"],
                        "Saldo Anual": res_anual["saldo_anual"],
                    }
                )
                styled_an = style_financial_table(
                    res_an_disp,
                    diverging_cols={"Saldo Anual": None},
                    tint_cols={"Total Alocado": (217, 119, 6)},
                    formatters={
                        "Ano": lambda a: str(int(a)),
                        "Renda Real": fmt_num_br,
                        "Investido": fmt_num_br,
                        "Gastos Consumo": fmt_num_br,
                        "Total Alocado": fmt_num_br,
                        "Saldo Anual": fmt_num_br,
                    },
                )
                st.dataframe(styled_an, width="stretch", hide_index=True)

    if not is_demo_mode():
        st.divider()
        render_inline_gastos_table(repo, gastos_df, ano=int(ano_sel), key="inline_gastos_cf")
        with st.expander(f"Editar Renda Real em Lote ({ano_sel})", icon=":material/payments:"):
            render_inline_renda_real_table(repo, mensal, ano=int(ano_sel), key="inline_renda_real")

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
                        "Uso Livre",
                        "Ações",
                        "Bitcoin",
                        "Reserva de Emergência",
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
