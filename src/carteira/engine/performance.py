"""Consolidação multi-classe, curva patrimonial diária, TWR, XIRR e benchmarks (CDI/Ibovespa)."""

from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from carteira.db.repository import PortfolioRepository
from carteira.engine.cripto import calcular_custodia_cripto
from carteira.engine.custodia import calcular_custodia_b3
from carteira.engine.internacional import calcular_custodia_internacional
from carteira.engine.renda_fixa import calcular_renda_fixa, calcular_valor_bruto_titulo
from carteira.market.bcb import SERIE_CDI_DIARIO


def calcular_xirr(fluxos: list[tuple[date, float]]) -> float | None:
    """Calcula a TIR anualizada (XIRR) para fluxos irregulares [(data, valor), ...]."""
    fluxos_validos = [(d, float(v)) for d, v in fluxos if abs(float(v)) > 1e-9]
    if len(fluxos_validos) < 2:
        return None
    valores = [v for _, v in fluxos_validos]
    if not (any(v < 0 for v in valores) and any(v > 0 for v in valores)):
        return None

    fluxos_validos.sort(key=lambda x: x[0])
    d0 = fluxos_validos[0][0]
    tempos = np.array([(d - d0).days / 365.25 for d, _ in fluxos_validos], dtype=float)
    vals = np.array([v for _, v in fluxos_validos], dtype=float)
    if tempos[-1] <= 0:
        return None

    def npv(rate: float) -> float:
        return float(np.sum(vals / np.power(1.0 + rate, tempos)))

    def dnpv(rate: float) -> float:
        return float(np.sum(-tempos * vals / np.power(1.0 + rate, tempos + 1.0)))

    # 1. Newton-Raphson rápido
    rate = 0.12
    for _ in range(80):
        if rate <= -0.9999:
            break
        f = npv(rate)
        if abs(f) < 1e-7:
            return float(rate)
        df = dnpv(rate)
        if abs(df) < 1e-12:
            break
        nxt = rate - f / df
        if nxt <= -0.9999 or nxt > 50.0:
            break
        rate = nxt

    # 2. Fallback por bisseção em grade ampla
    grid = [-0.99, -0.9, -0.75, -0.5, -0.25, 0.0, 0.05, 0.15, 0.3, 0.6, 1.0, 2.0, 5.0, 15.0]
    for lo, hi in zip(grid[:-1], grid[1:]):
        flo, fhi = npv(lo), npv(hi)
        if flo == 0:
            return float(lo)
        if flo * fhi < 0:
            a, b = lo, hi
            for _ in range(100):
                mid = (a + b) / 2.0
                fmid = npv(mid)
                if abs(fmid) < 1e-7 or (b - a) < 1e-8:
                    return float(mid)
                if flo * fmid < 0:
                    b = mid
                else:
                    a = mid
                    flo = fmid
    return None


def construir_serie_patrimonial(
    repo: PortfolioRepository,
    data_fim: date | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Reconstrói a evolução diária por classe, TWR da carteira e benchmarks (CDI e Ibovespa)."""
    ops = repo.get_operacoes()
    eventos = repo.get_eventos_corporativos()
    rf_titulos = repo.get_renda_fixa_titulos()
    rf_resgates = repo.get_renda_fixa_resgates()
    proventos = repo.get_proventos()
    precos = repo.get_precos_mercado()
    cdi_df = repo.get_indices_bcb(SERIE_CDI_DIARIO)

    datas_candidatas: list[pd.Timestamp] = []
    if not ops.empty:
        datas_candidatas.append(ops["data"].min())
    if not rf_titulos.empty:
        datas_candidatas.append(rf_titulos["data_compra"].min())
    if not datas_candidatas:
        return pd.DataFrame(), pd.DataFrame()

    dt_inicio = min(datas_candidatas).normalize()
    dt_max_preco = precos["data"].max().normalize() if not precos.empty else pd.Timestamp(date.today())
    dt_end = pd.Timestamp(data_fim) if data_fim else min(pd.Timestamp(date.today()), max(dt_max_preco, dt_inicio))

    calendario = pd.date_range(dt_inicio, dt_end, freq="B")
    if calendario.empty:
        calendario = pd.DatetimeIndex([dt_inicio])

    # Matriz de preços fechamento (ffill nos feriados locais/EUA)
    if not precos.empty:
        px = (
            precos.pivot(index="data", columns="yahoo_ticker", values="close")
            .sort_index()
            .reindex(calendario)
            .ffill()
            .bfill()
        )
    else:
        px = pd.DataFrame(index=calendario)

    usdbrl_series = px["USDBRL=X"] if "USDBRL=X" in px.columns else pd.Series(5.0, index=calendario)

    # Quantidades diárias por ativo (B3, EUA, Cripto)
    ativos_df = repo.get_ativos()
    val_b3 = pd.Series(0.0, index=calendario)
    val_eua = pd.Series(0.0, index=calendario)
    val_cripto = pd.Series(0.0, index=calendario)
    fluxo_liquido_diario = pd.Series(0.0, index=calendario)

    for ativo in ativos_df.itertuples(index=False):
        aid = int(ativo.id)
        ops_a = ops[ops["ativo_id"] == aid].sort_values(["data", "id"]) if not ops.empty else pd.DataFrame()
        ev_a = eventos[eventos["ativo_id"] == aid].sort_values(["data", "id"]) if not eventos.empty else pd.DataFrame()
        if ops_a.empty and ev_a.empty:
            continue

        # Série diária de quantidade mantida
        qtd_series = pd.Series(0.0, index=calendario)
        timeline = []
        for r in ev_a.itertuples(index=False):
            timeline.append((r.data.normalize(), 0, "EV", r))
        for r in ops_a.itertuples(index=False):
            timeline.append((r.data.normalize(), 1, "OP", r))
        timeline.sort(key=lambda x: (x[0], x[1]))

        qtd_atual = 0.0
        idx_t = 0
        n_t = len(timeline)
        qtd_vals = np.zeros(len(calendario), dtype=float)
        for i, dt_cal in enumerate(calendario):
            while idx_t < n_t and timeline[idx_t][0] <= dt_cal:
                _, _, kind, rec = timeline[idx_t]
                if kind == "EV":
                    if rec.tipo == "GRUPAMENTO" and rec.fator > 0:
                        qtd_atual /= float(rec.fator)
                    elif rec.tipo == "DESDOBRAMENTO" and rec.fator > 0:
                        qtd_atual *= float(rec.fator)
                    elif rec.tipo == "BONIFICACAO":
                        qtd_atual += float(rec.quantidade_adicional)
                else:
                    q = float(rec.quantidade)
                    p = float(rec.preco_unitario)
                    tx = float(rec.taxa)
                    if ativo.classe == "CRIPTO":
                        tx_cripto = tx if rec.taxa_moeda != "BRL" else 0.0
                        if rec.tipo == "COMPRA":
                            qtd_atual += max(0.0, q - tx_cripto)
                            fluxo_liquido_diario.iloc[i] += q * p
                        elif rec.tipo == "TRANSFERENCIA":
                            qtd_atual = max(0.0, qtd_atual - tx_cripto)
                        elif rec.tipo == "VENDA":
                            qtd_atual = max(0.0, qtd_atual - q - tx_cripto)
                            fluxo_liquido_diario.iloc[i] -= q * p
                    else:
                        fator_moeda = float(usdbrl_series.iloc[i]) if ativo.moeda == "USD" else 1.0
                        if rec.tipo == "COMPRA":
                            qtd_atual += q
                            fluxo_liquido_diario.iloc[i] += (q * p + tx) * fator_moeda
                        elif rec.tipo == "VENDA":
                            qtd_atual = max(0.0, qtd_atual - q)
                            fluxo_liquido_diario.iloc[i] -= (q * p - tx) * fator_moeda
                idx_t += 1
            qtd_vals[i] = qtd_atual

        qtd_series = pd.Series(qtd_vals, index=calendario)
        if ativo.yahoo_ticker in px.columns:
            valor_ativo = qtd_series * px[ativo.yahoo_ticker]
            if ativo.classe == "ACAO_EUA":
                valor_ativo = valor_ativo * usdbrl_series
                val_eua += valor_ativo
            elif ativo.classe == "CRIPTO":
                val_cripto += valor_ativo
            else:
                val_b3 += valor_ativo

    # Proventos recebidos contam como saída positiva (retorno gerado pela carteira)
    if not proventos.empty:
        for pr in proventos.itertuples(index=False):
            dt_p = pr.data.normalize()
            pos_idx = calendario.searchsorted(dt_p)
            if 0 <= pos_idx < len(calendario):
                fluxo_liquido_diario.iloc[pos_idx] -= float(pr.valor_total)

    # Renda Fixa diária (vetorizada usando série diária de CDI do BCB)
    val_rf = pd.Series(0.0, index=calendario)
    if not rf_titulos.empty:
        cdi_diario = pd.Series(0.0, index=calendario)
        if not cdi_df.empty:
            s_cdi = cdi_df.set_index("data")["valor"].astype(float) / 100.0
            s_cdi = s_cdi[~s_cdi.index.duplicated(keep="last")].sort_index()
            cdi_diario = s_cdi.reindex(calendario).ffill().fillna(0.0)
        else:
            cdi_diario = pd.Series((1.0 + 0.1415) ** (1.0 / 252.0) - 1.0, index=calendario)

        resg_map = (
            rf_resgates.groupby("titulo_id").agg(
                data_resgate=("data_resgate", "max"),
                valor_liquido=("valor_liquido", "sum"),
            )
            if not rf_resgates.empty
            else pd.DataFrame()
        )

        for t in rf_titulos.itertuples(index=False):
            dt_c = t.data_compra.normalize()
            pos_c = calendario.searchsorted(dt_c)
            if pos_c >= len(calendario):
                continue
            fluxo_liquido_diario.iloc[pos_c] += float(t.valor_aplicado)

            dt_fim_t = calendario[-1]
            if not resg_map.empty and int(t.id) in resg_map.index:
                dt_r = pd.Timestamp(resg_map.loc[int(t.id), "data_resgate"]).normalize()
                val_r = float(resg_map.loc[int(t.id), "valor_liquido"])
                pos_r = calendario.searchsorted(dt_r)
                if pos_r < len(calendario):
                    fluxo_liquido_diario.iloc[pos_r] -= val_r
                dt_fim_t = dt_r - pd.Timedelta(days=1)

            mask = (calendario >= dt_c) & (calendario <= dt_fim_t)
            if not mask.any():
                continue
            idxs = np.where(mask)[0]
            n_days = len(idxs)
            if t.tipo_indexador == "CDI":
                taxas = cdi_diario.iloc[idxs].to_numpy(copy=True) * float(t.taxa_contratada)
                taxas[0] = 0.0  # no dia da compra, fator = 1
                fatores = np.cumprod(1.0 + taxas)
            elif t.tipo_indexador == "PREFIXADO":
                du_arr = np.arange(n_days, dtype=float)
                fatores = np.power(1.0 + float(t.taxa_contratada), du_arr / 252.0)
            else:
                du_arr = np.arange(n_days, dtype=float)
                fatores = np.power(1.0 + float(t.taxa_contratada) + 0.045, du_arr / 252.0)

            val_rf.iloc[idxs] += float(t.valor_aplicado) * fatores

    serie = pd.DataFrame(
        {
            "data": calendario,
            "acoes_br": val_b3.values,
            "acoes_eua": val_eua.values,
            "renda_fixa": val_rf.values,
            "cripto": val_cripto.values,
            "fluxo_liquido": fluxo_liquido_diario.values,
        }
    )
    serie["total"] = serie["acoes_br"] + serie["acoes_eua"] + serie["renda_fixa"] + serie["cripto"]

    # Cálculo do TWR (Time-Weighted Return) diário
    twr_ret = np.zeros(len(serie), dtype=float)
    tot_arr = serie["total"].to_numpy()
    cf_arr = serie["fluxo_liquido"].to_numpy()
    for i in range(1, len(serie)):
        v_prev = tot_arr[i - 1]
        if v_prev > 10.0:
            # Retorno ajustado por fluxo de caixa no dia
            r_dia = (tot_arr[i] - cf_arr[i] - v_prev) / v_prev
            # Clipa distorções extremas em dias de patrimônio muito pequeno ou virada de ativo
            twr_ret[i] = float(np.clip(r_dia, -0.35, 0.35))
    serie["retorno_twr_diario"] = twr_ret
    serie["carteira_base100"] = 100.0 * np.cumprod(1.0 + twr_ret)

    # Benchmarks Base 100 na mesma janela
    bench = pd.DataFrame({"data": calendario, "Carteira (TWR)": serie["carteira_base100"].values})
    if not cdi_df.empty:
        s_cdi = cdi_df.set_index("data")["valor"].astype(float) / 100.0
        s_cdi = s_cdi[~s_cdi.index.duplicated(keep="last")].sort_index().reindex(calendario).fillna(0.0)
        cdi_arr = s_cdi.to_numpy(copy=True)
        cdi_arr[0] = 0.0
        bench["CDI"] = 100.0 * np.cumprod(1.0 + cdi_arr)
    else:
        bench["CDI"] = 100.0

    if "^BVSP" in px.columns and px["^BVSP"].notna().any():
        ibov = px["^BVSP"].ffill().bfill()
        bench["Ibovespa"] = 100.0 * (ibov.values / float(ibov.iloc[0]))

    if "^GSPC" in px.columns and px["^GSPC"].notna().any():
        sp500 = px["^GSPC"].ffill().bfill()
        bench["S&P 500 (USD)"] = 100.0 * (sp500.values / float(sp500.iloc[0]))

    return serie, bench


def consolidar_carteira(repo: PortfolioRepository) -> dict[str, Any]:
    """Consolida todas as 4 classes (B3, EUA, Renda Fixa e Cripto) garantindo soma de pesos = 100%."""
    b3_df = calcular_custodia_b3(repo)
    eua_df, eua_res = calcular_custodia_internacional(repo)
    rf_df, rf_res = calcular_renda_fixa(repo)
    cripto_df, cripto_res = calcular_custodia_cripto(repo)
    meta = repo.get_metadados()

    val_b3 = float(b3_df["valor_atual"].sum()) if not b3_df.empty else 0.0
    custo_b3_aberto = float(b3_df.loc[b3_df["quantidade"] > 0, "custo_atual"].sum()) if not b3_df.empty else 0.0
    lucro_real_b3 = float(b3_df["lucro_realizado"].sum()) if not b3_df.empty else 0.0
    lucro_nreal_b3 = float(b3_df["lucro_nao_realizado"].sum()) if not b3_df.empty else 0.0
    prov_b3 = float(b3_df["proventos_recebidos"].sum()) if not b3_df.empty else 0.0

    val_eua = float(eua_res.get("total_brl", 0.0))
    custo_eua = float(eua_res.get("custo_brl", 0.0))
    lucro_eua = val_eua - custo_eua

    val_rf = float(rf_res.get("valor_liquido_atual", 0.0))
    val_rf_bruto = float(rf_res.get("valor_bruto_atual", 0.0))
    custo_rf = float(rf_res.get("total_ativo_custo", 0.0))
    lucro_rf_aberto = float(rf_res.get("lucro_liquido_aberto", 0.0))
    lucro_rf_real = float(rf_res.get("lucro_realizado", 0.0))

    val_cripto = float(cripto_res.get("valor_atual_liquido", 0.0))
    custo_cripto = float(cripto_res.get("custo_total", 0.0))
    lucro_cripto = float(cripto_res.get("lucro_real_brl", 0.0))

    classes = pd.DataFrame(
        [
            {
                "classe": "Ações B3",
                "valor_atual": val_b3,
                "custo_aberto": custo_b3_aberto,
                "lucro_aberto": lucro_nreal_b3,
                "lucro_realizado_e_proventos": lucro_real_b3 + prov_b3,
                "lucro_total": lucro_nreal_b3 + lucro_real_b3 + prov_b3,
            },
            {
                "classe": "Renda Fixa",
                "valor_atual": val_rf,
                "custo_aberto": custo_rf,
                "lucro_aberto": lucro_rf_aberto,
                "lucro_realizado_e_proventos": lucro_rf_real,
                "lucro_total": lucro_rf_aberto + lucro_rf_real,
            },
            {
                "classe": "Ações EUA",
                "valor_atual": val_eua,
                "custo_aberto": custo_eua,
                "lucro_aberto": lucro_eua,
                "lucro_realizado_e_proventos": 0.0,
                "lucro_total": lucro_eua,
            },
            {
                "classe": "Cripto",
                "valor_atual": val_cripto,
                "custo_aberto": custo_cripto,
                "lucro_aberto": lucro_cripto,
                "lucro_realizado_e_proventos": 0.0,
                "lucro_total": lucro_cripto,
            },
        ]
    )

    patrimonio_total = float(classes["valor_atual"].sum())
    classes["peso"] = (classes["valor_atual"] / patrimonio_total) if patrimonio_total > 0 else 0.0
    classes["rentabilidade_aberta"] = (classes["lucro_aberto"] / classes["custo_aberto"]).where(
        classes["custo_aberto"] > 0, 0.0
    )

    # XIRR global a partir dos fluxos reais (compras/aplicações negativos, vendas/resgates/proventos positivos + valor atual)
    fluxos_xirr: list[tuple[date, float]] = []
    ops = repo.get_operacoes()
    aportes_eua = repo.get_aportes_caixa("ACAO_EUA")
    vet_medio = (
        float(aportes_eua["valor_brl"].sum() / aportes_eua["valor_usd"].sum())
        if not aportes_eua.empty and aportes_eua["valor_usd"].sum() > 0
        else float(eua_res.get("usdbrl_atual", 5.0))
    )
    if not ops.empty:
        for op in ops.itertuples(index=False):
            if op.tipo == "TRANSFERENCIA":
                continue
            fator = vet_medio if op.moeda == "USD" else 1.0
            tx_brl = float(op.taxa) * fator if op.taxa_moeda == op.moeda else 0.0
            if op.tipo == "COMPRA":
                fluxos_xirr.append((op.data.date(), -(float(op.quantidade) * float(op.preco_unitario) * fator + tx_brl)))
            elif op.tipo == "VENDA":
                fluxos_xirr.append((op.data.date(), float(op.quantidade) * float(op.preco_unitario) * fator - tx_brl))

    if not rf_df.empty:
        for r in rf_df.itertuples(index=False):
            fluxos_xirr.append((pd.Timestamp(r.data_compra).date(), -float(r.valor_aplicado)))
            if r.status == "RESGATADO" and r.data_resgate:
                fluxos_xirr.append((pd.Timestamp(r.data_resgate).date(), float(r.valor_resgatado_liquido)))

    provs = repo.get_proventos()
    if not provs.empty:
        for pr in provs.itertuples(index=False):
            fluxos_xirr.append((pr.data.date(), float(pr.valor_total)))

    if patrimonio_total > 0:
        fluxos_xirr.append((date.today(), patrimonio_total))

    xirr_val = calcular_xirr(fluxos_xirr)

    saldo_conta_b3 = float(meta.get("saldo_conta_b3", 0.0))
    aportes_all = repo.get_aportes_caixa()
    total_aportado_caixa = (
        float(aportes_all["valor_brl"].sum()) if not aportes_all.empty else 0.0
    ) + float(rf_res.get("total_ativo_custo", 0.0))

    return {
        "classes": classes,
        "b3": b3_df,
        "eua": eua_df,
        "eua_resumo": eua_res,
        "rf": rf_df,
        "rf_resumo": rf_res,
        "cripto": cripto_df,
        "cripto_resumo": cripto_res,
        "totais": {
            "patrimonio_total": patrimonio_total,
            "patrimonio_com_rf_bruto": patrimonio_total - val_rf + val_rf_bruto,
            "saldo_conta_b3": saldo_conta_b3,
            "patrimonio_com_caixa": patrimonio_total + saldo_conta_b3 + float(eua_res.get("caixa_brl", 0.0)),
            "custo_aberto_total": float(classes["custo_aberto"].sum()),
            "lucro_aberto_total": float(classes["lucro_aberto"].sum()),
            "lucro_realizado_total": lucro_real_b3 + lucro_rf_real,
            "proventos_totais": prov_b3,
            "lucro_geral": float(classes["lucro_total"].sum()),
            "total_aportado_caixa": total_aportado_caixa,
            "xirr": xirr_val,
        },
    }
