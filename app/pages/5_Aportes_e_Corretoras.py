"""Página 6 — Controle de Aportes às Corretoras (Rico, Inter/Avenue, BitBank) e Saldo em Caixa."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import sys

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.components.auth import is_demo_mode  # noqa: E402
from app.components.inline_entry import render_inline_aportes_table  # noqa: E402
from app.components.theme import (  # noqa: E402
    PALETTE,
    apply_page_style,
    fmt_brl,
    fmt_pct,
    fmt_usd,
    get_repo,
    push_cloud_if_configured,
    render_page_header,
    render_section_header,
    render_sidebar_brand,
    style_financial_table,
    style_plotly,
)
from carteira.engine import consolidar_carteira, construir_serie_patrimonial  # noqa: E402

st.set_page_config(
    page_title="Portfolio Studio — Aportes & Corretoras",
    page_icon=":material/account_balance:",
    layout="wide",
)
apply_page_style()

repo = get_repo()
cons = consolidar_carteira(repo)
aportes = repo.get_aportes_caixa()
tot = cons["totais"]

render_sidebar_brand(
    meta=repo.get_metadados(),
    cdi_data=cons["rf_resumo"].get("cdi_ultima_data"),
    usdbrl=cons["eua_resumo"].get("usdbrl_atual"),
)

render_page_header(
    title="Controle de Aportes às Corretoras",
    subtitle="Fluxo de transferências para Rico, Inter/Avenue e BitBank, saldo em conta e retorno real sobre o capital aportado.",
    icon="deposits",
    badge="Fluxo de caixa",
)

# ---- KPIs PRINCIPAIS (DESTAQUE RICO) ----
ap_rico = aportes[aportes["classe"] == "ACAO_BR"] if not aportes.empty else pd.DataFrame()
total_rico = float(ap_rico["valor_brl"].sum()) if not ap_rico.empty else 0.0
saldo_rico = float(tot.get("saldo_conta_b3", 0.0))
acoes_b3_val = float(cons["b3"]["valor_atual"].sum()) if not cons["b3"].empty else 0.0
carteira_rico = acoes_b3_val + saldo_rico
lucro_aporte_rico = carteira_rico - total_rico
rent_aporte_rico = (carteira_rico / total_rico - 1.0) if total_rico > 0 else 0.0

render_section_header("Resumo — Corretora Rico (Ações B3)", icon="deposits")
k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Total Aportado (Rico)", fmt_brl(total_rico), delta=f"{len(ap_rico)} transferências")
k2.metric("Ações em Custódia (B3)", fmt_brl(acoes_b3_val))
k3.metric("Saldo em Conta (Rico)", fmt_brl(saldo_rico))
k4.metric("Carteira Total na Rico", fmt_brl(carteira_rico), help="Ações B3 atuais + Saldo em conta na corretora.")
k5.metric("Lucro do Aporte (Rico)", fmt_brl(lucro_aporte_rico), delta=fmt_pct(rent_aporte_rico, signed=True))

st.divider()

# ---- FILTRO + TABELA DE APORTES + GRÁFICO ACUMULADO ----
col_tab, col_chart = st.columns([1.15, 1.35])

with col_tab:
    render_section_header("Histórico de Aportes", icon="custody")
    corretoras_unicas = sorted(
        {c for c in (aportes["corretora"].tolist() if not aportes.empty else []) if c}
    )
    filtro_corr = st.selectbox(
        "Filtrar por Corretora",
        options=["Todas"] + corretoras_unicas,
        index=(corretoras_unicas.index("Rico") + 1) if "Rico" in corretoras_unicas else 0,
    )

    if aportes.empty:
        if is_demo_mode():
            st.info("Nenhum aporte registrado ainda.")
        else:
            render_inline_aportes_table(repo, pd.DataFrame(), filtro_corr="Todas", key="inline_aportes")
    else:
        ap_vis = aportes if filtro_corr == "Todas" else aportes[aportes["corretora"] == filtro_corr]
        if is_demo_mode():
            soma_vis = float(ap_vis["valor_brl"].sum())
            soma_usd = float(ap_vis["valor_usd"].fillna(0.0).sum())

            disp_ap = pd.DataFrame(
                {
                    "ID": ap_vis["id"].astype(str),
                    "Data": ap_vis["data"].dt.strftime("%d/%m/%Y"),
                    "Corretora": ap_vis["corretora"],
                    "Classe": ap_vis["classe"],
                    "Valor (R$)": ap_vis["valor_brl"],
                    "Valor (US$)": ap_vis["valor_usd"],
                    "VET": ap_vis["cambio_vet"],
                }
            )
            linha_total = pd.DataFrame(
                [
                    {
                        "ID": "—",
                        "Data": "TOTAL",
                        "Corretora": filtro_corr,
                        "Classe": f"{len(ap_vis)} aportes",
                        "Valor (R$)": soma_vis,
                        "Valor (US$)": soma_usd if soma_usd > 0 else None,
                        "VET": None,
                    }
                ]
            )
            disp_final = pd.concat([disp_ap, linha_total], ignore_index=True)

            cols_show = ["ID", "Data", "Corretora", "Classe", "Valor (R$)"]
            if soma_usd > 0:
                cols_show += ["Valor (US$)", "VET"]

            styled_ap = style_financial_table(
                disp_final[cols_show],
                tint_cols={"Valor (R$)": (46, 160, 107)},
                formatters={
                    "Valor (R$)": fmt_brl,
                    "Valor (US$)": fmt_usd,
                    "VET": lambda x: f"R$ {x:.4f}" if pd.notna(x) else "—",
                },
            )
            st.dataframe(styled_ap, width="stretch", hide_index=True)
        else:
            render_inline_aportes_table(repo, ap_vis, filtro_corr=filtro_corr, key="inline_aportes")

with col_chart:
    render_section_header("Aportes Acumulados vs. Patrimônio (B3)", icon="risk")
    if not ap_rico.empty:
        serie, _ = construir_serie_patrimonial(repo)
        ap_cum = ap_rico.sort_values("data").copy()
        ap_cum["acumulado"] = ap_cum["valor_brl"].cumsum()

        fig_ap = go.Figure()
        fig_ap.add_trace(
            go.Scatter(
                x=ap_cum["data"],
                y=ap_cum["acumulado"],
                name="Aportes Acumulados (Rico)",
                mode="lines+markers",
                line=dict(shape="hv", color=PALETTE["muted"], width=2.2, dash="dash"),
                marker=dict(size=7),
            )
        )
        if not serie.empty:
            fig_ap.add_trace(
                go.Scatter(
                    x=serie["data"],
                    y=serie["acoes_br"],
                    name="Ações B3 (Valor de Mercado)",
                    mode="lines",
                    line=dict(color=PALETTE["primary"], width=2.2),
                )
            )
        fig_ap.update_yaxes(tickprefix="R$ ", separatethousands=True)
        st.plotly_chart(style_plotly(fig_ap, height=340), width="stretch")

    if not aportes.empty:
        render_section_header("Total Aportado por Corretora", icon="bars")
        res_corr = (
            aportes.groupby(["corretora", "classe"], as_index=False)
            .agg(aportes=("id", "count"), total_brl=("valor_brl", "sum"), total_usd=("valor_usd", "sum"))
            .sort_values("total_brl", ascending=False)
        )
        res_corr = res_corr.rename(
            columns={
                "corretora": "Corretora",
                "classe": "Classe",
                "aportes": "Qtd. Aportes",
                "total_brl": "Total (R$)",
                "total_usd": "Total (US$)",
            }
        )
        styled_rc = style_financial_table(
            res_corr,
            tint_cols={"Total (R$)": (13, 148, 136)},
            formatters={"Total (R$)": fmt_brl, "Total (US$)": lambda v: fmt_usd(v) if v and v > 0 else "—"},
        )
        st.dataframe(styled_rc, width="stretch", hide_index=True)

st.divider()

# ---- CADASTRO DE NOVO APORTE & ATUALIZAÇÃO DE SALDO EM CONTA ----
if is_demo_mode():
    st.info(
        "Modo Demonstração (somente leitura). Faça login no menu lateral para registrar aportes "
        "ou alterar o saldo em conta.",
        icon=":material/lock:",
    )
else:
    c_form1, c_form2 = st.columns([1.4, 1.0])

    with c_form1:
        render_section_header("Registrar Novo Aporte à Corretora", icon="deposits")
        with st.form("form_novo_aporte", clear_on_submit=True):
            f1, f2, f3 = st.columns(3)
            dt_ap = f1.date_input("Data do Aporte", value=date.today())
            corretora_sel = f2.selectbox("Corretora", ["Rico", "Inter / Avenue", "BitBank", "PicPay", "Outra"])
            corretora_custom = f3.text_input("Nome (se 'Outra')", value="")

            g1, g2, g3 = st.columns(3)
            classe_default_idx = {"Rico": 0, "Inter / Avenue": 1, "BitBank": 2, "PicPay": 3}.get(corretora_sel, 0)
            classe_ap = g1.selectbox("Classe Destino", ["ACAO_BR", "ACAO_EUA", "CRIPTO", "RENDA_FIXA"], index=classe_default_idx)
            valor_brl_ap = g2.number_input("Valor Transferido (R$)", min_value=0.01, value=250.0, format="%.2f")
            taxas_ap = g3.number_input("Taxas / IOF (R$, opcional)", min_value=0.0, value=0.0, format="%.2f")

            h1, h2 = st.columns(2)
            valor_usd_ap = h1.number_input("Valor em Dólar (US$, só para remessa EUA)", min_value=0.0, value=0.0, format="%.2f")
            obs_ap = h2.text_input("Observação (opcional)", value="")

            if st.form_submit_button("Salvar Aporte", icon=":material/add_circle:", type="primary"):
                corr_final = corretora_custom.strip() if corretora_sel == "Outra" else corretora_sel
                usd_opt = valor_usd_ap if valor_usd_ap > 0 else None
                vet_opt = ((valor_brl_ap + taxas_ap) / usd_opt) if usd_opt else None
                ok = repo.insert_aporte_caixa(
                    data=dt_ap.isoformat(),
                    classe=classe_ap,
                    corretora=corr_final or "Rico",
                    valor_brl=valor_brl_ap + (taxas_ap if usd_opt else 0.0),
                    valor_usd=usd_opt,
                    cambio_vet=vet_opt,
                    taxas_brl=taxas_ap,
                    observacao=obs_ap,
                )
                if ok:
                    st.cache_data.clear()
                    push_cloud_if_configured(repo)
                    st.success(f"Aporte de {fmt_brl(valor_brl_ap)} na corretora {corr_final} registrado!")
                    st.rerun()
                else:
                    st.warning("Um aporte idêntico já está registrado.")

    with c_form2:
        render_section_header("Atualizar Saldo em Conta (Rico)", icon="dividends")
        with st.form("form_saldo_conta"):
            novo_saldo = st.number_input(
                "Saldo disponível em conta na Rico (R$)",
                min_value=0.0,
                value=saldo_rico,
                format="%.2f",
                help="Usado para calcular 'Carteira Total na Rico' e 'Lucro sobre Aportes'.",
            )
            if st.form_submit_button("Atualizar Saldo em Conta", icon=":material/save:", type="primary"):
                repo.set_saldo_conta("saldo_conta_b3", novo_saldo)
                st.cache_data.clear()
                push_cloud_if_configured(repo)
                st.success(f"Saldo em conta atualizado para {fmt_brl(novo_saldo)}.")
                st.rerun()

        if not aportes.empty:
            with st.expander("Remover aporte lançado por engano", icon=":material/delete:"):
                opcoes_del = [
                    f"#{r.id} | {r.data.strftime('%d/%m/%Y')} | {r.corretora} | {fmt_brl(r.valor_brl)}"
                    for r in aportes.itertuples(index=False)
                ]
                sel_del = st.selectbox("Selecione o aporte", options=opcoes_del)
                id_del = int(aportes.iloc[opcoes_del.index(sel_del)]["id"])
                if st.button("Remover aporte selecionado", icon=":material/delete:"):
                    if repo.delete_aporte_caixa(id_del):
                        st.cache_data.clear()
                        push_cloud_if_configured(repo)
                        st.success(f"Aporte #{id_del} removido.")
                        st.rerun()
