"""Popula um banco SQLite com dados 100% fictícios para demonstração do dashboard."""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from carteira.db import PortfolioRepository
from carteira.market.bcb import SERIE_CDI_DIARIO


def gerar_demo(db_path: Path) -> None:
    if db_path.exists():
        db_path.unlink()
    repo = PortfolioRepository(db_path)

    # Ativos fictícios multi-classe
    itub = repo.upsert_ativo("ITUB4", "ITUB4.SA", "Itaú Unibanco", "ACAO_BR", "Bancos", "BRL", besst=True)
    taee = repo.upsert_ativo("TAEE11", "TAEE11.SA", "Taesa", "ACAO_BR", "Energia Elétrica", "BRL", besst=True)
    wege = repo.upsert_ativo("WEGE3", "WEGE3.SA", "WEG", "ACAO_BR", "Bens Industriais", "BRL", besst=False)
    voo = repo.upsert_ativo("VOO", "VOO", "Vanguard S&P 500 ETF", "ACAO_EUA", "ETF Internacional", "USD")
    btc = repo.upsert_ativo("BTC", "BTC-BRL", "Bitcoin", "CRIPTO", "Criptoativos", "BRL")

    # Operações fictícias
    repo.insert_operacao("2024-02-15", itub, "COMPRA", 100, 32.50, taxa=0.10, corretora="Corretora Demo")
    repo.insert_operacao("2024-06-10", taee, "COMPRA", 80, 34.80, taxa=0.08, corretora="Corretora Demo")
    repo.insert_operacao("2024-08-20", wege, "COMPRA", 50, 48.00, taxa=0.05, corretora="Corretora Demo")
    repo.insert_operacao("2025-07-15", wege, "VENDA", 50, 56.40, taxa=0.06, corretora="Corretora Demo")
    repo.insert_operacao("2025-01-15", voo, "COMPRA", 1.2, 540.00, moeda="USD", taxa_moeda="USD", corretora="Global Demo")
    repo.insert_operacao("2025-03-10", btc, "COMPRA", 0.0025, 480000.0, taxa=0.00002, taxa_moeda="BTC", corretora="Exchange Demo")

    # Aportes fictícios
    repo.insert_aporte_caixa("2024-02-14", "ACAO_BR", valor_brl=4000.0, corretora="Corretora Demo")
    repo.insert_aporte_caixa("2024-06-09", "ACAO_BR", valor_brl=5000.0, corretora="Corretora Demo")
    repo.insert_aporte_caixa("2025-01-14", "ACAO_EUA", valor_brl=3800.0, valor_usd=680.0, cambio_vet=5.5882, corretora="Global Demo")
    repo.insert_aporte_caixa("2025-03-09", "CRIPTO", valor_brl=1200.0, corretora="Exchange Demo")
    repo.set_saldo_conta("saldo_conta_b3", 950.0)

    # Proventos fictícios
    for dt_p, aid, tp, val in [
        ("2024-08-15", itub, "DIVIDENDO", 95.0),
        ("2024-11-20", taee, "JCP", 112.40),
        ("2025-02-18", itub, "JCP", 104.20),
        ("2025-05-12", taee, "DIVIDENDO", 138.60),
        ("2025-06-25", wege, "DIVIDENDO", 42.50),
        ("2025-11-18", itub, "DIVIDENDO", 121.00),
        ("2026-05-15", taee, "DIVIDENDO", 145.00),
    ]:
        repo.insert_provento(dt_p, aid, tp, 80.0, val / 80.0, val)

    # Renda fixa fictícia
    repo.insert_renda_fixa_titulo(
        "2024-05-02", "Banco Demo", "CDB 105% CDI", "CDI", 1.05, 1.0, 2500.0, 2500.0, "2027-05-02"
    )
    repo.insert_renda_fixa_titulo(
        "2025-01-10", "Tesouro Nacional", "LTN 13,50% a.a.", "PREFIXADO", 0.135, 1.0, 2000.0, 2000.0, "2029-01-01"
    )

    # Séries sintéticas de mercado e CDI
    datas = pd.date_range("2021-01-04", date.today(), freq="B")
    rng = np.random.default_rng(42)

    repo.upsert_indices_bcb(
        SERIE_CDI_DIARIO,
        pd.DataFrame({"data": datas.strftime("%Y-%m-%d"), "valor": 0.047}),
    )

    series_cfg = {
        "ITUB4.SA": (25.0, 0.00045, 0.014, 0.008),
        "TAEE11.SA": (31.0, 0.00025, 0.011, 0.012),
        "WEGE3.SA": (35.0, 0.00055, 0.017, 0.003),
        "VOO": (360.0, 0.00048, 0.011, 0.004),
        "USDBRL=X": (5.10, 0.00005, 0.007, 0.0),
        "BTC-BRL": (260000.0, 0.00075, 0.030, 0.0),
        "^BVSP": (115000.0, 0.00022, 0.012, 0.0),
        "^GSPC": (3800.0, 0.00045, 0.011, 0.0),
    }

    frames = []
    for yt, (p0, mu, sigma, div_step) in series_cfg.items():
        rets = rng.normal(mu, sigma, len(datas))
        px = p0 * np.cumprod(1.0 + rets)
        divs = np.zeros(len(datas))
        if div_step > 0:
            # 4 pagamentos por ano
            divs[::63] = px[::63] * div_step
        frames.append(
            pd.DataFrame(
                {
                    "yahoo_ticker": yt,
                    "data": datas.strftime("%Y-%m-%d"),
                    "open": px * 0.995,
                    "high": px * 1.01,
                    "low": px * 0.99,
                    "close": px,
                    "adj_close": px,
                    "volume": 1_000_000.0,
                    "dividends": divs,
                    "stock_splits": 0.0,
                }
            )
        )
    repo.upsert_precos_mercado(pd.concat(frames, ignore_index=True))
    # Controle Financeiro fictício
    repo.set_saldo_conta("valor_em_conta_corrente", 1850.0)
    for cat, pct in [
        ("Investimentos", 0.25),
        ("Uso Livre", 0.20),
        ("Reserva de Emergência", 0.15),
        ("Doações", 0.05),
        ("Educação / Cursos", 0.10),
        ("Grandes Objetivos", 0.15),
        ("Transporte", 0.10),
    ]:
        repo.upsert_orcamento_meta(2026, cat, pct)
    for mes in range(1, 7):
        repo.upsert_orcamento_mensal(2026, mes, renda_planejada=3000.0, renda_real=3000.0)
        repo.upsert_gasto_mensal(2026, mes, "Ações", 650.0, fonte="demo")
        repo.upsert_gasto_mensal(2026, mes, "Uso Livre", 520.0, fonte="demo")
        repo.upsert_gasto_mensal(2026, mes, "Reserva de Emergência", 450.0, fonte="demo")
        repo.upsert_gasto_mensal(2026, mes, "Transporte", 280.0, fonte="demo")
        repo.upsert_controle_resumo_mensal(2026, mes, 3000.0, "rotina" if mes % 2 else "curso online", 1900.0)

    print(f"Banco de demonstração criado com sucesso em: {db_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("data/demo.db"))
    args = parser.parse_args()
    gerar_demo(args.db)


if __name__ == "__main__":
    main()
