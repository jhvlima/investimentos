"""Método Barsi corrigido: DPA médio de mercado (5 anos), preço-teto e margem de segurança."""

from __future__ import annotations

from datetime import date

import pandas as pd

from carteira.db.repository import PortfolioRepository
from carteira.engine.custodia import calcular_custodia_b3


def calcular_barsi(
    repo: PortfolioRepository,
    yield_alvo: float = 0.06,
    anos: int = 5,
    data_base: date | None = None,
) -> pd.DataFrame:
    """Calcula preço-teto (DPA_mercado / yield_alvo) usando dividendos de mercado de `anos` anos."""
    custodia = calcular_custodia_b3(repo)
    if custodia.empty:
        return pd.DataFrame()

    ref = pd.Timestamp(data_base or date.today())
    dt_janela = ref - pd.Timedelta(days=int(anos * 365.25))
    dt_12m = ref - pd.Timedelta(days=365)

    tickers_yahoo = custodia["yahoo_ticker"].dropna().unique().tolist()
    precos = repo.get_precos_mercado(tickers_yahoo)
    proventos_pessoais = repo.get_proventos("ACAO_BR")

    rows = []
    for pos in custodia.itertuples(index=False):
        # 1. DPA médio de mercado (Yahoo Finance dividends, já ajustados por splits pelo Yahoo)
        dpa_mercado_5a = 0.0
        dpa_mercado_12m = 0.0
        if not precos.empty:
            p_at = precos[(precos["yahoo_ticker"] == pos.yahoo_ticker) & (precos["data"] <= ref)]
            if not p_at.empty:
                div_5a = float(p_at.loc[p_at["data"] >= dt_janela, "dividends"].fillna(0.0).sum())
                div_12m = float(p_at.loc[p_at["data"] >= dt_12m, "dividends"].fillna(0.0).sum())
                dpa_mercado_5a = div_5a / float(anos)
                dpa_mercado_12m = div_12m

        # 2. DPA pessoal (referência comparativa: apenas o que o usuário recebeu nos últimos 5 anos)
        dpa_pessoal_5a = 0.0
        if not proventos_pessoais.empty:
            pp = proventos_pessoais[
                (proventos_pessoais["ticker"] == pos.ticker)
                & (proventos_pessoais["data"] >= dt_janela)
                & (proventos_pessoais["data"] <= ref)
                & (proventos_pessoais["tipo"].isin(["DIVIDENDO", "JCP", "RENDIMENTO"]))
            ]
            if not pp.empty:
                dpa_pessoal_5a = float(pp["preco_unitario"].fillna(0.0).sum()) / float(anos)

        cot = float(pos.cotacao_atual)
        preco_teto = (dpa_mercado_5a / yield_alvo) if yield_alvo > 0 else 0.0
        margem = ((preco_teto - cot) / cot) if cot > 0 else 0.0
        dy_12m_mercado = (dpa_mercado_12m / cot) if cot > 0 else 0.0
        dy_medio_5a = (dpa_mercado_5a / cot) if cot > 0 else 0.0

        rows.append(
            {
                "ticker": pos.ticker,
                "nome": pos.nome,
                "setor": pos.setor,
                "besst": bool(pos.besst),
                "status": pos.status,
                "peso_carteira": float(pos.peso_carteira),
                "dpa_mercado_5a": dpa_mercado_5a,
                "dpa_pessoal_5a": dpa_pessoal_5a,
                "dpa_mercado_12m": dpa_mercado_12m,
                "preco_teto": preco_teto,
                "cotacao_atual": cot,
                "margem_seguranca": margem,
                "dy_medio_5a": dy_medio_5a,
                "dy_12m_mercado": dy_12m_mercado,
                "abaixo_teto": bool(cot > 0 and cot <= preco_teto),
            }
        )

    df = pd.DataFrame(rows)
    return df.sort_values(["besst", "margem_seguranca"], ascending=[False, False]).reset_index(drop=True)
