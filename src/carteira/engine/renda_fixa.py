"""Motor de precificação composta (base 252), IR regressivo e IOF para Renda Fixa."""

from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from carteira.db.repository import PortfolioRepository
from carteira.market.bcb import SERIE_CDI_DIARIO

# Tabela regressiva de IOF (dias corridos 1..29 -> alíquota sobre o rendimento)
TABELA_IOF: dict[int, float] = {
    1: 0.96, 2: 0.93, 3: 0.90, 4: 0.86, 5: 0.83, 6: 0.80, 7: 0.76, 8: 0.73, 9: 0.70, 10: 0.66,
    11: 0.63, 12: 0.60, 13: 0.56, 14: 0.53, 15: 0.50, 16: 0.46, 17: 0.43, 18: 0.40, 19: 0.36, 20: 0.33,
    21: 0.30, 22: 0.26, 23: 0.23, 24: 0.20, 25: 0.16, 26: 0.13, 27: 0.10, 28: 0.06, 29: 0.03,
}


def aliquota_ir_renda_fixa(dias_corridos: int, isento_ir: bool = False) -> float:
    """Retorna a alíquota regressiva de IR da Renda Fixa brasileira."""
    if isento_ir:
        return 0.0
    if dias_corridos <= 180:
        return 0.225
    if dias_corridos <= 360:
        return 0.20
    if dias_corridos <= 720:
        return 0.175
    return 0.15


def aliquota_iof(dias_corridos: int) -> float:
    if dias_corridos <= 0:
        return 0.0
    return TABELA_IOF.get(dias_corridos, 0.0)


def contar_dias_uteis(inicio: date, fim: date) -> int:
    """Conta dias úteis entre `inicio` (exclusivo) e `fim` (inclusivo)."""
    if fim <= inicio:
        return 0
    return int(np.busday_count(inicio.isoformat(), fim.isoformat()))


def calcular_fator_cdi(
    cdi_df: pd.DataFrame,
    data_compra: date,
    data_ref: date,
    pct_cdi: float,
    taxa_fallback_anual: float = 0.1415,
) -> tuple[float, int]:
    """Capitaliza diariamente o CDI oficial do BCB (série 12) entre data_compra e data_ref."""
    if data_ref <= data_compra:
        return 1.0, 0

    if cdi_df is not None and not cdi_df.empty:
        mask = (cdi_df["data"].dt.date > data_compra) & (cdi_df["data"].dt.date <= data_ref)
        sub = cdi_df.loc[mask]
        if not sub.empty:
            taxas_diarias = (sub["valor"].astype(float) / 100.0) * pct_cdi
            fator = float(np.prod(1.0 + taxas_diarias.to_numpy()))
            # Se houver dias úteis entre a última data da série BCB e data_ref, extrapola pela última taxa conhecida
            ult_data = sub["data"].max().date()
            du_extra = contar_dias_uteis(ult_data, data_ref)
            if du_extra > 0:
                ult_taxa = float(sub["valor"].iloc[-1]) / 100.0 * pct_cdi
                fator *= (1.0 + ult_taxa) ** du_extra
            return fator, len(sub) + du_extra

    du = contar_dias_uteis(data_compra, data_ref)
    taxa_diaria_eq = (1.0 + taxa_fallback_anual) ** (1.0 / 252.0) - 1.0
    return float((1.0 + taxa_diaria_eq * pct_cdi) ** du), du


def calcular_valor_bruto_titulo(
    valor_aplicado: float,
    tipo_indexador: str,
    taxa_contratada: float,
    data_compra: date,
    data_ref: date,
    cdi_df: pd.DataFrame | None = None,
) -> tuple[float, int]:
    """Calcula o valor bruto na curva para CDI pós-fixado, Prefixado (base 252) ou IPCA+."""
    if data_ref <= data_compra:
        return valor_aplicado, 0

    if tipo_indexador == "CDI":
        fator, du = calcular_fator_cdi(cdi_df, data_compra, data_ref, pct_cdi=taxa_contratada)
        return valor_aplicado * fator, du

    du = contar_dias_uteis(data_compra, data_ref)
    if tipo_indexador == "PREFIXADO":
        fator = (1.0 + taxa_contratada) ** (du / 252.0)
        return valor_aplicado * fator, du

    # IPCA+ (aproximação na curva com taxa real contratada + IPCA médio 4.5% a.a. se não fornecido)
    fator = (1.0 + taxa_contratada) ** (du / 252.0) * (1.0 + 0.045) ** (du / 252.0)
    return valor_aplicado * fator, du


def calcular_renda_fixa(
    repo: PortfolioRepository,
    data_base: date | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Calcula a posição atual e resgatada de todos os títulos de Renda Fixa."""
    titulos = repo.get_renda_fixa_titulos()
    if titulos.empty:
        return pd.DataFrame(), {
            "total_aportado": 0.0,
            "total_ativo_custo": 0.0,
            "valor_bruto_atual": 0.0,
            "valor_liquido_atual": 0.0,
            "ir_estimado": 0.0,
            "total_resgatado_liquido": 0.0,
            "lucro_realizado": 0.0,
            "lucro_liquido_aberto": 0.0,
        }

    resgates = repo.get_renda_fixa_resgates()
    cdi_df = repo.get_indices_bcb(SERIE_CDI_DIARIO)
    ref = data_base or date.today()

    resg_map: dict[int, pd.DataFrame] = {}
    if not resgates.empty:
        for tid, grp in resgates.groupby("titulo_id"):
            resg_map[int(tid)] = grp

    rows: list[dict[str, Any]] = []
    for t in titulos.itertuples(index=False):
        tid = int(t.id)
        dt_compra = t.data_compra.date()
        dt_venc = t.data_vencimento.date() if pd.notna(t.data_vencimento) else None
        resg_t = resg_map.get(tid)

        if resg_t is not None and not resg_t.empty:
            dt_resg = resg_t["data_resgate"].max().date()
            val_resg_bruto = float(resg_t["valor_bruto"].sum())
            val_resg_liq = float(resg_t["valor_liquido"].sum())
            taxas_r = float(resg_t["taxas"].sum())
            dias_corridos = max(0, (dt_resg - dt_compra).days)
            lucro_real = val_resg_liq - float(t.valor_aplicado)
            rows.append(
                {
                    "id": tid,
                    "data_compra": dt_compra.isoformat(),
                    "emissor": t.emissor,
                    "produto": t.produto,
                    "tipo_indexador": t.tipo_indexador,
                    "taxa_contratada": float(t.taxa_contratada),
                    "valor_aplicado": float(t.valor_aplicado),
                    "data_vencimento": dt_venc.isoformat() if dt_venc else None,
                    "status": "RESGATADO",
                    "dias_corridos": dias_corridos,
                    "dias_uteis": contar_dias_uteis(dt_compra, dt_resg),
                    "valor_bruto_atual": 0.0,
                    "iof_estimado": 0.0,
                    "aliquota_ir": 0.0,
                    "ir_estimado": 0.0,
                    "valor_liquido_atual": 0.0,
                    "data_resgate": dt_resg.isoformat(),
                    "valor_resgatado_bruto": val_resg_bruto,
                    "valor_resgatado_liquido": val_resg_liq,
                    "taxas_resgate": taxas_r,
                    "lucro_realizado": lucro_real,
                    "lucro_liquido_aberto": 0.0,
                    "rentabilidade_liquida": lucro_real / float(t.valor_aplicado),
                    "observacao": t.observacao,
                }
            )
            continue

        dt_calc = min(ref, dt_venc) if dt_venc else ref
        valor_bruto, du = calcular_valor_bruto_titulo(
            valor_aplicado=float(t.valor_aplicado),
            tipo_indexador=t.tipo_indexador,
            taxa_contratada=float(t.taxa_contratada),
            data_compra=dt_compra,
            data_ref=dt_calc,
            cdi_df=cdi_df,
        )
        dias_corridos = max(0, (dt_calc - dt_compra).days)
        rend_bruto = max(0.0, valor_bruto - float(t.valor_aplicado))
        iof_val = rend_bruto * aliquota_iof(dias_corridos)
        base_ir = max(0.0, rend_bruto - iof_val)
        aliq_ir = aliquota_ir_renda_fixa(dias_corridos, isento_ir=bool(t.isento_ir))
        ir_val = base_ir * aliq_ir
        valor_liquido = valor_bruto - iof_val - ir_val
        lucro_liq = valor_liquido - float(t.valor_aplicado)

        rows.append(
            {
                "id": tid,
                "data_compra": dt_compra.isoformat(),
                "emissor": t.emissor,
                "produto": t.produto,
                "tipo_indexador": t.tipo_indexador,
                "taxa_contratada": float(t.taxa_contratada),
                "valor_aplicado": float(t.valor_aplicado),
                "data_vencimento": dt_venc.isoformat() if dt_venc else None,
                "status": "ATIVO",
                "dias_corridos": dias_corridos,
                "dias_uteis": du,
                "valor_bruto_atual": valor_bruto,
                "iof_estimado": iof_val,
                "aliquota_ir": aliq_ir,
                "ir_estimado": ir_val,
                "valor_liquido_atual": valor_liquido,
                "data_resgate": None,
                "valor_resgatado_bruto": 0.0,
                "valor_resgatado_liquido": 0.0,
                "taxas_resgate": 0.0,
                "lucro_realizado": 0.0,
                "lucro_liquido_aberto": lucro_liq,
                "rentabilidade_liquida": lucro_liq / float(t.valor_aplicado),
                "observacao": t.observacao,
            }
        )

    df = pd.DataFrame(rows)
    ativos_rf = df[df["status"] == "ATIVO"]
    tot_liq = float(ativos_rf["valor_liquido_atual"].sum())
    df["peso_classe"] = (df["valor_liquido_atual"] / tot_liq) if tot_liq > 0 else 0.0

    resumo = {
        "total_aportado": float(df["valor_aplicado"].sum()),
        "total_ativo_custo": float(ativos_rf["valor_aplicado"].sum()),
        "valor_bruto_atual": float(ativos_rf["valor_bruto_atual"].sum()),
        "valor_liquido_atual": tot_liq,
        "ir_estimado": float(ativos_rf["ir_estimado"].sum()),
        "total_resgatado_liquido": float(df["valor_resgatado_liquido"].sum()),
        "lucro_realizado": float(df["lucro_realizado"].sum()),
        "lucro_liquido_aberto": float(ativos_rf["lucro_liquido_aberto"].sum()),
        "cdi_ultima_data": cdi_df["data"].max().date().isoformat() if not cdi_df.empty else None,
    }
    return df, resumo
