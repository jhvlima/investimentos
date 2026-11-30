"""Análise de proventos recebidos: histórico mensal/anual, breakdown por tipo e YoC."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pandas as pd

from carteira.db.repository import PortfolioRepository
from carteira.engine.custodia import calcular_custodia_b3


def analisar_proventos(
    repo: PortfolioRepository,
    data_base: date | None = None,
) -> dict[str, Any]:
    """Retorna séries completas de proventos (sem truncamentos) e YoC por ativo."""
    prov = repo.get_proventos()
    ref = pd.Timestamp(data_base or date.today())
    dt_12m = ref - pd.Timedelta(days=365)

    if prov.empty:
        return {
            "bruto": prov,
            "por_ativo": pd.DataFrame(),
            "anual": pd.DataFrame(),
            "mensal": pd.DataFrame(),
            "acumulado": pd.DataFrame(),
            "total_geral": 0.0,
            "total_12m": 0.0,
            "media_mensal_12m": 0.0,
        }

    prov = prov[prov["data"] <= ref].copy()
    prov["ano"] = prov["data"].dt.year
    prov["ano_mes"] = prov["data"].dt.strftime("%Y-%m")

    # 1. Série anual por tipo (sem limite de linhas e sem ano espúrio)
    anual = (
        prov.pivot_table(index="ano", columns="tipo", values="valor_total", aggfunc="sum", fill_value=0.0)
        .sort_index()
    )
    for col in ("DIVIDENDO", "JCP", "RENDIMENTO", "LEILAO_FRACAO"):
        if col not in anual.columns:
            anual[col] = 0.0
    anual["TOTAL"] = anual.sum(axis=1)
    anual = anual.reset_index()

    # 2. Série mensal (por tipo e por ativo)
    mensal = (
        prov.groupby(["ano_mes", "ticker", "tipo"], as_index=False)["valor_total"]
        .sum()
        .sort_values(["ano_mes", "ticker"])
    )

    # 3. Acumulado diário
    diario = prov.groupby("data", as_index=False)["valor_total"].sum().sort_values("data")
    diario["acumulado"] = diario["valor_total"].cumsum()

    # 4. Breakdown por ativo + YoC
    por_tipo = prov.pivot_table(
        index="ticker", columns="tipo", values="valor_total", aggfunc="sum", fill_value=0.0
    )
    for col in ("DIVIDENDO", "JCP", "RENDIMENTO", "LEILAO_FRACAO"):
        if col not in por_tipo.columns:
            por_tipo[col] = 0.0
    por_tipo["total"] = por_tipo.sum(axis=1)

    prov_12m = (
        prov[prov["data"] >= dt_12m]
        .groupby("ticker")["valor_total"]
        .sum()
        .rename("proventos_12m")
    )

    custodia = calcular_custodia_b3(repo, data_base=ref)
    por_ativo = por_tipo.join(prov_12m, how="left").fillna({"proventos_12m": 0.0}).reset_index()
    if not custodia.empty:
        meta = custodia[["ticker", "nome", "setor", "status", "quantidade", "custo_atual", "total_comprado", "valor_atual"]]
        por_ativo = meta.merge(por_ativo, on="ticker", how="left").fillna(
            {"DIVIDENDO": 0.0, "JCP": 0.0, "RENDIMENTO": 0.0, "LEILAO_FRACAO": 0.0, "total": 0.0, "proventos_12m": 0.0}
        )
        base_custo = por_ativo["custo_atual"].where(por_ativo["custo_atual"] > 0, por_ativo["total_comprado"])
        por_ativo["yoc_12m"] = (por_ativo["proventos_12m"] / base_custo).where(base_custo > 0, 0.0)
        por_ativo["yoc_total"] = (por_ativo["total"] / por_ativo["total_comprado"]).where(
            por_ativo["total_comprado"] > 0, 0.0
        )
        por_ativo = por_ativo.sort_values("total", ascending=False).reset_index(drop=True)

    total_geral = float(prov["valor_total"].sum())
    total_12m = float(prov.loc[prov["data"] >= dt_12m, "valor_total"].sum())

    return {
        "bruto": prov,
        "por_ativo": por_ativo,
        "anual": anual,
        "mensal": mensal,
        "acumulado": diario,
        "total_geral": total_geral,
        "total_12m": total_12m,
        "media_mensal_12m": total_12m / 12.0,
    }
