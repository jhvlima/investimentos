"""Motor contábil e cambial para Ações Internacionais (EUA em USD e BRL)."""

from __future__ import annotations

from typing import Any

import pandas as pd

from carteira.db.repository import PortfolioRepository


def _calcular_vet_medio_ate(aportes_eua: pd.DataFrame, data: pd.Timestamp) -> float:
    """Retorna o VET ponderado (R$/US$) das remessas feitas até `data`."""
    if aportes_eua.empty:
        return 0.0
    sub = aportes_eua[aportes_eua["data"] <= data]
    if sub.empty:
        sub = aportes_eua
    usd_sum = sub["valor_usd"].fillna(0.0).sum()
    brl_sum = sub["valor_brl"].fillna(0.0).sum()
    if usd_sum > 0:
        return float(brl_sum / usd_sum)
    return float(sub["cambio_vet"].dropna().mean()) if not sub["cambio_vet"].dropna().empty else 0.0


def calcular_custodia_internacional(
    repo: PortfolioRepository,
    usdbrl_override: float | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Calcula custódia EUA em USD e BRL, separando efeito do ativo e efeito cambial."""
    ativos = repo.get_ativos("ACAO_EUA")
    if ativos.empty:
        return pd.DataFrame(), {"usdbrl_atual": 0.0, "total_usd": 0.0, "total_brl": 0.0}

    ops = repo.get_operacoes("ACAO_EUA")
    aportes = repo.get_aportes_caixa("ACAO_EUA")
    proventos = repo.get_proventos("ACAO_EUA")
    latest = repo.get_latest_prices()

    usdbrl_info = latest.get("USDBRL=X")
    usdbrl_atual = float(usdbrl_override) if usdbrl_override is not None else (
        float(usdbrl_info["close"]) if usdbrl_info else _calcular_vet_medio_ate(aportes, pd.Timestamp.max)
    )
    data_cambio = usdbrl_info["data"] if usdbrl_info else None

    prov_map = proventos.groupby("ativo_id")["valor_total"].sum().to_dict() if not proventos.empty else {}

    # Alocação FIFO de remessas USD para determinar o VET exato de cada compra
    lotes_usd: list[list[float]] = []  # [usd_disponivel, vet]
    if not aportes.empty:
        for ap in aportes.sort_values("data").itertuples(index=False):
            usd = float(ap.valor_usd or 0.0)
            vet = float(ap.cambio_vet) if pd.notna(ap.cambio_vet) and ap.cambio_vet else (
                float(ap.valor_brl) / usd if usd > 0 else usdbrl_atual
            )
            if usd > 0:
                lotes_usd.append([usd, vet])

    def consumir_usd_fifo(valor_usd: float, data_op: pd.Timestamp) -> float:
        restante = valor_usd
        custo_brl = 0.0
        for lote in lotes_usd:
            if restante <= 1e-9:
                break
            if lote[0] <= 1e-9:
                continue
            usar = min(lote[0], restante)
            custo_brl += usar * lote[1]
            lote[0] -= usar
            restante -= usar
        if restante > 1e-9:
            custo_brl += restante * (_calcular_vet_medio_ate(aportes, data_op) or usdbrl_atual)
        return custo_brl

    # Pré-calcula custo BRL de cada operação em ordem cronológica global de compras
    custo_brl_por_op: dict[int, float] = {}
    if not ops.empty:
        for op in ops.sort_values(["data", "id"]).itertuples(index=False):
            if op.tipo == "COMPRA":
                usd_op = float(op.quantidade) * float(op.preco_unitario) + float(op.taxa)
                custo_brl_por_op[int(op.id)] = consumir_usd_fifo(usd_op, op.data)

    rows: list[dict[str, Any]] = []
    for ativo in ativos.itertuples(index=False):
        aid = int(ativo.id)
        ops_a = ops[ops["ativo_id"] == aid].sort_values(["data", "id"]) if not ops.empty else pd.DataFrame()

        qtd = 0.0
        custo_usd = 0.0
        custo_brl = 0.0
        lucro_realizado_usd = 0.0
        lucro_realizado_brl = 0.0

        for op in ops_a.itertuples(index=False):
            q = float(op.quantidade)
            p = float(op.preco_unitario)
            tx = float(op.taxa)
            if op.tipo == "COMPRA":
                qtd += q
                custo_usd += q * p + tx
                custo_brl += custo_brl_por_op.get(int(op.id), (q * p + tx) * usdbrl_atual)
            elif op.tipo == "VENDA":
                pm_u = (custo_usd / qtd) if qtd > 1e-9 else 0.0
                pm_b = (custo_brl / qtd) if qtd > 1e-9 else 0.0
                q_ef = min(q, qtd) if qtd > 0 else q
                lucro_realizado_usd += (q * p - tx) - pm_u * q_ef
                lucro_realizado_brl += (q * p - tx) * usdbrl_atual - pm_b * q_ef
                qtd = max(0.0, qtd - q)
                custo_usd = max(0.0, custo_usd - pm_u * q_ef)
                custo_brl = max(0.0, custo_brl - pm_b * q_ef)

        pm_usd = (custo_usd / qtd) if qtd > 1e-9 else 0.0
        vet_efetivo = (custo_brl / custo_usd) if custo_usd > 1e-9 else 0.0
        info_p = latest.get(ativo.yahoo_ticker)
        cot_usd = float(info_p["close"]) if info_p else 0.0
        data_cot = info_p["data"] if info_p else None

        valor_atual_usd = qtd * cot_usd
        valor_atual_brl = valor_atual_usd * usdbrl_atual
        lucro_usd = valor_atual_usd - custo_usd
        lucro_brl = valor_atual_brl - custo_brl

        # Decomposição: ganho do ativo em BRL (a câmbio constante) + ganho cambial
        efeito_ativo_brl = lucro_usd * vet_efetivo if vet_efetivo > 0 else 0.0
        efeito_cambio_brl = lucro_brl - efeito_ativo_brl

        rent_usd = (valor_atual_usd / custo_usd - 1.0) if custo_usd > 0 else 0.0
        rent_brl = (valor_atual_brl / custo_brl - 1.0) if custo_brl > 0 else 0.0

        rows.append(
            {
                "ativo_id": aid,
                "ticker": ativo.ticker,
                "yahoo_ticker": ativo.yahoo_ticker,
                "nome": ativo.nome,
                "setor": ativo.setor,
                "quantidade": qtd,
                "preco_medio_usd": pm_usd,
                "custo_usd": custo_usd,
                "vet_medio": vet_efetivo,
                "custo_brl": custo_brl,
                "cotacao_usd": cot_usd,
                "data_cotacao": data_cot,
                "valor_atual_usd": valor_atual_usd,
                "valor_atual_brl": valor_atual_brl,
                "lucro_usd": lucro_usd,
                "lucro_brl": lucro_brl,
                "lucro_realizado_usd": lucro_realizado_usd,
                "lucro_realizado_brl": lucro_realizado_brl,
                "efeito_ativo_brl": efeito_ativo_brl,
                "efeito_cambio_brl": efeito_cambio_brl,
                "proventos_usd": float(prov_map.get(aid, 0.0)),
                "rentabilidade_usd": rent_usd,
                "rentabilidade_brl": rent_brl,
            }
        )

    df = pd.DataFrame(rows)
    tot_brl = df["valor_atual_brl"].sum() if not df.empty else 0.0
    if not df.empty:
        df["peso_classe"] = (df["valor_atual_brl"] / tot_brl) if tot_brl > 0 else 0.0

    usd_remetido = float(aportes["valor_usd"].fillna(0.0).sum()) if not aportes.empty else 0.0
    brl_remetido = float(aportes["valor_brl"].fillna(0.0).sum()) if not aportes.empty else 0.0
    usd_gasto = float(df["custo_usd"].sum()) if not df.empty else 0.0
    caixa_usd = max(0.0, usd_remetido - usd_gasto)

    resumo = {
        "usdbrl_atual": usdbrl_atual,
        "data_cambio": data_cambio,
        "total_usd": float(df["valor_atual_usd"].sum()) if not df.empty else 0.0,
        "total_brl": float(tot_brl),
        "custo_usd": usd_gasto,
        "custo_brl": float(df["custo_brl"].sum()) if not df.empty else 0.0,
        "remetido_usd": usd_remetido,
        "remetido_brl": brl_remetido,
        "caixa_usd": caixa_usd,
        "caixa_brl": caixa_usd * usdbrl_atual,
    }
    return df, resumo
