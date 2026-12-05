"""Página 5 — Lançamentos Manuais, Importação de Extrato B3 e Sincronização."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import sys

import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.components.auth import is_demo_mode  # noqa: E402
from app.components.theme import (  # noqa: E402
    _get_streamlit_turso_config,
    apply_page_style,
    ensure_cloud_synced,
    fmt_brl,
    get_repo,
    push_cloud_if_configured,
    render_page_header,
    render_section_header,
    render_sidebar_brand,
)
from carteira.engine import consolidar_carteira  # noqa: E402
from carteira.ingest import importar_extrato_b3, migrar_planilha_drive, preview_extrato_b3  # noqa: E402
from carteira.market import sync_indices_bcb, sync_precos_yahoo  # noqa: E402

st.set_page_config(
    page_title="Portfolio Studio — Lançamentos & Importação",
    page_icon=":material/tune:",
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
    title="Lançamentos, Importação B3 & Sincronização",
    subtitle="Cadastre novas operações, importe extratos oficiais da B3 sem duplicatas e atualize cotações e CDI.",
    icon="settings",
    badge="Somente leitura (Demo)" if is_demo_mode() else "SQLite local",
)

if is_demo_mode():
    st.info(
        "Modo Demonstração (somente leitura). Faça login no menu lateral para registrar operações, "
        "importar extratos da B3 ou sincronizar cotações.",
        icon=":material/lock:",
    )
    st.stop()

tab_op, tab_rf, tab_b3, tab_sync = st.tabs(
    [
        ":material/add_circle: Operação (B3 / EUA / Cripto)",
        ":material/savings: Renda Fixa / Resgate",
        ":material/upload_file: Importar Extrato B3 (.xlsx)",
        ":material/sync: Sincronizar Mercado",
    ]
)

# ---- ABA 1: NOVA OPERAÇÃO ----
with tab_op:
    render_section_header("Cadastrar Compra, Venda ou Transferência", icon="custody")
    ativos_df = repo.get_ativos()
    modo_ativo = st.radio("Ativo", ["Selecionar existente", "Cadastrar novo ticker"], horizontal=True)

    with st.form("form_operacao", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        if modo_ativo == "Selecionar existente" and not ativos_df.empty:
            opcoes = [f"{r.ticker} — {r.nome} ({r.classe})" for r in ativos_df.itertuples(index=False)]
            sel = c1.selectbox("Ativo", options=opcoes)
            sel_idx = opcoes.index(sel)
            ativo_row = ativos_df.iloc[sel_idx]
            ticker_in = ativo_row["ticker"]
            classe_in = ativo_row["classe"]
            moeda_in = ativo_row["moeda"]
            nome_in = ativo_row["nome"]
            setor_in = ativo_row["setor"]
            besst_in = bool(ativo_row["besst"])
        else:
            ticker_in = c1.text_input("Ticker (ex.: WEGE3, AAPL, ETH)").strip().upper()
            classe_in = c2.selectbox("Classe", ["ACAO_BR", "ACAO_EUA", "CRIPTO"])
            moeda_in = "USD" if classe_in == "ACAO_EUA" else "BRL"
            nome_in = c3.text_input("Nome da Empresa / Ativo").strip()
            setor_in = st.text_input("Setor", value="Outros").strip()
            besst_in = st.checkbox("Ativo BESST (Barsi)", value=False)

        d1, d2, d3, d4 = st.columns(4)
        dt_op = d1.date_input("Data", value=date.today())
        tipo_op = d2.selectbox("Tipo", ["COMPRA", "VENDA", "TRANSFERENCIA"])
        qtd_op = d3.number_input("Quantidade", min_value=0.00000001, value=1.0, format="%.6f")
        preco_op = d4.number_input(f"Preço Unitário ({moeda_in})", min_value=0.0, value=0.0, format="%.4f")

        e1, e2, e3 = st.columns(3)
        taxa_op = e1.number_input("Taxa", min_value=0.0, value=0.0, format="%.6f")
        taxa_moeda = e2.selectbox("Moeda da Taxa", [moeda_in, "BTC"] if classe_in == "CRIPTO" else [moeda_in])
        corretora = e3.text_input("Corretora / Exchange", value="Rico" if classe_in == "ACAO_BR" else "")
        obs = st.text_input("Observação (opcional)")

        submitted = st.form_submit_button("Salvar Operação", icon=":material/save:", type="primary")
        if submitted:
            if not ticker_in:
                st.error("Informe um ticker válido.")
            else:
                yt = f"{ticker_in}.SA" if classe_in == "ACAO_BR" else ("BTC-BRL" if ticker_in == "BTC" else ticker_in)
                aid = repo.upsert_ativo(
                    ticker=ticker_in,
                    yahoo_ticker=yt,
                    nome=nome_in or ticker_in,
                    classe=classe_in,
                    setor=setor_in or "Outros",
                    moeda=moeda_in,
                    besst=besst_in,
                )
                ok = repo.insert_operacao(
                    data=dt_op.isoformat(),
                    ativo_id=aid,
                    tipo=tipo_op,
                    quantidade=qtd_op,
                    preco_unitario=preco_op,
                    taxa=taxa_op,
                    taxa_moeda=taxa_moeda,
                    moeda=moeda_in,
                    corretora=corretora,
                    observacao=obs,
                    fonte="app_streamlit",
                )
                if ok:
                    st.cache_data.clear()
                    push_cloud_if_configured(repo)
                    st.success(f"Operação registrada: {tipo_op} de {qtd_op} {ticker_in} em {dt_op.isoformat()}.")
                else:
                    st.warning("Operação idêntica já existe no banco (deduplicada).")

# ---- ABA 2: RENDA FIXA ----
with tab_rf:
    c_rf1, c_rf2 = st.columns(2)
    with c_rf1:
        render_section_header("Novo Título de Renda Fixa", icon="shield")
        with st.form("form_rf_novo", clear_on_submit=True):
            dt_rf = st.date_input("Data da Aplicação", value=date.today())
            emissor = st.text_input("Emissor (ex.: Banco Inter, Tesouro Nacional)")
            produto = st.text_input("Descrição do Produto (ex.: CDB 105% CDI, LTN 13,5% a.a.)")
            tipo_idx = st.selectbox("Indexador", ["CDI", "PREFIXADO", "IPCA"])
            taxa_val = st.number_input(
                "Taxa contratada (ex.: 1.05 para 105% CDI ou 0.1338 para 13,38% a.a.)",
                min_value=0.0,
                value=1.0,
                format="%.4f",
            )
            valor_ap = st.number_input("Valor Aplicado (R$)", min_value=0.01, value=100.0, format="%.2f")
            dt_venc = st.date_input("Data de Vencimento", value=date(date.today().year + 2, 1, 1))
            isento = st.checkbox("Isento de IR (LCI / LCA / CRI / CRA)", value=False)
            obs_rf = st.text_input("Observações")
            if st.form_submit_button("Cadastrar Título", icon=":material/save:", type="primary"):
                if not emissor.strip() or not produto.strip():
                    st.error("Preencha Emissor e Produto.")
                else:
                    repo.insert_renda_fixa_titulo(
                        data_compra=dt_rf.isoformat(),
                        emissor=emissor,
                        produto=produto,
                        tipo_indexador=tipo_idx,
                        taxa_contratada=taxa_val,
                        quantidade=1.0,
                        preco_unitario=valor_ap,
                        valor_aplicado=valor_ap,
                        data_vencimento=dt_venc.isoformat(),
                        isento_ir=isento,
                        observacao=obs_rf,
                    )
                    st.cache_data.clear()
                    push_cloud_if_configured(repo)
                    st.success(f"Título cadastrado: {emissor} — {produto} ({fmt_brl(valor_ap)}).")

    with c_rf2:
        render_section_header("Registrar Resgate de Título Ativo", icon="dividends")
        titulos_df = repo.get_renda_fixa_titulos()
        resg_df = repo.get_renda_fixa_resgates()
        resgatados_ids = set(resg_df["titulo_id"].tolist()) if not resg_df.empty else set()
        abertos_rf = titulos_df[~titulos_df["id"].isin(resgatados_ids)] if not titulos_df.empty else titulos_df

        if abertos_rf.empty:
            st.info("Não há títulos ativos disponíveis para resgate.")
        else:
            with st.form("form_rf_resgate", clear_on_submit=True):
                opcoes_rf = [
                    f"#{r.id} | {r.data_compra.strftime('%Y-%m-%d')} | {r.emissor} — {r.produto} ({fmt_brl(r.valor_aplicado)})"
                    for r in abertos_rf.itertuples(index=False)
                ]
                sel_rf = st.selectbox("Título", options=opcoes_rf)
                tid_sel = int(abertos_rf.iloc[opcoes_rf.index(sel_rf)]["id"])
                dt_resg = st.date_input("Data do Resgate", value=date.today())
                val_liq = st.number_input("Valor Líquido Creditado (R$)", min_value=0.01, value=100.0, format="%.2f")
                taxas_r = st.number_input("IR / Taxas retidas (R$, opcional)", min_value=0.0, value=0.0, format="%.2f")
                obs_r = st.text_input("Observação do Resgate", value="Resgate total")
                if st.form_submit_button("Registrar Resgate", icon=":material/check_circle:", type="primary"):
                    ok = repo.insert_renda_fixa_resgate(
                        titulo_id=tid_sel,
                        data_resgate=dt_resg.isoformat(),
                        valor_bruto=val_liq + taxas_r,
                        taxas=taxas_r,
                        valor_liquido=val_liq,
                        observacao=obs_r,
                    )
                    if ok:
                        st.cache_data.clear()
                        push_cloud_if_configured(repo)
                        st.success(f"Resgate registrado para título #{tid_sel}.")

# ---- ABA 3: IMPORTAR EXTRATO B3 ----
with tab_b3:
    render_section_header("Importação Idempotente de Extratos da B3", icon="settings")
    st.caption(
        "Envie o arquivo `.xlsx` baixado da Área do Investidor B3 (`movimentacao-*.xlsx`). O sistema verifica duplicatas automaticamente antes de gravar."
    )
    uploaded = st.file_uploader("Selecione o extrato B3 (.xlsx)", type=["xlsx"])
    if uploaded is not None:
        prev = preview_extrato_b3(uploaded, repo, nome_arquivo=uploaded.name)
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Linhas lidas", prev.linhas_lidas)
        m2.metric("Proventos novos", prev.proventos_novos)
        m3.metric("Já existentes (duplicados)", prev.proventos_duplicados)
        m4.metric("Outros eventos ignorados", prev.eventos_ignorados)

        if not prev.detalhes_novos.empty:
            st.dataframe(prev.detalhes_novos, width="stretch", hide_index=True)
            if st.button("Confirmar Importação de Novos Proventos", icon=":material/check_circle:", type="primary"):
                uploaded.seek(0)
                res_imp = importar_extrato_b3(uploaded, repo, nome_arquivo=uploaded.name)
                st.cache_data.clear()
                push_cloud_if_configured(repo)
                st.success(f"{res_imp.proventos_novos} novos proventos importados com sucesso!")
        else:
            st.info("Todos os proventos deste arquivo já estão no banco local (nada a duplicar).")

# ---- ABA 4: SINCRONIZAÇÃO ----
with tab_sync:
    render_section_header("Atualização de Cotações (Yahoo Finance) e Índices Oficiais (BCB)", icon="risk")
    col_s1, col_s2 = st.columns(2)
    with col_s1:
        full_sync = st.checkbox("Forçar re-download completo do histórico", value=False)
        if st.button("Sincronizar Cotações + CDI/SELIC/IPCA", icon=":material/sync:", type="primary", width="stretch"):
            with st.spinner("Baixando cotações do Yahoo Finance e séries oficiais do Banco Central..."):
                r_yf = sync_precos_yahoo(repo, full_refresh=full_sync)
                r_bcb = sync_indices_bcb(repo, full_refresh=full_sync)
                st.cache_data.clear()
            st.success(
                f"Yahoo: {len(r_yf.atualizados)} séries atualizadas | BCB: {r_bcb.atualizados}"
            )
            if r_yf.erros or r_bcb.erros:
                st.warning(f"Avisos: Yahoo={r_yf.erros}, BCB={r_bcb.erros}")

    with col_s2:
        st.markdown("**Reimportar Planilha Excel (`Carteira de Investimentos.xlsx`)**")
        up_planilha = st.file_uploader("Upload opcional de snapshot da planilha (.xlsx)", type=["xlsx"], key="up_carteira")
        if up_planilha is not None and st.button("Reimportar Planilha (Idempotente)", icon=":material/upload_file:"):
            tmp_path = ROOT / "data" / "imports" / up_planilha.name
            tmp_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path.write_bytes(up_planilha.getvalue())
            res_m = migrar_planilha_drive(tmp_path, repo)
            st.cache_data.clear()
            push_cloud_if_configured(repo)
            st.success(
                f"Migração executada: +{res_m.operacoes_b3} B3, +{res_m.operacoes_eua} EUA, +{res_m.proventos} proventos."
            )

    st.divider()
    render_section_header("Sincronização Turso Cloud e Backup Local", icon="settings")
    turso_cfg = _get_streamlit_turso_config()
    col_t1, col_t2, col_t3 = st.columns(3)
    with col_t1:
        if st.button(
            "Puxar do Turso (Nuvem -> App)",
            icon=":material/cloud_download:",
            disabled=turso_cfg is None,
            width="stretch",
        ):
            with st.spinner("Sincronizando dados do Turso para o banco local..."):
                changed = ensure_cloud_synced(repo, force=True)
            if changed:
                st.success("Dados atualizados a partir do Turso Cloud.")
                st.rerun()
            else:
                err = st.session_state.get("_turso_error")
                if err:
                    st.error(f"Falha ao puxar do Turso: {err}")
                else:
                    st.info("Turso conectado (sem registros novos para aplicar).")
    with col_t2:
        if st.button(
            "Enviar para o Turso (App -> Nuvem)",
            icon=":material/cloud_upload:",
            disabled=turso_cfg is None,
            width="stretch",
        ):
            with st.spinner("Enviando dados locais para o Turso Cloud..."):
                ok_push = push_cloud_if_configured(repo)
            if ok_push:
                st.success("Banco local enviado para o Turso Cloud com sucesso!")
    with col_t3:
        if repo.db_path.exists():
            st.download_button(
                "Baixar backup SQLite (.db)",
                data=repo.db_path.read_bytes(),
                file_name="carteira.db",
                mime="application/octet-stream",
                icon=":material/download:",
                width="stretch",
            )
    if turso_cfg is None:
        st.caption(
            "Turso Cloud não configurado neste ambiente. Defina `TURSO_DATABASE_URL` e `TURSO_AUTH_TOKEN` "
            "em `.env` ou em `.streamlit/secrets.toml`."
        )
