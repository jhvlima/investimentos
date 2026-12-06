"""Testes unitários dos helpers de lançamento direto em tabela (app/components/inline_entry.py)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import sys

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.components.inline_entry import (
    extract_candidate_rows,
    save_inline_aportes,
    save_inline_controle_resumo,
    save_inline_gastos_mensais,
    save_inline_operacoes,
    save_inline_proventos,
    save_inline_renda_fixa,
    save_inline_renda_planejada,
)
from carteira.db import PortfolioRepository


def test_extract_candidate_rows_captures_row0_and_appended_rows() -> None:
    df = pd.DataFrame(
        [
            {"Ticker": "PETR4", "Qtd": 10.0},
            {"Ticker": "VALE3", "Qtd": 5.0},
            {"Ticker": "ITUB4", "Qtd": 20.0},
        ]
    )
    # Sem edição na Row 0 e sem linhas adicionadas (orig_len == 3)
    assert extract_candidate_rows(df, {"edited_rows": {1: {"Qtd": 6.0}}}, original_row_count=3) == []

    # Com Row 0 editada e 1 linha adicionada ao final (orig_len == 2)
    cands = extract_candidate_rows(
        df,
        {"edited_rows": {0: {"Ticker": "PETR4"}}},
        original_row_count=2,
    )
    assert [c["Ticker"] for c in cands] == ["PETR4", "ITUB4"]

    # Quando Streamlit serializa chave "0" como string
    cands_str = extract_candidate_rows(
        df.iloc[:2],
        {"edited_rows": {"0": {"Ticker": "PETR4"}}},
        original_row_count=2,
    )
    assert [c["Ticker"] for c in cands_str] == ["PETR4"]


def test_save_inline_operacoes_persists_chronologically_and_creates_asset(tmp_path: Path) -> None:
    repo = PortfolioRepository(tmp_path / "ops.db")
    aid_petr = repo.upsert_ativo("PETR4", "PETR4.SA", nome="Petrobras PN", classe="ACAO_BR", setor="Petróleo", besst=True)
    repo.insert_operacao("2025-05-10", aid_petr, "COMPRA", 10.0, 36.0, corretora="Rico")

    saved, errs = save_inline_operacoes(
        repo,
        [
            {"Data": date(2025, 2, 1), "Ticker": "WEGE3", "Tipo": "COMPRA", "Qtd": 5.0, "Preço Unit.": 52.0, "Taxa": 0.0, "Corretora": "Rico", "Obs.": "retroativa"},
            {"Data": date(2025, 3, 15), "Ticker": "PETR4", "Tipo": "COMPRA", "Qtd": 15.0, "Preço Unit.": 34.0, "Taxa": 1.0, "Corretora": "", "Obs.": ""},
        ],
        classe="ACAO_BR",
        moeda="BRL",
        default_corretora="Rico",
    )
    assert errs == []
    assert saved == 2

    ops = repo.get_operacoes("ACAO_BR")
    # Repositório ordena por data ASC: fevereiro, março, maio
    assert ops["ticker"].tolist() == ["WEGE3", "PETR4", "PETR4"]
    ativos = repo.get_ativos("ACAO_BR").set_index("ticker")
    assert ativos.loc["WEGE3", "yahoo_ticker"] == "WEGE3.SA"
    assert ativos.loc["PETR4", "nome"] == "Petrobras PN"


def test_save_inline_renda_fixa_and_proventos(tmp_path: Path) -> None:
    repo = PortfolioRepository(tmp_path / "rf_prov.db")

    saved_rf, errs_rf = save_inline_renda_fixa(
        repo,
        [
            {
                "Compra": date(2025, 1, 10),
                "Emissor": "Banco Inter",
                "Produto": "CDB 105% CDI",
                "Indexador": "CDI",
                "Taxa": 1.05,
                "Vencimento": date(2027, 1, 10),
                "Isento IR": False,
                "Aplicado": 2500.0,
            }
        ],
    )
    assert errs_rf == []
    assert saved_rf == 1
    rf_df = repo.get_renda_fixa_titulos()
    assert len(rf_df) == 1
    assert rf_df.iloc[0]["valor_aplicado"] == pytest.approx(2500.0)

    saved_p, errs_p = save_inline_proventos(
        repo,
        [
            {
                "Data": date(2025, 4, 20),
                "Ticker": "BBAS3",
                "Tipo": "JCP",
                "Qtd Base": 100.0,
                "Preço Unit.": 0.0,
                "Valor Total": 45.0,
                "Moeda": "BRL",
            }
        ],
    )
    assert errs_p == []
    assert saved_p == 1
    prov = repo.get_proventos()
    assert prov["ticker"].tolist() == ["BBAS3"]
    assert prov.iloc[0]["preco_unitario"] == pytest.approx(0.45)


def test_save_inline_aportes_and_controle_financeiro(tmp_path: Path) -> None:
    repo = PortfolioRepository(tmp_path / "ap_cf.db")

    saved_ap, errs_ap = save_inline_aportes(
        repo,
        [
            {"Data": date(2025, 6, 1), "Corretora": "Inter / Avenue", "Classe": "ACAO_EUA", "Valor (R$)": 1140.0, "Valor (US$)": 200.0}
        ],
    )
    assert errs_ap == []
    assert saved_ap == 1
    ap = repo.get_aportes_caixa()
    assert ap.iloc[0]["cambio_vet"] == pytest.approx(5.70)

    saved_g, errs_g = save_inline_gastos_mensais(
        repo,
        [{"Mês": "Março", "Categoria": "Ações", "Valor (R$)": 900.0, "Renda Real (opc.)": 6000.0, "Observação": "Aporte mês"}],
        ano=2026,
    )
    assert errs_g == []
    assert saved_g == 2
    assert repo.get_orcamento_mensal(2026).iloc[0]["renda_real"] == pytest.approx(6000.0)
    assert repo.get_gastos_mensais(2026).iloc[0]["valor"] == pytest.approx(900.0)

    saved_c, errs_c = save_inline_controle_resumo(
        repo,
        [{"Mês": "Abril", "Total Recebido": 6500.0, "Compras / Eventos": "Monitor", "Total Gasto": 3100.0}],
        ano=2026,
    )
    assert errs_c == []
    assert saved_c == 1
    ctrl = repo.get_controle_resumo_mensal(2026)
    assert ctrl.iloc[0]["compras"] == "Monitor"
    assert ctrl.iloc[0]["total_gasto"] == pytest.approx(3100.0)

    saved_rp, errs_rp = save_inline_renda_planejada(
        repo,
        [{"Mês": "Fevereiro", "Renda Planejada (R$)": 7200.0}],
        ano=2026,
    )
    assert errs_rp == []
    assert saved_rp == 1
    om = repo.get_orcamento_mensal(2026)
    feb = om[om["mes"] == 2].iloc[0]
    assert feb["renda_planejada"] == pytest.approx(7200.0)
