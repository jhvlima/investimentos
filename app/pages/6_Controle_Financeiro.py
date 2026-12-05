"""Página 7 — Controle Financeiro Pessoal (Planejado, Gastos Reais e Visão Patrimonial)."""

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
)
from app.components.theme import (  # noqa: E402
    CLASS_COLORS,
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

# Descobre anos disponíveis antes da análise detalhada
cf_init = analisar_controle_financeiro(repo)
anos_disp = cf_init["anos_orcamento"] or [date.today().year]

render_page_header(
    title="Controle Financeiro Pessoal",
    subtitle="Orçamento planejado vs. gastos reais integrado ao patrimônio de investimentos ao vivo (sem IMPORTRANGE).",
    icon="dividends",
    badge="Patrimônio + Orçamento",
)

# Seletor global de ano no topo
c_sel, _ = st.columns([1, 4])
ano_sel = c_sel.selectbox("Ano de referência (Planejado / Gastos Reais)", options=anos_disp, index=0)
cf = analisar_controle_financeiro(repo, ano=ano_sel)

pat = cf["patrimonio"]
mensal = cf["mensal"]
renda_ano = float(mensal["renda_real"].sum())
gasto_ano = float(mensal["total_gastos"].sum())
saldo_ano = renda_ano - gasto_ano

# KPIs superiores unificados
k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Total Investido (4 classes)", fmt_brl(pat["total_investido"]), help="Soma ao vivo de B3, Renda Fixa líquida, EUA e Cripto.")
k2.metric("Valor em Conta Corrente", fmt_brl(pat["valor_em_conta_corrente"]))
k3.metric("Patrimônio Total", fmt_brl(pat["patrimonio_liquido_total"]), help="Total Investido + Valor em Conta Corrente.")
k4.metric(f"Renda Recebida ({ano_sel})", fmt_brl(renda_ano))
k5.metric(f"Total Gasto ({ano_sel})", fmt_brl(gasto_ano), delta=f"Saldo: {fmt_brl(saldo_ano)}")

st.divider()

tab_comp, tab_gastos, tab_ctrl, tab_edit = st.tabs(
    [
        ":material/compare_arrows: Planejado vs. Realizado",
        ":material/receipt_long: Gastos Reais",
        ":material/account_balance_wallet: Controle & Compras",
        ":material/edit_note: Lançar & Configurar",
    ]
)

# ---- ABA 1: PLANEJADO VS REALIZADO ----
with tab_comp:
    comp = cf["comparacao"]
    if comp.empty:
        st.info("Ainda não há orçamento planejado ou gastos reais cadastrados para este ano.")
    else:
        col_c1, col_c2 = st.columns(2)
        with col_c1:
            render_section_header(f"Planejado vs. Realizado por Categoria ({ano_sel})", icon="bars")
            fig_pr = go.Figure()
            fig_pr.add_trace(go.Bar(name="Planejado", x=comp["categoria"], y=comp["planejado"], marker_color="#94A3B8"))
            fig_pr.add_trace(go.Bar(name="Realizado", x=comp["categoria"], y=comp["realizado"], marker_color=PALETTE["primary"]))
            fig_pr.update_layout(barmode="group")
            fig_pr.update_yaxes(tickprefix="R$ ")
            st.plotly_chart(style_plotly(fig_pr, height=360), width="stretch")

        with col_c2:
            render_section_header(f"Renda vs. Gastos Mensais ({ano_sel})", icon="risk")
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
            st.plotly_chart(style_plotly(fig_rm, height=360), width="stretch")

        render_section_header(f"Desvio Orçamentário por Categoria ({ano_sel})", icon="target")
        st.caption(
            "Na comparação anual, gastos em Ações e Bitcoin são agrupados na meta de Investimentos. "
            "Valores positivos em 'Economia / Margem' indicam gasto abaixo do planejado."
        )
        # Para visualização intuitiva: margem = planejado - realizado (exceto Investimentos/Reserva onde gastar mais = bom)
        comp_disp = pd.DataFrame(
            {
                "Categoria": comp["categoria"],
                "Meta (%)": comp["meta_pct"],
                "Real (%)": comp["real_pct"],
                "Planejado (R$)": comp["planejado"],
                "Realizado (R$)": comp["realizado"],
                "Diferença (Real - Plan.)": comp["diferenca"],
                "Desvio (p.p.)": comp["desvio_pct"],
            }
        )
        styled_comp = style_financial_table(
            comp_disp,
            diverging_cols={
                "Diferença (Real - Plan.)": None,
                "Desvio (p.p.)": 0.25,
            },
            tint_cols={"Realizado (R$)": (13, 148, 136)},
            formatters={
                "Meta (%)": fmt_pct,
                "Real (%)": fmt_pct,
                "Planejado (R$)": fmt_brl,
                "Realizado (R$)": fmt_brl,
                "Diferença (Real - Plan.)": fmt_brl,
                "Desvio (p.p.)": lambda v: fmt_pct(v, signed=True),
            },
        )
        st.dataframe(styled_comp, width="stretch", hide_index=True)

# ---- ABA 2: GASTOS REAIS ----
with tab_gastos:
    matriz = cf["matriz_gastos"]
    gastos_df = cf["gastos"]
    if gastos_df.empty:
        st.info("Nenhum gasto mensal registrado para este ano.")
        if not is_demo_mode():
            render_inline_gastos_table(repo, gastos_df, ano=int(ano_sel), key="inline_gastos_cf")
    else:
        render_section_header(f"Distribuição Mensal de Gastos por Categoria ({ano_sel})", icon="bars")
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
        st.plotly_chart(style_plotly(fig_st, height=360), width="stretch")

        render_section_header(f"Tabela Completa — Gastos Reais ({ano_sel})", icon="custody")
        cols_num = [c for c in matriz.columns if c not in ("mes", "mes_nome")]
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

# ---- ABA 3: CONTROLE & COMPRAS (2024..2026) ----
with tab_ctrl:
    res_ctrl = cf["resumo_controle"]
    res_anual = cf["resumo_anual_controle"]

    # Breakdown patrimonial ao vivo (equivalente à tabela superior da aba Controle)
    render_section_header("Composição Patrimonial Ao Vivo", icon="overview")
    pat_rows = pd.DataFrame(
        [
            {"Item": "Ações B3", "Valor": pat["acoes_br"]},
            {"Item": "Renda Fixa (Emergência / Pós-IR)", "Valor": pat["renda_fixa"]},
            {"Item": "Ações EUA (BRL)", "Valor": pat["acoes_eua"]},
            {"Item": "Cripto (Líquido)", "Valor": pat["cripto"]},
            {"Item": "Valor em Conta Corrente", "Valor": pat["valor_em_conta_corrente"]},
            {"Item": "TOTAL GERAL", "Valor": pat["patrimonio_liquido_total"]},
        ]
    )
    pat_rows["Participação"] = (
        pat_rows["Valor"] / pat["patrimonio_liquido_total"] if pat["patrimonio_liquido_total"] > 0 else 0.0
    )
    pat_rows.loc[pat_rows["Item"] == "TOTAL GERAL", "Participação"] = 1.0

    col_p1, col_p2 = st.columns([1.2, 1.3])
    with col_p1:
        styled_pat = style_financial_table(
            pat_rows,
            tint_cols={"Valor": (13, 148, 136)},
            formatters={"Valor": fmt_brl, "Participação": fmt_pct},
        )
        st.dataframe(styled_pat, width="stretch", hide_index=True)

    with col_p2:
        # Auditoria de Fluxo (Recebido vs. Saídas Conhecidas vs. Desconhecidas)
        anos_ctrl_disp = cf["anos_controle"]
        anos_aud_sel = st.multiselect(
            "Anos incluídos na Auditoria de Fluxo",
            options=anos_ctrl_disp,
            default=anos_ctrl_disp,
            help="Na planilha original, a fórmula somava apenas 2024+2025; aqui você escolhe exatamente quais anos auditar.",
        )
        cf_aud = analisar_controle_financeiro(repo, ano=ano_sel, anos_auditoria=anos_aud_sel)
        aud = cf_aud["auditoria"]

        a1, a2 = st.columns(2)
        a1.metric("Total Recebido (anos sel.)", fmt_brl(aud["total_recebido"]))
        a2.metric("Gastos Registrados (anos sel.)", fmt_brl(aud["total_gasto_registrado"]))
        a3, a4 = st.columns(2)
        a3.metric("Saídas Conhecidas (Patr. + Gastos)", fmt_brl(aud["saidas_conhecidas"]))
        a4.metric("Diferença / Não Rastreado", fmt_brl(aud["saidas_desconhecidas"]))

    if not res_anual.empty or not is_demo_mode():
        st.divider()
        c_an1, c_an2 = st.columns([1.15, 1.35])
        with c_an1:
            render_section_header("Comparativo Anual — Recebido vs. Gasto", icon="bars")
            if not res_anual.empty:
                fig_an = go.Figure()
                fig_an.add_trace(go.Bar(name="Total Recebido", x=res_anual["ano"].astype(str), y=res_anual["total_recebido"], marker_color=PALETTE["primary"]))
                fig_an.add_trace(go.Bar(name="Total Gasto", x=res_anual["ano"].astype(str), y=res_anual["total_gasto"], marker_color=PALETTE["accent"]))
                fig_an.update_layout(barmode="group")
                fig_an.update_yaxes(tickprefix="R$ ")
                st.plotly_chart(style_plotly(fig_an, height=320), width="stretch")
            else:
                st.info("Nenhum resumo anual cadastrado ainda.")

        with c_an2:
            render_section_header("Detalhe Mensal de Compras por Ano", icon="custody")
            anos_ctrl_opts = sorted(cf["anos_controle"], reverse=True) if cf["anos_controle"] else [int(ano_sel)]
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

# ---- ABA 4: LANÇAR & CONFIGURAR ----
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
