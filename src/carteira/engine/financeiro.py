"""Motor analítico de Controle Financeiro Pessoal integrado ao patrimônio de investimentos."""

from __future__ import annotations

from typing import Any

import pandas as pd

from carteira.db.repository import PortfolioRepository
from carteira.engine.performance import consolidar_carteira
from carteira.ingest.migrar_controle import MESES_NOMES

# Mapeia subcategorias de gastos reais para a categoria equivalente no orçamento planejado
MAPA_GASTO_PARA_META: dict[str, str] = {
    "Ações": "Investimentos",
    "Bitcoin": "Investimentos",
    "Investimentos": "Investimentos",
    "Uso Livre": "Uso Livre",
    "Reserva de Emergência": "Reserva de Emergência",
    "Doações": "Doações",
    "Educação / Cursos": "Educação / Cursos",
    "Grandes Objetivos": "Grandes Objetivos",
    "Transporte": "Transporte",
    "Viagem": "Viagem",
}

CATEGORIAS_INVESTIMENTO: set[str] = {
    "Ações",
    "Bitcoin",
    "Investimentos",
    "Reserva de Emergência",
}


def _consolidar_ano_unificado(
    mensal_y: pd.DataFrame,
    gastos_y: pd.DataFrame,
    res_y: pd.DataFrame,
) -> dict[str, Any]:
    """Consolida série mensal (1..12) e totais anuais de um ano combinando orçamento, gastos e controle."""
    base = pd.DataFrame({"mes": list(range(1, 13))})
    base["mes_nome"] = base["mes"].map(MESES_NOMES)

    has_mensal_real = not mensal_y.empty and float(mensal_y["renda_real"].fillna(0.0).max()) > 0.0
    if not mensal_y.empty:
        base = base.merge(mensal_y[["mes", "renda_planejada", "renda_real"]], on="mes", how="left")
    else:
        base["renda_planejada"] = 0.0
        base["renda_real"] = 0.0
    base[["renda_planejada", "renda_real"]] = base[["renda_planejada", "renda_real"]].fillna(0.0)

    if not res_y.empty:
        res_sub = res_y[["mes", "total_recebido", "compras", "total_gasto"]].rename(
            columns={
                "total_recebido": "_res_recebido",
                "compras": "_res_compras",
                "total_gasto": "_res_gasto",
            }
        )
        base = base.merge(res_sub, on="mes", how="left")
    else:
        base["_res_recebido"] = 0.0
        base["_res_compras"] = ""
        base["_res_gasto"] = 0.0

    base[["_res_recebido", "_res_gasto"]] = base[["_res_recebido", "_res_gasto"]].fillna(0.0)
    base["_res_compras"] = base["_res_compras"].fillna("").astype(str).str.strip()

    if not has_mensal_real:
        base["renda_real"] = base["_res_recebido"]

    gastos_pos = (
        gastos_y[gastos_y["valor"] > 0].copy()
        if not gastos_y.empty
        else pd.DataFrame(columns=["mes", "categoria", "valor", "observacao"])
    )
    usa_fallback_controle = gastos_pos.empty

    if not usa_fallback_controle:
        gastos_mes = gastos_pos.groupby("mes")["valor"].sum().rename("total_gastos")
        invest_mes = (
            gastos_pos[gastos_pos["categoria"].isin(CATEGORIAS_INVESTIMENTO)]
            .groupby("mes")["valor"]
            .sum()
            .rename("total_investido_mes")
        )
        consumo_mes = (
            gastos_pos[~gastos_pos["categoria"].isin(CATEGORIAS_INVESTIMENTO)]
            .groupby("mes")["valor"]
            .sum()
            .rename("total_consumo_mes")
        )
        base = (
            base.merge(gastos_mes, on="mes", how="left")
            .merge(invest_mes, on="mes", how="left")
            .merge(consumo_mes, on="mes", how="left")
        )
        base[["total_gastos", "total_investido_mes", "total_consumo_mes"]] = base[
            ["total_gastos", "total_investido_mes", "total_consumo_mes"]
        ].fillna(0.0)
    else:
        base["total_gastos"] = base["_res_gasto"]
        base["total_investido_mes"] = 0.0
        base["total_consumo_mes"] = base["_res_gasto"]

    obs_por_mes: dict[int, str] = {}
    if not gastos_y.empty:
        for mes_val, grp in gastos_y.groupby("mes"):
            notas_mes = list(
                dict.fromkeys(
                    str(o).strip()
                    for o in grp["observacao"].fillna("")
                    if str(o).strip() != ""
                )
            )
            if notas_mes:
                obs_por_mes[int(mes_val)] = ", ".join(notas_mes)

    notas_finais = [
        res_comp if res_comp else obs_por_mes.get(int(mes_v), "")
        for mes_v, res_comp in zip(base["mes"], base["_res_compras"])
    ]
    base["Notas / Compras"] = notas_finais
    base["saldo_mensal"] = base["renda_real"] - base["total_gastos"]

    total_recebido = float(base["renda_real"].sum())
    total_investido = float(base["total_investido_mes"].sum())
    total_consumo = float(base["total_consumo_mes"].sum())
    total_gasto = total_investido + total_consumo
    qtd_compras = int(base["Notas / Compras"].astype(str).str.strip().ne("").sum())

    return {
        "base": base,
        "gastos_pos": gastos_pos,
        "usa_fallback_controle": usa_fallback_controle,
        "resumo_anual": {
            "total_recebido": total_recebido,
            "total_investido": total_investido,
            "total_consumo": total_consumo,
            "total_gasto": total_gasto,
            "qtd_compras": qtd_compras,
            "saldo_anual": total_recebido - total_gasto,
        },
    }


def analisar_controle_financeiro(
    repo: PortfolioRepository,
    ano: int | None = None,
    anos_auditoria: list[int] | None = None,
) -> dict[str, Any]:
    """Consolida patrimônio ao vivo + conta corrente, Planejado vs. Realizado e auditoria de fluxo."""
    cons = consolidar_carteira(repo)
    meta_db = repo.get_metadados()
    valor_em_conta = float(meta_db.get("valor_em_conta_corrente", 0.0))

    classes_df = cons["classes"].set_index("classe") if not cons["classes"].empty else pd.DataFrame()
    val_b3 = float(classes_df.loc["Ações B3", "valor_atual"]) if "Ações B3" in classes_df.index else 0.0
    val_rf = float(classes_df.loc["Renda Fixa", "valor_atual"]) if "Renda Fixa" in classes_df.index else 0.0
    val_eua = float(classes_df.loc["Ações EUA", "valor_atual"]) if "Ações EUA" in classes_df.index else 0.0
    val_cripto = float(classes_df.loc["Cripto", "valor_atual"]) if "Cripto" in classes_df.index else 0.0
    total_investido = val_b3 + val_rf + val_eua + val_cripto
    patrimonio_liquido_total = total_investido + valor_em_conta

    metas_all = repo.get_orcamento_metas()
    mensal_all = repo.get_orcamento_mensal()
    gastos_all = repo.get_gastos_mensais()
    resumo_all = repo.get_controle_resumo_mensal()

    anos_orcamento = sorted(
        set(metas_all["ano"].tolist() if not metas_all.empty else [])
        | set(mensal_all["ano"].tolist() if not mensal_all.empty else [])
        | set(gastos_all["ano"].tolist() if not gastos_all.empty else []),
        reverse=True,
    )
    anos_controle = sorted(set(resumo_all["ano"].tolist() if not resumo_all.empty else []))
    anos_disponiveis = sorted(set(anos_orcamento) | set(anos_controle), reverse=True)
    ano_sel = ano if ano is not None else (anos_orcamento[0] if anos_orcamento else (anos_disponiveis[0] if anos_disponiveis else 2026))

    # 1. Consolidação unificada por ano (para Auditoria, Histórico e ano selecionado)
    consolidados_por_ano: dict[int, dict[str, Any]] = {}
    resumo_anual_rows: list[dict[str, Any]] = []
    anos_para_consolidar = sorted(set(anos_disponiveis) | {int(ano_sel)})
    for y in anos_para_consolidar:
        mensal_y = mensal_all[mensal_all["ano"] == y].copy() if not mensal_all.empty else pd.DataFrame()
        gastos_y = gastos_all[gastos_all["ano"] == y].copy() if not gastos_all.empty else pd.DataFrame()
        res_y = resumo_all[resumo_all["ano"] == y].copy() if not resumo_all.empty else pd.DataFrame()
        unif_y = _consolidar_ano_unificado(mensal_y, gastos_y, res_y)
        consolidados_por_ano[int(y)] = unif_y
        if y in anos_disponiveis:
            resumo_anual_rows.append({"ano": int(y), **unif_y["resumo_anual"]})

    resumo_anual_controle = pd.DataFrame(resumo_anual_rows) if resumo_anual_rows else pd.DataFrame()

    metas = metas_all[metas_all["ano"] == ano_sel].copy() if not metas_all.empty else pd.DataFrame()
    gastos = gastos_all[gastos_all["ano"] == ano_sel].copy() if not gastos_all.empty else pd.DataFrame()
    res_ano = resumo_all[resumo_all["ano"] == ano_sel].copy() if not resumo_all.empty else pd.DataFrame()

    unif_sel = consolidados_por_ano[int(ano_sel)]
    base_sel = unif_sel["base"]
    meses_base = base_sel[
        ["mes", "mes_nome", "renda_planejada", "renda_real", "total_gastos", "total_investido_mes", "saldo_mensal"]
    ].copy()

    # 2. Comparação Planejado vs. Realizado por categoria no ano selecionado
    renda_base_planejado = float(meses_base["renda_real"].sum())
    if renda_base_planejado <= 0:
        renda_base_planejado = float(meses_base["renda_planejada"].sum())

    meta_map = dict(zip(metas["categoria"], metas["percentual"])) if not metas.empty else {}
    real_por_meta: dict[str, float] = {}
    if not gastos.empty:
        for r in gastos.itertuples(index=False):
            cat_meta = MAPA_GASTO_PARA_META.get(r.categoria, r.categoria)
            real_por_meta[cat_meta] = real_por_meta.get(cat_meta, 0.0) + float(r.valor)

    todas_cats = list(dict.fromkeys(list(meta_map.keys()) + list(real_por_meta.keys())))
    comp_rows = []
    for cat in todas_cats:
        pct_meta = float(meta_map.get(cat, 0.0))
        planejado_val = renda_base_planejado * pct_meta
        real_val = float(real_por_meta.get(cat, 0.0))
        dif = real_val - planejado_val
        pct_real = (real_val / renda_base_planejado) if renda_base_planejado > 0 else 0.0
        comp_rows.append(
            {
                "categoria": cat,
                "meta_pct": pct_meta,
                "real_pct": pct_real,
                "planejado": planejado_val,
                "realizado": real_val,
                "diferenca": dif,
                "desvio_pct": pct_real - pct_meta,
            }
        )
    comparacao_df = pd.DataFrame(comp_rows)

    # 2b. Matriz mensal de Orçamento Planejado (Mês x Categorias nominais a partir da renda planejada/real e metas)
    metas_ord = (
        metas.sort_values("percentual", ascending=False)
        if not metas.empty
        else pd.DataFrame(columns=["categoria", "percentual"])
    )
    renda_base_serie = meses_base["renda_planejada"].where(
        meses_base["renda_planejada"] > 0,
        meses_base["renda_real"],
    )
    matriz_planejado = pd.DataFrame(
        {
            "mes": meses_base["mes"],
            "mes_nome": meses_base["mes_nome"],
            "renda_base": renda_base_serie.astype(float),
        }
    )
    cats_plan: list[str] = []
    for r_m in metas_ord.itertuples(index=False):
        cat_name = str(r_m.categoria)
        matriz_planejado[cat_name] = matriz_planejado["renda_base"] * float(r_m.percentual)
        cats_plan.append(cat_name)
    matriz_planejado["Total Planejado"] = (
        matriz_planejado[cats_plan].sum(axis=1) if cats_plan else 0.0
    )

    # 3. Matriz mensal de Gastos Reais (compatibilidade) e Matriz Unificada (fonte única sem colunas duplicadas)
    gastos_pos = unif_sel["gastos_pos"]
    if not gastos_pos.empty:
        piv = gastos_pos.pivot_table(index="mes", columns="categoria", values="valor", aggfunc="sum", fill_value=0.0)
        matriz_gastos = meses_base[["mes", "mes_nome", "renda_real"]].merge(piv, on="mes", how="left").fillna(0.0)
        cats_gastos = list(piv.columns)
        matriz_gastos["Total de Gastos"] = matriz_gastos[cats_gastos].sum(axis=1)
        matriz_gastos["Saldo"] = matriz_gastos["renda_real"] - matriz_gastos["Total de Gastos"]
    else:
        matriz_gastos = meses_base[["mes", "mes_nome", "renda_real"]].copy()
        cats_gastos = []
        matriz_gastos["Total de Gastos"] = 0.0
        matriz_gastos["Saldo"] = matriz_gastos["renda_real"]

    matriz_unificada = base_sel[["mes", "mes_nome", "renda_real"]].copy()
    if cats_gastos:
        matriz_unificada = matriz_unificada.merge(matriz_gastos[["mes", *cats_gastos]], on="mes", how="left").fillna(0.0)
    elif not res_ano.empty and float(res_ano["total_gasto"].sum()) > 0.0:
        matriz_unificada["Gastos Registrados"] = base_sel["_res_gasto"].astype(float)

    matriz_unificada["Total Gastos"] = base_sel["total_gastos"].astype(float)
    matriz_unificada["Notas / Compras"] = base_sel["Notas / Compras"].astype(str)
    matriz_unificada["Saldo"] = (matriz_unificada["renda_real"] - matriz_unificada["Total Gastos"]).astype(float)

    # 4. Auditoria de Fluxo Acumulado (Recebido vs. Patrimônio + Consumo Documentado vs. Desconhecidas)
    anos_sel_aud = anos_auditoria if anos_auditoria else sorted(anos_disponiveis)
    res_aud = (
        resumo_anual_controle[resumo_anual_controle["ano"].isin(anos_sel_aud)].copy()
        if not resumo_anual_controle.empty
        else pd.DataFrame()
    )
    total_recebido_aud = float(res_aud["total_recebido"].sum()) if not res_aud.empty else 0.0
    total_gasto_aud = float(res_aud["total_consumo"].sum()) if not res_aud.empty else 0.0
    total_investido_aud = float(res_aud["total_investido"].sum()) if not res_aud.empty else 0.0
    saidas_conhecidas = patrimonio_liquido_total + total_gasto_aud
    saidas_desconhecidas = total_recebido_aud - saidas_conhecidas

    return {
        "ano_selecionado": ano_sel,
        "anos_orcamento": anos_orcamento,
        "anos_controle": anos_controle,
        "anos_disponiveis": anos_disponiveis,
        "patrimonio": {
            "acoes_br": val_b3,
            "renda_fixa": val_rf,
            "cripto": val_cripto,
            "acoes_eua": val_eua,
            "total_investido": total_investido,
            "valor_em_conta_corrente": valor_em_conta,
            "saldo_conta_corretora": float(cons["totais"].get("saldo_conta_b3", 0.0)),
            "patrimonio_liquido_total": patrimonio_liquido_total,
        },
        "metas": metas,
        "mensal": meses_base,
        "gastos": gastos,
        "comparacao": comparacao_df,
        "matriz_planejado": matriz_planejado,
        "matriz_gastos": matriz_gastos,
        "matriz_unificada": matriz_unificada,
        "resumo_controle": resumo_all,
        "resumo_anual_controle": resumo_anual_controle,
        "auditoria": {
            "anos": anos_sel_aud,
            "total_recebido": total_recebido_aud,
            "total_gasto_registrado": total_gasto_aud,
            "total_investido_registrado": total_investido_aud,
            "patrimonio_mais_conta": patrimonio_liquido_total,
            "saidas_conhecidas": saidas_conhecidas,
            "saidas_desconhecidas": saidas_desconhecidas,
        },
    }
