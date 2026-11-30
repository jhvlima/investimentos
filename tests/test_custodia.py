"""Testes unitários do motor de custódia B3 (PM, vendas, grupamento e bonificação)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from carteira.db import PortfolioRepository
from carteira.engine import calcular_custodia_b3
from carteira.ingest.normalizacao import normalizar_numero, normalizar_ticker, parse_indexador_rf


def _seed_preco(repo: PortfolioRepository, yahoo_ticker: str, preco: float, data: str = "2026-10-30") -> None:
    repo.upsert_precos_mercado(
        pd.DataFrame(
            [
                {
                    "yahoo_ticker": yahoo_ticker,
                    "data": data,
                    "open": preco,
                    "high": preco,
                    "low": preco,
                    "close": preco,
                    "adj_close": preco,
                    "volume": 1000.0,
                    "dividends": 0.0,
                    "stock_splits": 0.0,
                }
            ]
        )
    )


def test_normalizacao_basica() -> None:
    assert normalizar_ticker("VVAR3 - VIA VAREJO S.A.") == "BHIA3"
    assert normalizar_ticker("VIIA3") == "BHIA3"
    assert normalizar_ticker("PETR4 - PETROBRAS") == "PETR4"
    assert normalizar_numero("R$ 1.234,56") == pytest.approx(1234.56)
    assert normalizar_numero("R$ 0,02") == pytest.approx(0.02)
    assert normalizar_numero("-") is None
    assert parse_indexador_rf("LTN 13,38% a.a") == ("PREFIXADO", pytest.approx(0.1338))
    assert parse_indexador_rf("CDB 102% CDI") == ("CDI", pytest.approx(1.02))


def test_baixa_parcial_e_encerramento_com_taxas(tmp_path: Path) -> None:
    repo = PortfolioRepository(tmp_path / "test.db")
    vale_id = repo.upsert_ativo("VALE3", "VALE3.SA", "Vale", "ACAO_BR", "Materiais", "BRL")
    petr_id = repo.upsert_ativo("PETR4", "PETR4.SA", "Petrobras", "ACAO_BR", "Petróleo", "BRL")
    isae_id = repo.upsert_ativo("ISAE4", "ISAE4.SA", "ISA Energia", "ACAO_BR", "Energia", "BRL")
    assert isae_id > 0

    # VALE3: compra 2 a 80 (taxa 0.10), vende 1 a 100 (taxa 0.02), compra 1 a 60 (taxa 0.0)
    repo.insert_operacao("2021-01-01", vale_id, "COMPRA", 2.0, 80.0, taxa=0.10)
    repo.insert_operacao("2021-02-01", vale_id, "VENDA", 1.0, 100.0, taxa=0.02)
    repo.insert_operacao("2021-03-01", vale_id, "COMPRA", 1.0, 60.0, taxa=0.0)

    # PETR4: compra 10 a 30 (taxa 0.05), vende 10 a 50 (taxa 0.05), provento 20
    repo.insert_operacao("2021-01-01", petr_id, "COMPRA", 10.0, 30.0, taxa=0.05)
    repo.insert_operacao("2026-01-01", petr_id, "VENDA", 10.0, 50.0, taxa=0.05)
    repo.insert_provento("2025-05-01", petr_id, "DIVIDENDO", 10.0, 2.0, 20.0)

    _seed_preco(repo, "VALE3.SA", 75.0)
    _seed_preco(repo, "PETR4.SA", 45.0)
    _seed_preco(repo, "ISAE4.SA", 27.0)

    df = calcular_custodia_b3(repo).set_index("ticker")

    # VALE3: PM na venda = 80.05 -> lucro realizado = (100 - 0.02) - 80.05 = 19.93
    # Custo remanescente = 80.05 + 60.0 = 140.05 para 2 ações -> PM = 70.025
    assert df.loc["VALE3", "quantidade"] == pytest.approx(2.0)
    assert df.loc["VALE3", "custo_atual"] == pytest.approx(140.05)
    assert df.loc["VALE3", "preco_medio"] == pytest.approx(70.025)
    assert df.loc["VALE3", "lucro_realizado"] == pytest.approx(19.93)
    assert df.loc["VALE3", "lucro_nao_realizado"] == pytest.approx(150.0 - 140.05)

    # PETR4 encerrada: quantidade 0, custo aberto 0, lucro realizado 199.90, total = 219.90
    assert df.loc["PETR4", "status"] == "ENCERRADA"
    assert df.loc["PETR4", "quantidade"] == 0.0
    assert df.loc["PETR4", "custo_atual"] == 0.0
    assert df.loc["PETR4", "lucro_realizado"] == pytest.approx(199.90)
    assert df.loc["PETR4", "lucro_total"] == pytest.approx(219.90)

    # ISAE4 watchlist: zero erros/NaN, lucro total 0 (sem vazar proventos globais!)
    assert df.loc["ISAE4", "status"] == "WATCHLIST"
    assert df.loc["ISAE4", "lucro_total"] == 0.0
    assert df.loc["ISAE4", "preco_medio"] == 0.0


def test_grupamento_e_bonificacao(tmp_path: Path) -> None:
    repo = PortfolioRepository(tmp_path / "ev.db")
    bhia_id = repo.upsert_ativo("BHIA3", "BHIA3.SA", "Casas Bahia", "ACAO_BR", "Varejo", "BRL")
    itsa_id = repo.upsert_ativo("ITSA4", "ITSA4.SA", "Itaúsa", "ACAO_BR", "Financeiro", "BRL")

    # BHIA3: compra 20 ações gastando R$ 130, grupamento 20->1 -> 1 ação com PM R$ 130
    repo.insert_operacao("2021-01-01", bhia_id, "COMPRA", 20.0, 6.5, taxa=0.0)
    repo.insert_evento_corporativo("2023-12-18", bhia_id, "GRUPAMENTO", fator=20.0)
    _seed_preco(repo, "BHIA3.SA", 1.0)

    # ITSA4: compra 10 a R$ 11 (R$ 110) + bonificação 1 ação custo 0 -> 11 ações, PM = 10
    repo.insert_operacao("2021-01-01", itsa_id, "COMPRA", 10.0, 11.0, taxa=0.0)
    repo.insert_evento_corporativo("2022-11-14", itsa_id, "BONIFICACAO", quantidade_adicional=1.0, custo_unitario=0.0)
    _seed_preco(repo, "ITSA4.SA", 12.0)

    df = calcular_custodia_b3(repo).set_index("ticker")
    assert df.loc["BHIA3", "quantidade"] == pytest.approx(1.0)
    assert df.loc["BHIA3", "preco_medio"] == pytest.approx(130.0)
    assert df.loc["ITSA4", "quantidade"] == pytest.approx(11.0)
    assert df.loc["ITSA4", "preco_medio"] == pytest.approx(10.0)
