"""Testes unitários do Controle Financeiro Pessoal (orçamento, metas e auditoria de fluxo)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from carteira.db import PortfolioRepository
from carteira.engine import analisar_controle_financeiro


def test_controle_financeiro_planejado_vs_realizado_e_patrimonio_ao_vivo(tmp_path: Path) -> None:
    repo = PortfolioRepository(tmp_path / "cf.db")

    # Patrimônio de investimento simples: 10 ações a R$ 50 = R$ 500 + conta corrente R$ 300 = R$ 800
    aid = repo.upsert_ativo("ITUB4", "ITUB4.SA", "Itaú", "ACAO_BR", "Bancos", "BRL")
    repo.insert_operacao("2025-01-10", aid, "COMPRA", 10.0, 50.0)
    repo.upsert_precos_mercado(
        pd.DataFrame(
            [
                {
                    "yahoo_ticker": "ITUB4.SA",
                    "data": "2026-10-30",
                    "open": 50.0,
                    "high": 50.0,
                    "low": 50.0,
                    "close": 50.0,
                    "adj_close": 50.0,
                    "volume": 100.0,
                    "dividends": 0.0,
                    "stock_splits": 0.0,
                }
            ]
        )
    )
    repo.set_saldo_conta("valor_em_conta_corrente", 300.0)

    # Metas de 2026 (soma = 100%)
    repo.upsert_orcamento_meta(2026, "Investimentos", 0.30)
    repo.upsert_orcamento_meta(2026, "Uso Livre", 0.20)
    repo.upsert_orcamento_meta(2026, "Grandes Objetivos", 0.50)

    # Renda e gastos de Jan/2026 (R$ 1000 renda)
    repo.upsert_orcamento_mensal(2026, 1, renda_planejada=1000.0, renda_real=1000.0)
    repo.upsert_gasto_mensal(2026, 1, "Ações", 200.0)
    repo.upsert_gasto_mensal(2026, 1, "Bitcoin", 150.0)  # soma R$ 350 em Investimentos vs R$ 300 planejado
    repo.upsert_gasto_mensal(2026, 1, "Uso Livre", 180.0)

    # Controle anual
    repo.upsert_controle_resumo_mensal(2025, 1, 2000.0, "monitor", 700.0)
    repo.upsert_controle_resumo_mensal(2026, 1, 1000.0, "livros", 200.0)

    cf = analisar_controle_financeiro(repo, ano=2026)

    assert cf["patrimonio"]["total_investido"] == pytest.approx(500.0)
    assert cf["patrimonio"]["valor_em_conta_corrente"] == pytest.approx(300.0)
    assert cf["patrimonio"]["patrimonio_liquido_total"] == pytest.approx(800.0)

    comp = cf["comparacao"].set_index("categoria")
    # Ações (200) + Bitcoin (150) agrupados em Investimentos (350) vs meta 30% de 1000 (300)
    assert comp.loc["Investimentos", "planejado"] == pytest.approx(300.0)
    assert comp.loc["Investimentos", "realizado"] == pytest.approx(350.0)
    assert comp.loc["Investimentos", "diferenca"] == pytest.approx(50.0)
    assert comp.loc["Uso Livre", "realizado"] == pytest.approx(180.0)

    # Auditoria de fluxo somando 2025 (fallback 700) + 2026 (consumo Uso Livre 180; exclui Ações+Bitcoin 350):
    # recebido 3000, gastos consumo 880, patrimônio+conta 800 -> conhecidas 1680, desconhecidas 1320
    aud = cf["auditoria"]
    assert aud["total_recebido"] == pytest.approx(3000.0)
    assert aud["total_gasto_registrado"] == pytest.approx(880.0)
    assert aud["total_investido_registrado"] == pytest.approx(350.0)
    assert aud["saidas_conhecidas"] == pytest.approx(1680.0)
    assert aud["saidas_desconhecidas"] == pytest.approx(1320.0)
    assert "saldo_conta_corretora" in cf["patrimonio"]

    # Matriz mensal planejada: Jan/2026 usa renda_base 1000 * (30% Investimentos, 20% Uso Livre, 50% Grandes Objetivos)
    mat_p = cf["matriz_planejado"]
    jan_p = mat_p[mat_p["mes"] == 1].iloc[0]
    assert jan_p["renda_base"] == pytest.approx(1000.0)
    assert jan_p["Investimentos"] == pytest.approx(300.0)
    assert jan_p["Uso Livre"] == pytest.approx(200.0)
    assert jan_p["Grandes Objetivos"] == pytest.approx(500.0)
    assert jan_p["Total Planejado"] == pytest.approx(1000.0)

    # Matriz unificada de 2026: planilha única sem colunas duplicadas (Total Categorias / Maiores Gastos removidas)
    assert set([2025, 2026]).issubset(set(cf["anos_disponiveis"]))
    mat_u26 = cf["matriz_unificada"].set_index("mes")
    assert "Total Categorias" not in mat_u26.columns
    assert "Maiores Gastos" not in mat_u26.columns
    assert mat_u26.loc[1, "renda_real"] == pytest.approx(1000.0)
    assert mat_u26.loc[1, "Ações"] == pytest.approx(200.0)
    assert mat_u26.loc[1, "Bitcoin"] == pytest.approx(150.0)
    assert mat_u26.loc[1, "Total Gastos"] == pytest.approx(530.0)
    assert mat_u26.loc[1, "Notas / Compras"] == "livros"
    assert mat_u26.loc[1, "Saldo"] == pytest.approx(470.0)

    # Em ano só com Controle (2025), fallback usa total_recebido e Gastos Registrados / Total Gastos no Saldo
    cf25 = analisar_controle_financeiro(repo, ano=2025)
    mat_u25 = cf25["matriz_unificada"].set_index("mes")
    assert mat_u25.loc[1, "renda_real"] == pytest.approx(2000.0)
    assert mat_u25.loc[1, "Gastos Registrados"] == pytest.approx(700.0)
    assert mat_u25.loc[1, "Total Gastos"] == pytest.approx(700.0)
    assert mat_u25.loc[1, "Notas / Compras"] == "monitor"
    assert mat_u25.loc[1, "Saldo"] == pytest.approx(1300.0)
