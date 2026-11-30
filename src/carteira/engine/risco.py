"""Análise de risco, correlação, drawdown, retornos mensais e posições encerradas."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from carteira.db.repository import PortfolioRepository
from carteira.engine.custodia import calcular_custodia_b3
from carteira.market.bcb import SERIE_CDI_DIARIO


def calcular_metricas_risco(
    repo: PortfolioRepository,
    ativos_excluidos: list[str] | None = None,
    anos_janela: int | None = 5,
) -> dict[str, Any]:
    """Calcula retorno anualizado, volatilidade, Sharpe, drawdown, correlação e retornos diários."""
    excl = {t.upper() for t in (ativos_excluidos or [])}
    ativos = repo.get_ativos()
    if ativos.empty:
        return {}

    # Filtra ativos com posição aberta ou relevantes (exclui watchlist sem cotações ou excluídos)
    ativos_sel = ativos[~ativos["ticker"].isin(excl)].copy()
    precos = repo.get_precos_mercado(ativos_sel["yahoo_ticker"].tolist())
    if precos.empty:
        return {}

    map_yt = dict(zip(ativos_sel["yahoo_ticker"], ativos_sel["ticker"]))
    precos = precos.copy()
    precos["ticker"] = precos["yahoo_ticker"].map(map_yt)

    fech = precos.pivot(index="data", columns="ticker", values="adj_close").sort_index()
    if anos_janela is not None and not fech.empty:
        dt_corte = fech.index.max() - pd.DateOffset(years=anos_janela)
        fech = fech[fech.index >= dt_corte]

    retornos = fech.pct_change(fill_method=None)

    # Taxa livre de risco anual média (CDI)
    cdi_df = repo.get_indices_bcb(SERIE_CDI_DIARIO)
    if not cdi_df.empty:
        rf_anual = float((1.0 + cdi_df["valor"].tail(252).mean() / 100.0) ** 252 - 1.0)
    else:
        rf_anual = 0.115

    resumo_rows = []
    drawdowns: dict[str, pd.Series] = {}

    for ticker in fech.columns:
        s_px = fech[ticker].dropna()
        s_ret = retornos[ticker].dropna()
        if len(s_ret) < 20:
            continue

        ret_anual = float((1.0 + s_ret.mean()) ** 252 - 1.0)
        vol_anual = float(s_ret.std(ddof=1) * np.sqrt(252))
        sharpe = (ret_anual - rf_anual) / vol_anual if vol_anual > 0 else 0.0

        pico = s_px.cummax()
        dd = (s_px / pico) - 1.0
        drawdowns[ticker] = dd
        max_dd = float(dd.min())
        dd_atual = float(dd.iloc[-1])

        resumo_rows.append(
            {
                "ticker": ticker,
                "pregoes": len(s_ret),
                "retorno_anualizado": ret_anual,
                "volatilidade_anual": vol_anual,
                "sharpe": sharpe,
                "max_drawdown": max_dd,
                "drawdown_atual": dd_atual,
                "retorno_acumulado_janela": float(s_px.iloc[-1] / s_px.iloc[0] - 1.0),
            }
        )

    resumo_df = (
        pd.DataFrame(resumo_rows).sort_values("sharpe", ascending=False).reset_index(drop=True)
        if resumo_rows
        else pd.DataFrame()
    )
    correlacao = retornos.corr(min_periods=60)
    dd_df = pd.DataFrame(drawdowns)

    return {
        "fechamentos": fech,
        "retornos": retornos,
        "resumo": resumo_df,
        "correlacao": correlacao,
        "drawdowns": dd_df,
        "rf_anual": rf_anual,
    }


def calendario_retornos_mensais(fechamentos: pd.DataFrame, ticker: str) -> pd.DataFrame:
    """Retorna tabela Ano x Mês (1..12) + Ano acumulado com retornos percentuais do ativo."""
    if fechamentos.empty or ticker not in fechamentos.columns:
        return pd.DataFrame()
    s = fechamentos[ticker].dropna()
    if s.empty:
        return pd.DataFrame()
    mensal = s.resample("ME").last().pct_change().dropna()
    if mensal.empty:
        return pd.DataFrame()

    df = pd.DataFrame({"ano": mensal.index.year, "mes": mensal.index.month, "ret": mensal.values})
    tabela = df.pivot(index="ano", columns="mes", values="ret")
    nomes_meses = {
        1: "Jan", 2: "Fev", 3: "Mar", 4: "Abr", 5: "Mai", 6: "Jun",
        7: "Jul", 8: "Ago", 9: "Set", 10: "Out", 11: "Nov", 12: "Dez",
    }
    tabela = tabela.rename(columns=nomes_meses)
    # Retorno composto anual
    anual = mensal.groupby(mensal.index.year).apply(lambda x: float(np.prod(1.0 + x) - 1.0))
    tabela["Ano"] = anual
    return tabela.sort_index(ascending=False)


def analisar_posicoes_encerradas(repo: PortfolioRepository) -> dict[str, Any]:
    """Auditoria completa de posições encerradas (ex.: PETR4) e vendas realizadas."""
    custodia = calcular_custodia_b3(repo)
    ops = repo.get_operacoes("ACAO_BR")
    provs = repo.get_proventos("ACAO_BR")

    if custodia.empty:
        return {"encerradas": pd.DataFrame(), "vendas_detalhe": pd.DataFrame(), "detalhes": {}}

    encerradas = custodia[custodia["status"] == "ENCERRADA"].copy()
    detalhes: dict[str, dict[str, Any]] = {}

    for row in encerradas.itertuples(index=False):
        t = row.ticker
        ops_t = ops[ops["ticker"] == t].copy() if not ops.empty else pd.DataFrame()
        compras = ops_t[ops_t["tipo"] == "COMPRA"].copy()
        vendas = ops_t[ops_t["tipo"] == "VENDA"].copy()
        provs_t = provs[provs["ticker"] == t].copy() if not provs.empty else pd.DataFrame()

        valor_compras = float((compras["quantidade"] * compras["preco_unitario"]).sum()) if not compras.empty else 0.0
        valor_vendas = float((vendas["quantidade"] * vendas["preco_unitario"]).sum()) if not vendas.empty else 0.0
        taxas = float(ops_t["taxa"].sum()) if not ops_t.empty else 0.0
        lucro_vendas = valor_vendas - valor_compras - taxas
        total_proventos = float(provs_t["valor_total"].sum()) if not provs_t.empty else 0.0
        resultado_total = lucro_vendas + total_proventos
        custo_com_taxas = valor_compras + (float(compras["taxa"].sum()) if not compras.empty else 0.0)
        retorno_simples = (resultado_total / custo_com_taxas) if custo_com_taxas > 0 else 0.0

        prov_por_tipo = (
            provs_t.groupby("tipo")["valor_total"].sum().to_dict() if not provs_t.empty else {}
        )

        detalhes[t] = {
            "ticker": t,
            "nome": row.nome,
            "compras": compras,
            "vendas": vendas,
            "proventos": provs_t,
            "proventos_por_tipo": prov_por_tipo,
            "resumo": {
                "valor_compras": valor_compras,
                "valor_vendas": valor_vendas,
                "taxas": taxas,
                "lucro_vendas": lucro_vendas,
                "proventos_recebidos": total_proventos,
                "resultado_total": resultado_total,
                "retorno_simples": retorno_simples,
            },
        }

    vendas_todas = ops[ops["tipo"] == "VENDA"].copy() if not ops.empty else pd.DataFrame()
    return {
        "encerradas": encerradas,
        "vendas_detalhe": vendas_todas,
        "detalhes": detalhes,
    }
