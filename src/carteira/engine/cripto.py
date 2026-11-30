"""Motor contábil para Criptoativos (considerando taxas descontadas em cripto e transferências)."""

from __future__ import annotations

from typing import Any

import pandas as pd

from carteira.db.repository import PortfolioRepository


def calcular_custodia_cripto(
    repo: PortfolioRepository,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Calcula saldo bruto, taxas em cripto, saldo líquido real, PM e lucro em R$."""
    ativos = repo.get_ativos("CRIPTO")
    if ativos.empty:
        return pd.DataFrame(), {"valor_atual_liquido": 0.0, "custo_total": 0.0, "total_aportes": 0.0}

    ops = repo.get_operacoes("CRIPTO")
    aportes = repo.get_aportes_caixa("CRIPTO")
    latest = repo.get_latest_prices()

    rows: list[dict[str, Any]] = []
    for ativo in ativos.itertuples(index=False):
        aid = int(ativo.id)
        ops_a = ops[ops["ativo_id"] == aid].sort_values(["data", "id"]) if not ops.empty else pd.DataFrame()

        qtd_bruta = 0.0
        taxas_cripto = 0.0
        custo_brl = 0.0
        lucro_realizado_brl = 0.0

        for op in ops_a.itertuples(index=False):
            q = float(op.quantidade)
            p = float(op.preco_unitario)
            tx = float(op.taxa)
            tx_cripto = tx if op.taxa_moeda != "BRL" else 0.0
            tx_brl = tx if op.taxa_moeda == "BRL" else 0.0

            if op.tipo == "COMPRA":
                qtd_bruta += q
                taxas_cripto += tx_cripto
                custo_brl += q * p + tx_brl
            elif op.tipo == "TRANSFERENCIA":
                # Transferência entre exchange e carteira própria consome apenas a taxa de rede
                taxas_cripto += tx_cripto
                custo_brl += tx_brl
            elif op.tipo == "VENDA":
                qtd_liq_antes = max(0.0, qtd_bruta - taxas_cripto)
                pm = (custo_brl / qtd_liq_antes) if qtd_liq_antes > 1e-12 else 0.0
                q_ef = min(q, qtd_liq_antes)
                custo_baixado = pm * q_ef
                lucro_realizado_brl += (q * p - tx_brl) - custo_baixado
                qtd_bruta = max(0.0, qtd_bruta - q)
                taxas_cripto += tx_cripto
                custo_brl = max(0.0, custo_brl - custo_baixado)

        qtd_liquida = max(0.0, qtd_bruta - taxas_cripto)
        pm_bruto = (custo_brl / qtd_bruta) if qtd_bruta > 1e-12 else 0.0
        pm_liquido = (custo_brl / qtd_liquida) if qtd_liquida > 1e-12 else 0.0

        info_p = latest.get(ativo.yahoo_ticker)
        cot = float(info_p["close"]) if info_p else 0.0
        data_cot = info_p["data"] if info_p else None

        valor_bruto = qtd_bruta * cot
        valor_liquido = qtd_liquida * cot
        custo_taxas_brl = taxas_cripto * cot
        lucro_mercado = valor_bruto - custo_brl
        lucro_real = valor_liquido - custo_brl
        rent_real = (valor_liquido / custo_brl - 1.0) if custo_brl > 0 else 0.0

        rows.append(
            {
                "ativo_id": aid,
                "ticker": ativo.ticker,
                "yahoo_ticker": ativo.yahoo_ticker,
                "nome": ativo.nome,
                "quantidade_bruta": qtd_bruta,
                "taxas_cripto": taxas_cripto,
                "quantidade_liquida": qtd_liquida,
                "preco_medio_bruto": pm_bruto,
                "preco_medio_liquido": pm_liquido,
                "custo_brl": custo_brl,
                "cotacao_brl": cot,
                "data_cotacao": data_cot,
                "valor_bruto_brl": valor_bruto,
                "valor_liquido_brl": valor_liquido,
                "impacto_taxas_brl": custo_taxas_brl,
                "lucro_mercado_brl": lucro_mercado,
                "lucro_real_brl": lucro_real,
                "lucro_realizado_brl": lucro_realizado_brl,
                "rentabilidade_real": rent_real,
            }
        )

    df = pd.DataFrame(rows)
    total_aportes = float(aportes["valor_brl"].sum()) if not aportes.empty else 0.0
    custo_total = float(df["custo_brl"].sum()) if not df.empty else 0.0
    caixa_residual = max(0.0, total_aportes - custo_total)

    resumo = {
        "valor_atual_bruto": float(df["valor_bruto_brl"].sum()) if not df.empty else 0.0,
        "valor_atual_liquido": float(df["valor_liquido_brl"].sum()) if not df.empty else 0.0,
        "custo_total": custo_total,
        "total_aportes": total_aportes,
        "caixa_residual_brl": caixa_residual,
        "lucro_real_brl": float(df["lucro_real_brl"].sum()) if not df.empty else 0.0,
    }
    return df, resumo
