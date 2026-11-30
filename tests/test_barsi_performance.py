"""Testes de Método Barsi (DPA de mercado), Proventos, Consolidação (soma 100%) e XIRR."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from carteira.db import PortfolioRepository
from carteira.engine import (
    analisar_proventos,
    calcular_barsi,
    calcular_xirr,
    consolidar_carteira,
)


def test_xirr_anual_exato() -> None:
    # Aplica R$ 1000 em 01/01/2025 e resgata R$ 1100 exatamente 1 ano depois -> ~10% a.a.
    taxa = calcular_xirr([(date(2025, 1, 1), -1000.0), (date(2026, 1, 1), 1100.0)])
    assert taxa is not None
    assert taxa == pytest.approx(0.10, abs=0.002)


def test_barsi_usa_dpa_mercado_mesmo_em_compra_recente(tmp_path: Path) -> None:
    repo = PortfolioRepository(tmp_path / "barsi.db")
    bbas_id = repo.upsert_ativo("BBAS3", "BBAS3.SA", "Banco do Brasil", "ACAO_BR", "Bancos", "BRL", besst=True)
    repo.insert_operacao("2026-10-01", bbas_id, "COMPRA", 10.0, 20.0)

    # 5 anos de dividendos de mercado = R$ 1,20 por ano -> preço-teto (6%) = R$ 20,00
    precos_rows = []
    for ano in range(2022, 2027):
        precos_rows.append(
            {
                "yahoo_ticker": "BBAS3.SA",
                "data": f"{ano}-06-15",
                "open": 18.0,
                "high": 18.0,
                "low": 18.0,
                "close": 16.0 if ano == 2026 else 18.0,
                "adj_close": 16.0,
                "volume": 1000.0,
                "dividends": 1.20,
                "stock_splits": 0.0,
            }
        )
    repo.upsert_precos_mercado(pd.DataFrame(precos_rows))

    df = calcular_barsi(repo, yield_alvo=0.06, anos=5, data_base=date(2026, 10, 30))
    row = df.iloc[0]
    assert row["dpa_mercado_5a"] == pytest.approx(1.20)
    assert row["dpa_pessoal_5a"] == 0.0  # acabou de comprar, não recebeu nada ainda
    assert row["preco_teto"] == pytest.approx(20.0)
    assert row["margem_seguranca"] == pytest.approx(0.25)  # (20 - 16) / 16
    assert bool(row["abaixo_teto"]) is True


def test_consolidacao_soma_100_por_cento_incluindo_eua(tmp_path: Path) -> None:
    repo = PortfolioRepository(tmp_path / "cons.db")
    b3_id = repo.upsert_ativo("ITSA4", "ITSA4.SA", "Itaúsa", "ACAO_BR", "Financeiro", "BRL")
    eua_id = repo.upsert_ativo("SCHD", "SCHD", "Schwab", "ACAO_EUA", "ETF", "USD")
    btc_id = repo.upsert_ativo("BTC", "BTC-BRL", "Bitcoin", "CRIPTO", "Cripto", "BRL")

    repo.insert_operacao("2025-01-01", b3_id, "COMPRA", 10.0, 10.0)
    repo.insert_operacao("2025-01-01", eua_id, "COMPRA", 1.0, 20.0, moeda="USD", taxa_moeda="USD")
    repo.insert_aporte_caixa("2025-01-01", "ACAO_EUA", valor_brl=100.0, valor_usd=20.0, cambio_vet=5.0)
    repo.insert_operacao("2025-01-01", btc_id, "COMPRA", 0.001, 100000.0, taxa_moeda="BTC")
    repo.insert_renda_fixa_titulo(
        "2025-01-01", "Tesouro", "LTN 10% a.a", "PREFIXADO", 0.10, 1.0, 100.0, 100.0, "2030-01-01"
    )
    repo.insert_provento("2025-06-01", b3_id, "DIVIDENDO", 10.0, 0.5, 5.0)
    repo.insert_provento("2026-06-01", b3_id, "JCP", 10.0, 0.5, 5.0)

    repo.upsert_precos_mercado(
        pd.DataFrame(
            [
                {"yahoo_ticker": "ITSA4.SA", "data": "2026-10-30", "open": 10.0, "high": 10.0, "low": 10.0, "close": 10.0, "adj_close": 10.0, "volume": 0.0, "dividends": 0.0, "stock_splits": 0.0},
                {"yahoo_ticker": "SCHD", "data": "2026-10-30", "open": 20.0, "high": 20.0, "low": 20.0, "close": 20.0, "adj_close": 20.0, "volume": 0.0, "dividends": 0.0, "stock_splits": 0.0},
                {"yahoo_ticker": "USDBRL=X", "data": "2026-10-30", "open": 5.0, "high": 5.0, "low": 5.0, "close": 5.0, "adj_close": 5.0, "volume": 0.0, "dividends": 0.0, "stock_splits": 0.0},
                {"yahoo_ticker": "BTC-BRL", "data": "2026-10-30", "open": 100000.0, "high": 100000.0, "low": 100000.0, "close": 100000.0, "adj_close": 100000.0, "volume": 0.0, "dividends": 0.0, "stock_splits": 0.0},
            ]
        )
    )

    cons = consolidar_carteira(repo)
    assert cons["classes"]["peso"].sum() == pytest.approx(1.0)
    assert cons["classes"].loc[cons["classes"]["classe"] == "Ações EUA", "valor_atual"].iloc[0] == pytest.approx(100.0)

    prov = analisar_proventos(repo, data_base=date(2026, 10, 30))
    assert prov["total_geral"] == pytest.approx(10.0)
    assert set(prov["anual"]["ano"]) == {2025, 2026}
