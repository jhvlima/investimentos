"""Componentes reutilizáveis de lançamento direto em tabela (st.data_editor + SQLite/Turso)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import pandas as pd
import streamlit as st

from app.components.auth import is_demo_mode
from app.components.theme import (
    fmt_brl,
    push_cloud_if_configured,
    render_section_header,
)
from carteira.db import PortfolioRepository
from carteira.ingest import MESES_NOMES

MES_NOME_TO_NUM: dict[str, int] = {nome.lower(): num for num, nome in MESES_NOMES.items()}
MES_NUM_TO_NOME: dict[int, str] = {num: nome for num, nome in MESES_NOMES.items()}


def _parse_iso_date(val: Any) -> str | None:
    """Normaliza date, datetime, Timestamp ou texto ISO/BR para YYYY-MM-DD."""
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    if isinstance(val, pd.Timestamp):
        if pd.isna(val):
            return None
        return val.date().isoformat()
    if isinstance(val, datetime):
        return val.date().isoformat()
    if isinstance(val, date):
        return val.isoformat()
    txt = str(val).strip()
    if not txt or txt.lower() in {"nat", "none", "nan"}:
        return None
    if "/" in txt and len(txt) == 10:
        try:
            return datetime.strptime(txt, "%d/%m/%Y").date().isoformat()
        except ValueError:
            pass
    try:
        return date.fromisoformat(txt[:10]).isoformat()
    except ValueError:
        return None


def _to_float(val: Any, default: float = 0.0) -> float:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return default
    try:
        if isinstance(val, str):
            clean = val.strip().replace("R$", "").replace("US$", "").strip()
            if "," in clean and "." in clean:
                clean = clean.replace(".", "").replace(",", ".")
            elif "," in clean:
                clean = clean.replace(",", ".")
            return float(clean) if clean else default
        return float(val)
    except (TypeError, ValueError):
        return default


def _is_filled_text(val: Any) -> bool:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return False
    txt = str(val).strip()
    return bool(txt) and txt.lower() not in {"none", "nan", "+ novo"}


def _parse_mes(val: Any) -> int | None:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    if isinstance(val, (int, float)):
        m = int(val)
        return m if 1 <= m <= 12 else None
    txt = str(val).strip()
    if not txt or txt == "+ Novo":
        return None
    if txt.isdigit():
        m = int(txt)
        return m if 1 <= m <= 12 else None
    return MES_NOME_TO_NUM.get(txt.lower())


def resolve_or_create_ativo_id(
    repo: PortfolioRepository,
    ticker: str,
    classe: str,
    moeda: str,
) -> int:
    """Retorna o ID do ativo existente (preservando metadados) ou cria um novo com ticker Yahoo padrão."""
    tk = str(ticker).strip().upper()
    ativos = repo.get_ativos()
    if not ativos.empty:
        match = ativos[ativos["ticker"].str.upper() == tk]
        if not match.empty:
            return int(match.iloc[0]["id"])

    if classe == "ACAO_BR" and not tk.endswith(".SA"):
        yahoo_ticker = f"{tk}.SA"
    elif classe == "CRIPTO" and not tk.endswith("-BRL"):
        yahoo_ticker = f"{tk}-BRL"
    else:
        yahoo_ticker = tk

    return repo.upsert_ativo(
        ticker=tk,
        yahoo_ticker=yahoo_ticker,
        nome=tk,
        classe=classe,
        setor="Outros",
        moeda=moeda,
    )


def extract_candidate_rows(
    edited_df: pd.DataFrame,
    editor_state: dict[str, Any] | None,
    original_row_count: int,
) -> list[dict[str, Any]]:
    """Extrai linhas candidatas a inserção: Row 0 se editada, mais linhas adicionadas ao final (num_rows='dynamic')."""
    if edited_df is None or edited_df.empty:
        return []

    state = editor_state or {}
    edited_rows = state.get("edited_rows", {}) or {}
    candidates: list[dict[str, Any]] = []

    if 0 in edited_rows or "0" in edited_rows:
        candidates.append(edited_df.iloc[0].to_dict())

    if len(edited_df) > original_row_count:
        for idx in range(original_row_count, len(edited_df)):
            candidates.append(edited_df.iloc[idx].to_dict())

    return candidates


def save_inline_operacoes(
    repo: PortfolioRepository,
    rows: list[dict[str, Any]],
    *,
    classe: str,
    moeda: str,
    default_corretora: str,
    taxa_moeda: str | None = None,
) -> tuple[int, list[str]]:
    """Persiste operações inseridas diretamente na tabela de histórico."""
    saved = 0
    errors: list[str] = []
    for row in rows:
        if not _is_filled_text(row.get("Ticker")):
            continue
        dt_iso = _parse_iso_date(row.get("Data")) or date.today().isoformat()
        tk = str(row["Ticker"]).strip().upper()
        tipo = str(row.get("Tipo") or "COMPRA").strip().upper()
        qtd = _to_float(row.get("Qtd"))
        preco = _to_float(row.get("Preço Unit."))
        taxa = _to_float(row.get("Taxa"))
        corretora = str(row.get("Corretora") or "").strip() or default_corretora
        obs = str(row.get("Obs.") or "").strip()

        if qtd <= 0 or preco <= 0:
            errors.append(f"{tk}: informe Quantidade e Preço Unitário maiores que zero.")
            continue

        aid = resolve_or_create_ativo_id(repo, tk, classe, moeda)
        ok = repo.insert_operacao(
            data=dt_iso,
            ativo_id=aid,
            tipo=tipo,
            quantidade=qtd,
            preco_unitario=preco,
            taxa=taxa,
            taxa_moeda=taxa_moeda or moeda,
            moeda=moeda,
            corretora=corretora,
            observacao=obs,
            fonte="tabela_direta",
        )
        if ok:
            saved += 1
        else:
            errors.append(f"{tk} em {dt_iso}: operação idêntica já existe no banco.")
    return saved, errors


def save_inline_renda_fixa(
    repo: PortfolioRepository,
    rows: list[dict[str, Any]],
) -> tuple[int, list[str]]:
    """Persiste novos títulos de Renda Fixa inseridos diretamente na tabela."""
    saved = 0
    errors: list[str] = []
    for row in rows:
        emissor = str(row.get("Emissor") or "").strip()
        produto = str(row.get("Produto") or "").strip()
        if not _is_filled_text(emissor) and not _is_filled_text(produto):
            continue
        if not _is_filled_text(emissor) or not _is_filled_text(produto):
            errors.append("Renda Fixa: preencha Emissor e Produto.")
            continue

        dt_comp = _parse_iso_date(row.get("Compra")) or date.today().isoformat()
        dt_venc = _parse_iso_date(row.get("Vencimento"))
        indexador = str(row.get("Indexador") or "CDI").strip().upper()
        taxa = _to_float(row.get("Taxa"))
        valor = _to_float(row.get("Aplicado"))
        isento = bool(row.get("Isento IR", False))

        if valor <= 0 or taxa <= 0:
            errors.append(f"{emissor} — {produto}: informe Taxa e Aplicado maiores que zero.")
            continue

        repo.insert_renda_fixa_titulo(
            data_compra=dt_comp,
            emissor=emissor,
            produto=produto,
            tipo_indexador=indexador,
            taxa_contratada=taxa,
            quantidade=1.0,
            preco_unitario=valor,
            valor_aplicado=valor,
            data_vencimento=dt_venc,
            isento_ir=isento,
            observacao="Lançamento direto na tabela",
        )
        saved += 1
    return saved, errors


def save_inline_proventos(
    repo: PortfolioRepository,
    rows: list[dict[str, Any]],
) -> tuple[int, list[str]]:
    """Persiste novos proventos inseridos diretamente na tabela."""
    saved = 0
    errors: list[str] = []
    for row in rows:
        if not _is_filled_text(row.get("Ticker")):
            continue
        dt_iso = _parse_iso_date(row.get("Data")) or date.today().isoformat()
        tk = str(row["Ticker"]).strip().upper()
        tipo = str(row.get("Tipo") or "DIVIDENDO").strip().upper()
        qtd = _to_float(row.get("Qtd Base"))
        pu = _to_float(row.get("Preço Unit."))
        total = _to_float(row.get("Valor Total"))
        moeda = str(row.get("Moeda") or "BRL").strip().upper() or "BRL"

        if total <= 0 and qtd > 0 and pu > 0:
            total = qtd * pu
        if pu <= 0 and total > 0 and qtd > 0:
            pu = total / qtd
        if qtd <= 0:
            qtd = 1.0
        if pu <= 0 and total > 0:
            pu = total

        if total <= 0:
            errors.append(f"{tk}: informe Valor Total maior que zero.")
            continue

        classe = "ACAO_EUA" if moeda == "USD" else "ACAO_BR"
        aid = resolve_or_create_ativo_id(repo, tk, classe, moeda)
        ok = repo.insert_provento(
            data=dt_iso,
            ativo_id=aid,
            tipo=tipo,
            quantidade=qtd,
            preco_unitario=pu,
            valor_total=total,
            moeda=moeda,
            fonte="tabela_direta",
        )
        if ok:
            saved += 1
        else:
            errors.append(f"{tk} ({dt_iso}): provento idêntico já existe no banco.")
    return saved, errors


def save_inline_aportes(
    repo: PortfolioRepository,
    rows: list[dict[str, Any]],
) -> tuple[int, list[str]]:
    """Persiste novos aportes/remessas inseridos diretamente na tabela de aportes."""
    saved = 0
    errors: list[str] = []
    for row in rows:
        val_brl = _to_float(row.get("Valor (R$)"))
        val_usd = _to_float(row.get("Valor (US$)"))
        corretora = str(row.get("Corretora") or "").strip()
        if val_brl <= 0 and not _is_filled_text(corretora):
            continue
        if val_brl <= 0:
            errors.append("Aporte: informe Valor (R$) maior que zero.")
            continue

        dt_iso = _parse_iso_date(row.get("Data")) or date.today().isoformat()
        classe = str(row.get("Classe") or "ACAO_BR").strip().upper() or "ACAO_BR"
        corr_final = corretora if _is_filled_text(corretora) else "Rico"
        usd_opt = val_usd if val_usd > 0 else None
        vet_opt = (val_brl / usd_opt) if usd_opt else None

        ok = repo.insert_aporte_caixa(
            data=dt_iso,
            classe=classe,
            valor_brl=val_brl,
            corretora=corr_final,
            valor_usd=usd_opt,
            cambio_vet=vet_opt,
            observacao="Lançamento direto na tabela",
        )
        if ok:
            saved += 1
        else:
            errors.append(f"{corr_final} em {dt_iso}: aporte idêntico já existe.")
    return saved, errors


def save_inline_gastos_mensais(
    repo: PortfolioRepository,
    rows: list[dict[str, Any]],
    *,
    ano: int,
) -> tuple[int, list[str]]:
    """Persiste gastos mensais (e renda real opcional) lançados diretamente na tabela."""
    saved = 0
    errors: list[str] = []
    for row in rows:
        mes_num = _parse_mes(row.get("Mês"))
        cat = str(row.get("Categoria") or "").strip()
        valor = _to_float(row.get("Valor (R$)"))
        renda_real = _to_float(row.get("Renda Real (opc.)"))
        obs = str(row.get("Observação") or "").strip()

        if mes_num is None and valor <= 0 and renda_real <= 0:
            continue
        if mes_num is None:
            errors.append("Gasto mensal: selecione um Mês válido.")
            continue
        if valor <= 0 and renda_real <= 0:
            continue

        if renda_real > 0:
            repo.upsert_orcamento_mensal(ano=int(ano), mes=mes_num, renda_real=renda_real)
            saved += 1
        if valor > 0:
            if not _is_filled_text(cat):
                errors.append(f"{MES_NUM_TO_NOME[mes_num]}: selecione uma Categoria.")
                continue
            repo.upsert_gasto_mensal(
                ano=int(ano),
                mes=mes_num,
                categoria=cat,
                valor=valor,
                observacao=obs,
                fonte="tabela_direta",
            )
            saved += 1
    return saved, errors


def save_inline_controle_resumo(
    repo: PortfolioRepository,
    rows: list[dict[str, Any]],
    *,
    ano: int,
) -> tuple[int, list[str]]:
    """Persiste ou atualiza linhas de Controle & Compras diretamente pela tabela."""
    saved = 0
    errors: list[str] = []
    for row in rows:
        mes_num = _parse_mes(row.get("Mês"))
        rec = _to_float(row.get("Total Recebido"))
        gasto = _to_float(row.get("Total Gasto"))
        compras = str(row.get("Compras / Eventos") or "").strip()
        if compras == "+ Novo":
            compras = ""

        if mes_num is None and rec <= 0 and gasto <= 0 and not compras:
            continue
        if mes_num is None:
            errors.append("Controle Anual: selecione um Mês válido.")
            continue

        repo.upsert_controle_resumo_mensal(
            ano=int(ano),
            mes=mes_num,
            total_recebido=rec,
            compras=compras,
            total_gasto=gasto,
        )
        saved += 1
    return saved, errors


def save_inline_renda_planejada(
    repo: PortfolioRepository,
    rows: list[dict[str, Any]],
    *,
    ano: int,
) -> tuple[int, list[str]]:
    """Persiste renda planejada mensal editada diretamente na tabela."""
    saved = 0
    errors: list[str] = []
    for row in rows:
        mes_num = _parse_mes(row.get("Mês"))
        if mes_num is None:
            errors.append("Renda Planejada: mês inválido na linha editada.")
            continue
        val = max(0.0, _to_float(row.get("Renda Planejada (R$)")))
        repo.upsert_orcamento_mensal(ano=int(ano), mes=mes_num, renda_planejada=val)
        saved += 1
    return saved, errors


def _editor_nonce(key: str) -> int:
    return int(st.session_state.get(f"_nonce_{key}", 0))


def _bump_nonce(key: str) -> None:
    st.session_state[f"_nonce_{key}"] = _editor_nonce(key) + 1


def _finalize_save(repo: PortfolioRepository, key: str, saved: int, errors: list[str]) -> None:
    if errors:
        for err in errors:
            st.warning(err)
    if saved > 0:
        st.cache_data.clear()
        push_cloud_if_configured(repo)
        _bump_nonce(key)
        st.session_state[f"_flash_{key}"] = (
            f"{saved} lançamento(s) salvo(s) no banco de dados e posicionado(s) pela data real."
        )
        st.rerun()
    elif not errors:
        st.info("Preencha a primeira linha (+ Novo) ou a última linha (+) antes de salvar.")


def _show_flash(key: str) -> None:
    msg = st.session_state.pop(f"_flash_{key}", None)
    if msg:
        st.success(msg)


# ---- RENDERIZADORES POR TABELA ----


def render_inline_operacoes_table(
    repo: PortfolioRepository,
    *,
    classe: str,
    moeda: str,
    default_corretora: str,
    key: str,
    title: str,
    taxa_moeda: str | None = None,
) -> None:
    """Renderiza histórico de operações com linha de entrada direta no topo e no rodapé."""
    render_section_header(title, icon="bars")
    ops = repo.get_operacoes(classe)
    _show_flash(key)

    hist_rows = pd.DataFrame(
        {
            "Data": ops["data"].dt.date if not ops.empty else pd.Series([], dtype="object"),
            "Ticker": ops["ticker"] if not ops.empty else pd.Series([], dtype="object"),
            "Tipo": ops["tipo"] if not ops.empty else pd.Series([], dtype="object"),
            "Qtd": ops["quantidade"].astype("float64") if not ops.empty else pd.Series([], dtype="float64"),
            "Preço Unit.": ops["preco_unitario"].astype("float64") if not ops.empty else pd.Series([], dtype="float64"),
            "Taxa": ops["taxa"].astype("float64") if not ops.empty else pd.Series([], dtype="float64"),
            "Corretora": ops["corretora"] if not ops.empty else pd.Series([], dtype="object"),
            "Obs.": ops["observacao"] if not ops.empty else pd.Series([], dtype="object"),
        }
    )
    if not hist_rows.empty:
        hist_rows = hist_rows.sort_values("Data", ascending=False).reset_index(drop=True)

    if is_demo_mode():
        if hist_rows.empty:
            st.info("Nenhuma operação registrada nesta classe.")
        else:
            st.dataframe(hist_rows, width="stretch", hide_index=True)
        return

    new_row = pd.DataFrame(
        [
            {
                "Data": date.today(),
                "Ticker": "",
                "Tipo": "COMPRA",
                "Qtd": 0.0,
                "Preço Unit.": 0.0,
                "Taxa": 0.0,
                "Corretora": default_corretora,
                "Obs.": "",
            }
        ]
    )
    editor_df = pd.concat([new_row, hist_rows], ignore_index=True)
    orig_len = len(editor_df)
    widget_key = f"{key}_{_editor_nonce(key)}"

    edited = st.data_editor(
        editor_df,
        key=widget_key,
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        column_config={
            "Data": st.column_config.DateColumn("Data", format="DD/MM/YYYY", default=date.today()),
            "Ticker": st.column_config.TextColumn("Ticker", help="Ex.: PETR4, NVDA, BTC"),
            "Tipo": st.column_config.SelectboxColumn("Tipo", options=["COMPRA", "VENDA"], default="COMPRA"),
            "Qtd": st.column_config.NumberColumn("Qtd", min_value=0.0, format="%.6f" if classe != "ACAO_BR" else "%.2f", default=0.0),
            "Preço Unit.": st.column_config.NumberColumn(f"Preço ({moeda})", min_value=0.0, format="%.2f", default=0.0),
            "Taxa": st.column_config.NumberColumn(f"Taxa ({taxa_moeda or moeda})", min_value=0.0, format="%.4f" if taxa_moeda else "%.2f", default=0.0),
            "Corretora": st.column_config.TextColumn("Corretora", default=default_corretora),
            "Obs.": st.column_config.TextColumn("Observação", default=""),
        },
    )

    c_btn, c_hint = st.columns([1.1, 2.9])
    c_hint.caption(
        "Use a 1ª linha ou o botão (+) na última linha para lançar direto; após salvar, a linha vai para a data real."
    )
    if c_btn.button("Salvar lançamento(s)", key=f"btn_{key}", icon=":material/save:", type="primary", width="stretch"):
        cands = extract_candidate_rows(edited, st.session_state.get(widget_key), orig_len)
        saved, errs = save_inline_operacoes(
            repo,
            cands,
            classe=classe,
            moeda=moeda,
            default_corretora=default_corretora,
            taxa_moeda=taxa_moeda,
        )
        _finalize_save(repo, key, saved, errs)


def render_inline_renda_fixa_table(
    repo: PortfolioRepository,
    ativos_rf: pd.DataFrame,
    *,
    key: str,
) -> None:
    """Renderiza Títulos Ativos de Renda Fixa com entrada direta na tabela no Modo Privado."""
    render_section_header("Títulos Ativos (com Lançamento Direto)", icon="shield")
    _show_flash(key)

    if not ativos_rf.empty:
        s_comp = pd.to_datetime(ativos_rf["data_compra"], errors="coerce")
        s_venc = pd.to_datetime(ativos_rf["data_vencimento"], errors="coerce")
        isento_ser = (
            ativos_rf["isento_ir"].astype("bool")
            if "isento_ir" in ativos_rf.columns
            else (ativos_rf["aliquota_ir"] == 0.0)
        )
        hist_rows = pd.DataFrame(
            {
                "Compra": s_comp.dt.date.where(s_comp.notna(), None),
                "Emissor": ativos_rf["emissor"].astype(str),
                "Produto": ativos_rf["produto"].astype(str),
                "Indexador": ativos_rf["tipo_indexador"].astype(str),
                "Taxa": ativos_rf["taxa_contratada"].astype("float64"),
                "Vencimento": s_venc.dt.date.where(s_venc.notna(), None),
                "Isento IR": isento_ser.astype("bool"),
                "Aplicado": ativos_rf["valor_aplicado"].astype("float64"),
                "Líquido Atual": ativos_rf["valor_liquido_atual"].map(fmt_brl),
                "Lucro Líq.": ativos_rf["lucro_liquido_aberto"].map(fmt_brl),
            }
        )
    else:
        hist_rows = pd.DataFrame(
            {
                "Compra": pd.Series([], dtype="object"),
                "Emissor": pd.Series([], dtype="object"),
                "Produto": pd.Series([], dtype="object"),
                "Indexador": pd.Series([], dtype="object"),
                "Taxa": pd.Series([], dtype="float64"),
                "Vencimento": pd.Series([], dtype="object"),
                "Isento IR": pd.Series([], dtype="bool"),
                "Aplicado": pd.Series([], dtype="float64"),
                "Líquido Atual": pd.Series([], dtype="object"),
                "Lucro Líq.": pd.Series([], dtype="object"),
            }
        )

    new_row = pd.DataFrame(
        [
            {
                "Compra": date.today(),
                "Emissor": "",
                "Produto": "",
                "Indexador": "CDI",
                "Taxa": 1.0,
                "Vencimento": date(date.today().year + 2, 1, 1),
                "Isento IR": False,
                "Aplicado": 0.0,
                "Líquido Atual": "+ Novo",
                "Lucro Líq.": "—",
            }
        ]
    )
    editor_df = pd.concat([new_row, hist_rows], ignore_index=True)
    orig_len = len(editor_df)
    widget_key = f"{key}_{_editor_nonce(key)}"

    edited = st.data_editor(
        editor_df,
        key=widget_key,
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        disabled=["Líquido Atual", "Lucro Líq."],
        column_config={
            "Compra": st.column_config.DateColumn("Compra", format="DD/MM/YYYY", default=date.today()),
            "Emissor": st.column_config.TextColumn("Emissor"),
            "Produto": st.column_config.TextColumn("Produto"),
            "Indexador": st.column_config.SelectboxColumn("Indexador", options=["CDI", "PREFIXADO", "IPCA"], default="CDI"),
            "Taxa": st.column_config.NumberColumn("Taxa (1.05 = 105% CDI)", min_value=0.0, format="%.4f", default=1.0),
            "Vencimento": st.column_config.DateColumn("Vencimento", format="DD/MM/YYYY"),
            "Isento IR": st.column_config.CheckboxColumn("Isento IR", default=False),
            "Aplicado": st.column_config.NumberColumn("Aplicado (R$)", min_value=0.0, format="%.2f", default=0.0),
            "Líquido Atual": st.column_config.TextColumn("Líquido Atual"),
            "Lucro Líq.": st.column_config.TextColumn("Lucro Líq."),
        },
    )

    c_btn, c_hint = st.columns([1.1, 2.9])
    c_hint.caption(
        "Preencha a 1ª linha ou clique no (+) ao final da tabela para cadastrar novo título de Renda Fixa."
    )
    if c_btn.button("Salvar título(s)", key=f"btn_{key}", icon=":material/save:", type="primary", width="stretch"):
        cands = extract_candidate_rows(edited, st.session_state.get(widget_key), orig_len)
        saved, errs = save_inline_renda_fixa(repo, cands)
        _finalize_save(repo, key, saved, errs)


def render_inline_proventos_table(
    repo: PortfolioRepository,
    *,
    key: str,
) -> None:
    """Renderiza histórico de proventos recebidos com lançamento direto na 1ª/última linha."""
    render_section_header("Lançamentos de Proventos (Direto na Tabela)", icon="dividends")
    prov_df = repo.get_proventos()
    _show_flash(key)

    if not prov_df.empty:
        prov_sorted = prov_df.sort_values("data", ascending=False).reset_index(drop=True)
        hist_rows = pd.DataFrame(
            {
                "Data": prov_sorted["data"].dt.date,
                "Ticker": prov_sorted["ticker"].astype(str),
                "Tipo": prov_sorted["tipo"].astype(str),
                "Qtd Base": prov_sorted["quantidade"].astype("float64"),
                "Preço Unit.": prov_sorted["preco_unitario"].astype("float64"),
                "Valor Total": prov_sorted["valor_total"].astype("float64"),
                "Moeda": prov_sorted["moeda"].astype(str),
            }
        )
    else:
        hist_rows = pd.DataFrame(
            {
                "Data": pd.Series([], dtype="object"),
                "Ticker": pd.Series([], dtype="object"),
                "Tipo": pd.Series([], dtype="object"),
                "Qtd Base": pd.Series([], dtype="float64"),
                "Preço Unit.": pd.Series([], dtype="float64"),
                "Valor Total": pd.Series([], dtype="float64"),
                "Moeda": pd.Series([], dtype="object"),
            }
        )

    if is_demo_mode():
        if not hist_rows.empty:
            st.dataframe(hist_rows.head(20), width="stretch", hide_index=True)
        return

    new_row = pd.DataFrame(
        [
            {
                "Data": date.today(),
                "Ticker": "",
                "Tipo": "DIVIDENDO",
                "Qtd Base": 0.0,
                "Preço Unit.": 0.0,
                "Valor Total": 0.0,
                "Moeda": "BRL",
            }
        ]
    )
    editor_df = pd.concat([new_row, hist_rows], ignore_index=True)
    orig_len = len(editor_df)
    widget_key = f"{key}_{_editor_nonce(key)}"

    edited = st.data_editor(
        editor_df,
        key=widget_key,
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        column_config={
            "Data": st.column_config.DateColumn("Data", format="DD/MM/YYYY", default=date.today()),
            "Ticker": st.column_config.TextColumn("Ticker"),
            "Tipo": st.column_config.SelectboxColumn(
                "Tipo",
                options=["DIVIDENDO", "JCP", "RENDIMENTO", "LEILAO_FRACAO"],
                default="DIVIDENDO",
            ),
            "Qtd Base": st.column_config.NumberColumn("Qtd Base", min_value=0.0, format="%.2f", default=0.0),
            "Preço Unit.": st.column_config.NumberColumn("Preço Unit.", min_value=0.0, format="%.4f", default=0.0),
            "Valor Total": st.column_config.NumberColumn("Valor Total", min_value=0.0, format="%.2f", default=0.0),
            "Moeda": st.column_config.SelectboxColumn("Moeda", options=["BRL", "USD"], default="BRL"),
        },
    )

    c_btn, c_hint = st.columns([1.1, 2.9])
    c_hint.caption(
        "Use a 1ª linha ou o botão (+) na última linha para lançar dividendos/JCP; ao salvar, ordena pela data."
    )
    if c_btn.button("Salvar provento(s)", key=f"btn_{key}", icon=":material/save:", type="primary", width="stretch"):
        cands = extract_candidate_rows(edited, st.session_state.get(widget_key), orig_len)
        saved, errs = save_inline_proventos(repo, cands)
        _finalize_save(repo, key, saved, errs)


def render_inline_aportes_table(
    repo: PortfolioRepository,
    aportes_vis: pd.DataFrame,
    *,
    filtro_corr: str,
    key: str,
) -> None:
    """Renderiza histórico de aportes editável/inserível na 1ª ou última linha (Modo Privado)."""
    _show_flash(key)
    default_corr = "Rico" if filtro_corr == "Todas" else filtro_corr
    default_classe = {
        "Rico": "ACAO_BR",
        "Inter / Avenue": "ACAO_EUA",
        "BitBank": "CRIPTO",
    }.get(default_corr, "ACAO_BR")

    if not aportes_vis.empty:
        ap_sorted = aportes_vis.sort_values("data", ascending=False).reset_index(drop=True)
        hist_rows = pd.DataFrame(
            {
                "ID": ap_sorted["id"].astype(str),
                "Data": ap_sorted["data"].dt.date,
                "Corretora": ap_sorted["corretora"].astype(str),
                "Classe": ap_sorted["classe"].astype(str),
                "Valor (R$)": ap_sorted["valor_brl"].astype("float64"),
                "Valor (US$)": ap_sorted["valor_usd"].fillna(0.0).astype("float64"),
            }
        )
    else:
        hist_rows = pd.DataFrame(
            {
                "ID": pd.Series([], dtype="object"),
                "Data": pd.Series([], dtype="object"),
                "Corretora": pd.Series([], dtype="object"),
                "Classe": pd.Series([], dtype="object"),
                "Valor (R$)": pd.Series([], dtype="float64"),
                "Valor (US$)": pd.Series([], dtype="float64"),
            }
        )

    new_row = pd.DataFrame(
        [
            {
                "ID": "+ Novo",
                "Data": date.today(),
                "Corretora": default_corr,
                "Classe": default_classe,
                "Valor (R$)": 0.0,
                "Valor (US$)": 0.0,
            }
        ]
    )
    editor_df = pd.concat([new_row, hist_rows], ignore_index=True)
    orig_len = len(editor_df)
    widget_key = f"{key}_{_editor_nonce(key)}"

    edited = st.data_editor(
        editor_df,
        key=widget_key,
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        disabled=["ID"],
        column_config={
            "ID": st.column_config.TextColumn("ID"),
            "Data": st.column_config.DateColumn("Data", format="DD/MM/YYYY", default=date.today()),
            "Corretora": st.column_config.SelectboxColumn(
                "Corretora",
                options=["Rico", "Inter / Avenue", "BitBank", "PicPay", "Outra"],
                default=default_corr,
            ),
            "Classe": st.column_config.SelectboxColumn(
                "Classe",
                options=["ACAO_BR", "ACAO_EUA", "CRIPTO", "RENDA_FIXA"],
                default=default_classe,
            ),
            "Valor (R$)": st.column_config.NumberColumn("Valor (R$)", min_value=0.0, format="%.2f", default=0.0),
            "Valor (US$)": st.column_config.NumberColumn("Valor (US$)", min_value=0.0, format="%.2f", default=0.0),
        },
    )

    soma_vis = float(aportes_vis["valor_brl"].sum()) if not aportes_vis.empty else 0.0
    st.caption(f"Total filtrado: **{fmt_brl(soma_vis)}** ({len(aportes_vis)} aportes). Insira na 1ª linha (+ Novo) ou (+).")
    if st.button("Salvar aporte(s)", key=f"btn_{key}", icon=":material/save:", type="primary", width="stretch"):
        cands = extract_candidate_rows(edited, st.session_state.get(widget_key), orig_len)
        saved, errs = save_inline_aportes(repo, cands)
        _finalize_save(repo, key, saved, errs)


def render_inline_gastos_table(
    repo: PortfolioRepository,
    gastos_df: pd.DataFrame,
    *,
    ano: int,
    key: str,
) -> None:
    """Renderiza histórico de lançamentos de gastos mensais com inserção direta na tabela."""
    render_section_header(f"Lançamento Direto na Tabela — Gastos de {ano}", icon="settings")
    _show_flash(key)

    cats = [
        "Ações",
        "Bitcoin",
        "Reserva de Emergência",
        "Uso Livre",
        "Doações",
        "Educação / Cursos",
        "Grandes Objetivos",
        "Transporte",
        "Viagem",
    ]

    if not gastos_df.empty:
        g_sorted = gastos_df.sort_values(["mes", "categoria"], ascending=[False, True]).reset_index(drop=True)
        hist_rows = pd.DataFrame(
            {
                "Mês": g_sorted["mes"].map(lambda m: MES_NUM_TO_NOME.get(int(m), str(m))),
                "Categoria": g_sorted["categoria"].astype(str),
                "Valor (R$)": g_sorted["valor"].astype("float64"),
                "Renda Real (opc.)": pd.Series([0.0] * len(g_sorted), dtype="float64"),
                "Observação": g_sorted["observacao"].fillna("").astype(str),
            }
        )
    else:
        hist_rows = pd.DataFrame(
            {
                "Mês": pd.Series([], dtype="object"),
                "Categoria": pd.Series([], dtype="object"),
                "Valor (R$)": pd.Series([], dtype="float64"),
                "Renda Real (opc.)": pd.Series([], dtype="float64"),
                "Observação": pd.Series([], dtype="object"),
            }
        )

    if is_demo_mode():
        return

    mes_default = MES_NUM_TO_NOME[date.today().month]
    new_row = pd.DataFrame(
        [
            {
                "Mês": mes_default,
                "Categoria": cats[0],
                "Valor (R$)": 0.0,
                "Renda Real (opc.)": 0.0,
                "Observação": "+ Novo",
            }
        ]
    )
    editor_df = pd.concat([new_row, hist_rows], ignore_index=True)
    orig_len = len(editor_df)
    widget_key = f"{key}_{_editor_nonce(key)}"

    edited = st.data_editor(
        editor_df,
        key=widget_key,
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        column_config={
            "Mês": st.column_config.SelectboxColumn("Mês", options=list(MES_NUM_TO_NOME.values()), default=mes_default),
            "Categoria": st.column_config.SelectboxColumn("Categoria", options=cats, default=cats[0]),
            "Valor (R$)": st.column_config.NumberColumn("Valor (R$)", min_value=0.0, format="%.2f", default=0.0),
            "Renda Real (opc.)": st.column_config.NumberColumn("Renda Real (opc.)", min_value=0.0, format="%.2f", default=0.0),
            "Observação": st.column_config.TextColumn("Observação", default=""),
        },
    )

    c_btn, c_hint = st.columns([1.1, 2.9])
    c_hint.caption("Edite a 1ª linha (+ Novo) ou use (+) no rodapé; o sistema atualiza a matriz do mês correspondente.")
    if c_btn.button("Salvar gasto(s)", key=f"btn_{key}", icon=":material/save:", type="primary", width="stretch"):
        cands = extract_candidate_rows(edited, st.session_state.get(widget_key), orig_len)
        for c in cands:
            if str(c.get("Observação", "")).strip() == "+ Novo":
                c["Observação"] = ""
        saved, errs = save_inline_gastos_mensais(repo, cands, ano=ano)
        _finalize_save(repo, key, saved, errs)


def render_inline_controle_resumo_table(
    repo: PortfolioRepository,
    sub_ctrl: pd.DataFrame,
    *,
    ano: int,
    key: str,
) -> None:
    """Renderiza Detalhe Mensal de Compras por Ano editável e com linha de entrada direta."""
    _show_flash(key)
    if not sub_ctrl.empty:
        sub_sorted = sub_ctrl.sort_values("mes", ascending=True).reset_index(drop=True)
        hist_rows = pd.DataFrame(
            {
                "Mês": sub_sorted["mes"].map(lambda m: MES_NUM_TO_NOME.get(int(m), str(m))),
                "Total Recebido": sub_sorted["total_recebido"].astype("float64"),
                "Compras / Eventos": sub_sorted["compras"].fillna("").astype(str),
                "Total Gasto": sub_sorted["total_gasto"].astype("float64"),
                "Saldo": (sub_sorted["total_recebido"] - sub_sorted["total_gasto"]).astype("float64"),
            }
        )
    else:
        hist_rows = pd.DataFrame(
            {
                "Mês": pd.Series([], dtype="object"),
                "Total Recebido": pd.Series([], dtype="float64"),
                "Compras / Eventos": pd.Series([], dtype="object"),
                "Total Gasto": pd.Series([], dtype="float64"),
                "Saldo": pd.Series([], dtype="float64"),
            }
        )

    mes_default = MES_NUM_TO_NOME[date.today().month]
    new_row = pd.DataFrame(
        [
            {
                "Mês": mes_default,
                "Total Recebido": 0.0,
                "Compras / Eventos": "+ Novo",
                "Total Gasto": 0.0,
                "Saldo": 0.0,
            }
        ]
    )
    editor_df = pd.concat([new_row, hist_rows], ignore_index=True)
    orig_len = len(editor_df)
    widget_key = f"{key}_{_editor_nonce(key)}"

    edited = st.data_editor(
        editor_df,
        key=widget_key,
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        disabled=["Saldo"],
        column_config={
            "Mês": st.column_config.SelectboxColumn("Mês", options=list(MES_NUM_TO_NOME.values()), default=mes_default),
            "Total Recebido": st.column_config.NumberColumn("Total Recebido (R$)", min_value=0.0, format="%.2f", default=0.0),
            "Compras / Eventos": st.column_config.TextColumn("Compras / Eventos", default=""),
            "Total Gasto": st.column_config.NumberColumn("Total Gasto (R$)", min_value=0.0, format="%.2f", default=0.0),
            "Saldo": st.column_config.NumberColumn("Saldo (R$)", format="%.2f"),
        },
    )

    tot_rec = float(sub_ctrl["total_recebido"].sum()) if not sub_ctrl.empty else 0.0
    tot_gasto = float(sub_ctrl["total_gasto"].sum()) if not sub_ctrl.empty else 0.0
    st.caption(
        f"Total {ano}: Recebido **{fmt_brl(tot_rec)}** · Gasto **{fmt_brl(tot_gasto)}** · "
        f"Saldo **{fmt_brl(tot_rec - tot_gasto)}**. Edite qualquer mês ou lance na 1ª linha (+ Novo) / (+)."
    )
    if st.button("Salvar controle mensal", key=f"btn_{key}", icon=":material/save:", type="primary", width="stretch"):
        state = st.session_state.get(widget_key) or {}
        edited_rows = state.get("edited_rows", {}) or {}
        cands: list[dict[str, Any]] = []
        # Permite tanto inserir via Row 0 / (+) quanto editar meses existentes na tabela
        seen_idx: set[int] = set()
        for raw_idx in edited_rows:
            idx = int(raw_idx)
            if 0 <= idx < len(edited):
                cands.append(edited.iloc[idx].to_dict())
                seen_idx.add(idx)
        for idx in range(orig_len, len(edited)):
            if idx not in seen_idx:
                cands.append(edited.iloc[idx].to_dict())
        saved, errs = save_inline_controle_resumo(repo, cands, ano=ano)
        _finalize_save(repo, key, saved, errs)


def render_inline_renda_planejada_table(
    repo: PortfolioRepository,
    mensal_df: pd.DataFrame,
    *,
    ano: int,
    key: str,
) -> None:
    """Renderiza edição mensal de Renda Planejada em tabela direta."""
    _show_flash(key)
    base_df = pd.DataFrame(
        {
            "Mês": mensal_df["mes_nome"].astype(str),
            "Renda Planejada (R$)": mensal_df["renda_planejada"].astype("float64"),
            "Renda Real (ref.)": mensal_df["renda_real"].astype("float64"),
        }
    )
    widget_key = f"{key}_{_editor_nonce(key)}"
    edited = st.data_editor(
        base_df,
        key=widget_key,
        num_rows="fixed",
        hide_index=True,
        width="stretch",
        disabled=["Mês", "Renda Real (ref.)"],
        column_config={
            "Mês": st.column_config.TextColumn("Mês"),
            "Renda Planejada (R$)": st.column_config.NumberColumn(
                "Renda Planejada (R$)",
                min_value=0.0,
                format="%.2f",
            ),
            "Renda Real (ref.)": st.column_config.NumberColumn("Renda Real (ref.)", format="%.2f"),
        },
    )
    if st.button("Salvar renda planejada", key=f"btn_{key}", icon=":material/save:", type="primary", width="stretch"):
        state = st.session_state.get(widget_key) or {}
        edited_rows = state.get("edited_rows", {}) or {}
        cands = [edited.iloc[int(idx)].to_dict() for idx in edited_rows if 0 <= int(idx) < len(edited)]
        saved, errs = save_inline_renda_planejada(repo, cands, ano=ano)
        _finalize_save(repo, key, saved, errs)
