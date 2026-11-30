"""Testes do motor de Renda Fixa: prefixado (base 252), % CDI composto e IR regressivo."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from carteira.db import PortfolioRepository
from carteira.engine import aliquota_iof, aliquota_ir_renda_fixa, calcular_renda_fixa
from carteira.market.bcb import SERIE_CDI_DIARIO


def test_aliquotas_ir_e_iof() -> None:
    assert aliquota_ir_renda_fixa(100) == 0.225
    assert aliquota_ir_renda_fixa(200) == 0.20
    assert aliquota_ir_renda_fixa(500) == 0.175
    assert aliquota_ir_renda_fixa(800) == 0.15
    assert aliquota_ir_renda_fixa(100, isento_ir=True) == 0.0
    assert aliquota_iof(1) == 0.96
    assert aliquota_iof(30) == 0.0


def test_prefixado_ltn_e_cdb_cdi_composto(tmp_path: Path) -> None:
    repo = PortfolioRepository(tmp_path / "rf.db")

    # Injeta CDI diário de 0,05% ao dia para todos os dias úteis de 2025-07-01 a 2026-07-01
    datas = pd.date_range("2025-07-01", "2026-07-01", freq="B")
    repo.upsert_indices_bcb(
        SERIE_CDI_DIARIO,
        pd.DataFrame({"data": datas.strftime("%Y-%m-%d"), "valor": 0.05}),
    )

    # 1. LTN Prefixada 13,38% a.a. (não pode virar 38% do CDI!)
    repo.insert_renda_fixa_titulo(
        data_compra="2025-07-16",
        emissor="Tesouro Nacional",
        produto="LTN 13,38% a.a",
        tipo_indexador="PREFIXADO",
        taxa_contratada=0.1338,
        quantidade=1.0,
        preco_unitario=573.37,
        valor_aplicado=573.37,
        data_vencimento="2030-01-01",
    )

    # 2. CDB 100% CDI
    repo.insert_renda_fixa_titulo(
        data_compra="2025-07-01",
        emissor="Banco Inter",
        produto="CDB 100% CDI",
        tipo_indexador="CDI",
        taxa_contratada=1.0,
        quantidade=1.0,
        preco_unitario=100.0,
        valor_aplicado=100.0,
        data_vencimento="2027-07-01",
    )

    df, res = calcular_renda_fixa(repo, data_base=date(2026, 7, 1))
    ltn = df[df["tipo_indexador"] == "PREFIXADO"].iloc[0]
    cdb = df[df["tipo_indexador"] == "CDI"].iloc[0]

    # ~251 dias úteis -> LTN deve render próximo de 13,38% bruto (~R$ 649,7)
    esperado_ltn = 573.37 * (1.1338 ** (ltn["dias_uteis"] / 252.0))
    assert ltn["valor_bruto_atual"] == pytest.approx(esperado_ltn, rel=1e-4)
    assert ltn["aliquota_ir"] == 0.20  # 350 dias -> 20%
    assert ltn["valor_liquido_atual"] < ltn["valor_bruto_atual"]

    # CDB 100% CDI com 0,05% ao dia composto
    esperado_cdb = 100.0 * (1.0005 ** cdb["dias_uteis"])
    assert cdb["valor_bruto_atual"] == pytest.approx(esperado_cdb, rel=1e-4)
    assert cdb["aliquota_ir"] == 0.175  # 365 dias -> 17.5%
    assert res["valor_liquido_atual"] == pytest.approx(ltn["valor_liquido_atual"] + cdb["valor_liquido_atual"])
