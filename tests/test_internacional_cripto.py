"""Testes de Ações EUA (custo VET FIFO + marcação atual por USDBRL) e Cripto."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from carteira.db import PortfolioRepository
from carteira.engine import calcular_custodia_cripto, calcular_custodia_internacional


def test_internacional_usa_cotacao_atual_e_vet_fifo(tmp_path: Path) -> None:
    repo = PortfolioRepository(tmp_path / "eua.db")
    ttwo_id = repo.upsert_ativo("TTWO", "TTWO", "Take-Two", "ACAO_EUA", "Tech", "USD")

    # Remessa 1: US$ 20 a VET 5.50 (R$ 110); Remessa 2: US$ 30 a VET 5.00 (R$ 150)
    repo.insert_aporte_caixa("2026-03-01", "ACAO_EUA", valor_brl=110.0, valor_usd=20.0, cambio_vet=5.50)
    repo.insert_aporte_caixa("2026-05-01", "ACAO_EUA", valor_brl=150.0, valor_usd=30.0, cambio_vet=5.00)

    # Compra 1: US$ 20 (0.1 ação a US$ 200) -> consome remessa 1 (R$ 110)
    # Compra 2: US$ 20 (0.1 ação a US$ 200) -> consome remessa 2 (R$ 100)
    repo.insert_operacao("2026-03-02", ttwo_id, "COMPRA", 0.1, 200.0, moeda="USD", taxa_moeda="USD")
    repo.insert_operacao("2026-05-02", ttwo_id, "COMPRA", 0.1, 200.0, moeda="USD", taxa_moeda="USD")

    repo.upsert_precos_mercado(
        pd.DataFrame(
            [
                {"yahoo_ticker": "TTWO", "data": "2026-10-30", "open": 250.0, "high": 250.0, "low": 250.0, "close": 250.0, "adj_close": 250.0, "volume": 100.0, "dividends": 0.0, "stock_splits": 0.0},
                {"yahoo_ticker": "USDBRL=X", "data": "2026-10-30", "open": 5.20, "high": 5.20, "low": 5.20, "close": 5.20, "adj_close": 5.20, "volume": 0.0, "dividends": 0.0, "stock_splits": 0.0},
            ]
        )
    )

    df, res = calcular_custodia_internacional(repo)
    row = df.iloc[0]

    assert row["custo_usd"] == pytest.approx(40.0)
    assert row["custo_brl"] == pytest.approx(210.0)  # 110 + 100 via FIFO!
    assert row["valor_atual_usd"] == pytest.approx(50.0)  # 0.2 * 250
    # Valor atual em reais DEVE usar cotação atual (50 * 5.20 = 260), nunca PM!
    assert row["valor_atual_brl"] == pytest.approx(260.0)
    assert row["lucro_brl"] == pytest.approx(50.0)
    assert row["efeito_ativo_brl"] + row["efeito_cambio_brl"] == pytest.approx(row["lucro_brl"])
    assert res["caixa_usd"] == pytest.approx(10.0)


def test_cripto_desconta_taxas_em_btc_e_transferencia(tmp_path: Path) -> None:
    repo = PortfolioRepository(tmp_path / "btc.db")
    btc_id = repo.upsert_ativo("BTC", "BTC-BRL", "Bitcoin", "CRIPTO", "Criptoativos", "BRL")

    repo.insert_operacao("2025-07-01", btc_id, "COMPRA", 0.00100, 500000.0, taxa=0.00001, taxa_moeda="BTC", moeda="BRL")
    repo.insert_operacao("2025-11-14", btc_id, "TRANSFERENCIA", 0.00099, 0.0, taxa=0.00002, taxa_moeda="BTC", moeda="BRL")
    repo.upsert_precos_mercado(
        pd.DataFrame(
            [{"yahoo_ticker": "BTC-BRL", "data": "2026-10-30", "open": 600000.0, "high": 600000.0, "low": 600000.0, "close": 600000.0, "adj_close": 600000.0, "volume": 0.0, "dividends": 0.0, "stock_splits": 0.0}]
        )
    )

    df, res = calcular_custodia_cripto(repo)
    row = df.iloc[0]
    assert row["quantidade_bruta"] == pytest.approx(0.00100)
    assert row["taxas_cripto"] == pytest.approx(0.00003)
    assert row["quantidade_liquida"] == pytest.approx(0.00097)
    assert row["custo_brl"] == pytest.approx(500.0)
    assert row["valor_liquido_brl"] == pytest.approx(0.00097 * 600000.0)
    assert res["valor_atual_liquido"] == pytest.approx(582.0)
