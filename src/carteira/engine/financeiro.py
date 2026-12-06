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
    ano_sel = ano if ano is not None else (anos_orcamento[0] if anos_orcamento else 2026)

    metas = metas_all[metas_all["ano"] == ano_sel].copy() if not metas_all.empty else pd.DataFrame()
    mensal = mensal_all[mensal_all["ano"] == ano_sel].copy() if not mensal_all.empty else pd.DataFrame()
    gastos = gastos_all[gastos_all["ano"] == ano_sel].copy() if not gastos_all.empty else pd.DataFrame()

    # 1. Série mensal (1..12) com renda planejada, renda real, total gasto e saldo
    meses_base = pd.DataFrame({"mes": list(range(1, 13))})
    meses_base["mes_nome"] = meses_base["mes"].map(MESES_NOMES)
    if not mensal.empty:
        meses_base = meses_base.merge(mensal[["mes", "renda_planejada", "renda_real"]], on="mes", how="left")
    else:
        meses_base["renda_planejada"] = 0.0
        meses_base["renda_real"] = 0.0
    meses_base[["renda_planejada", "renda_real"]] = meses_base[["renda_planejada", "renda_real"]].fillna(0.0)

    if not gastos.empty:
        gastos_mes = gastos.groupby("mes")["valor"].sum().rename("total_gastos")
        invest_mes = (
            gastos[gastos["categoria"].isin(["Ações", "Bitcoin", "Investimentos", "Reserva de Emergência"])]
            .groupby("mes")["valor"]
            .sum()
            .rename("total_investido_mes")
        )
        meses_base = meses_base.merge(gastos_mes, on="mes", how="left").merge(invest_mes, on="mes", how="left")
    else:
        meses_base["total_gastos"] = 0.0
        meses_base["total_investido_mes"] = 0.0
    meses_base[["total_gastos", "total_investido_mes"]] = meses_base[["total_gastos", "total_investido_mes"]].fillna(0.0)
    meses_base["saldo_mensal"] = meses_base["renda_real"] - meses_base["total_gastos"]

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

    # 3. Matriz mensal de Gastos Reais (Mês x Categorias)
    if not gastos.empty:
        piv = gastos.pivot_table(index="mes", columns="categoria", values="valor", aggfunc="sum", fill_value=0.0)
        matriz_gastos = meses_base[["mes", "mes_nome", "renda_real"]].merge(piv, on="mes", how="left").fillna(0.0)
        cats_gastos = list(piv.columns)
        matriz_gastos["Total de Gastos"] = matriz_gastos[cats_gastos].sum(axis=1)
        matriz_gastos["Saldo"] = matriz_gastos["renda_real"] - matriz_gastos["Total de Gastos"]
    else:
        matriz_gastos = meses_base[["mes", "mes_nome", "renda_real"]].copy()
        matriz_gastos["Total de Gastos"] = 0.0
        matriz_gastos["Saldo"] = matriz_gastos["renda_real"]

    # 4. Auditoria de Fluxo da aba Controle (Recebido vs. Saídas Conhecidas vs. Desconhecidas)
    anos_sel_aud = anos_auditoria if anos_auditoria else anos_controle
    res_aud = resumo_all[resumo_all["ano"].isin(anos_sel_aud)].copy() if not resumo_all.empty else pd.DataFrame()
    total_recebido_aud = float(res_aud["total_recebido"].sum()) if not res_aud.empty else 0.0
    total_gasto_aud = float(res_aud["total_gasto"].sum()) if not res_aud.empty else 0.0
    saidas_conhecidas = patrimonio_liquido_total + total_gasto_aud
    saidas_desconhecidas = total_recebido_aud - saidas_conhecidas

    resumo_anual_controle = (
        resumo_all.groupby("ano", as_index=False)
        .agg(
            total_recebido=("total_recebido", "sum"),
            total_gasto=("total_gasto", "sum"),
            qtd_compras=("compras", lambda s: int(s.astype(str).str.strip().ne("").sum())),
        )
        if not resumo_all.empty
        else pd.DataFrame()
    )
    if not resumo_anual_controle.empty:
        resumo_anual_controle["saldo_anual"] = (
            resumo_anual_controle["total_recebido"] - resumo_anual_controle["total_gasto"]
        )

    return {
        "ano_selecionado": ano_sel,
        "anos_orcamento": anos_orcamento,
        "anos_controle": anos_controle,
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
        "resumo_controle": resumo_all,
        "resumo_anual_controle": resumo_anual_controle,
        "auditoria": {
            "anos": anos_sel_aud,
            "total_recebido": total_recebido_aud,
            "total_gasto_registrado": total_gasto_aud,
            "patrimonio_mais_conta": patrimonio_liquido_total,
            "saidas_conhecidas": saidas_conhecidas,
            "saidas_desconhecidas": saidas_desconhecidas,
        },
    }
