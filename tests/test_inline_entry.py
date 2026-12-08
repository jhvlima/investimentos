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
    evaluate_math_expr,
    extract_candidate_rows,
    format_editable_amount,
    inspect_cell_formula,
    is_math_formula,
    load_cell_formulas,
    save_gasto_cell,
    save_inline_aportes,
    save_inline_controle_resumo,
    save_inline_gastos_mensais,
    save_inline_operacoes,
    save_inline_proventos,
    save_inline_renda_fixa,
    save_inline_renda_planejada,
    save_inline_renda_real,
    save_nota_mensal,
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

    # Rendas diferentes em meses diferentes (Planejada e Real independentes)
    saved_var_p, errs_vp = save_inline_renda_planejada(
        repo,
        [
            {"Mês": "Janeiro", "Renda Planejada (R$)": 200.0},
            {"Mês": "Julho", "Renda Planejada (R$)": 1300.0},
        ],
        ano=2026,
    )
    assert errs_vp == []
    assert saved_var_p == 2

    saved_var_r, errs_vr = save_inline_renda_real(
        repo,
        [
            {"Mês": "Janeiro", "Renda Real (R$)": 200.0},
            {"Mês": "Julho", "Renda Real (R$)": 1500.0},
        ],
        ano=2026,
    )
    assert errs_vr == []
    assert saved_var_r == 2

    om2 = repo.get_orcamento_mensal(2026).set_index("mes")
    assert om2.loc[1, "renda_planejada"] == pytest.approx(200.0)
    assert om2.loc[1, "renda_real"] == pytest.approx(200.0)
    assert om2.loc[7, "renda_planejada"] == pytest.approx(1300.0)
    assert om2.loc[7, "renda_real"] == pytest.approx(1500.0)


def test_evaluate_math_expr_supports_arithmetic_and_rejects_unsafe_code() -> None:
    assert evaluate_math_expr("200 + 1100") == pytest.approx(1300.0)
    assert evaluate_math_expr("=200 + 1100") == pytest.approx(1300.0)
    assert evaluate_math_expr("R$ 1.100,25 + 200,50") == pytest.approx(1300.75)
    assert evaluate_math_expr("(500 + 200) * 2 - 100 / 2") == pytest.approx(1350.0)
    assert evaluate_math_expr("1.05") == pytest.approx(1.05)
    assert evaluate_math_expr("0.00125 + 0.00025") == pytest.approx(0.0015)

    assert is_math_formula("200 + 1100") is True
    assert is_math_formula("=1300") is True
    assert is_math_formula("1300.00") is False
    assert is_math_formula("-50") is False

    for bad in ["__import__('os').system('ls')", "2 ** 10", "10 / 0", "abc + 1", "abs(-5)"]:
        with pytest.raises(ValueError):
            evaluate_math_expr(bad)


def test_math_formulas_persist_and_apply_across_inline_tables(tmp_path: Path) -> None:
    repo = PortfolioRepository(tmp_path / "formulas.db")

    # 1. Renda planejada salva 1300 no banco E lembra a fórmula "200 + 1100" em metadados
    saved_p, errs_p = save_inline_renda_planejada(
        repo,
        [{"Mês": "Agosto", "Renda Planejada (R$)": "200 + 1100"}],
        ano=2026,
    )
    assert errs_p == []
    assert saved_p == 1
    om = repo.get_orcamento_mensal(2026).set_index("mes")
    assert om.loc[8, "renda_planejada"] == pytest.approx(1300.0)

    formulas = load_cell_formulas(repo)
    assert formulas["renda_plan:2026:8"] == "200 + 1100"
    # Na célula da tabela, a conta é abstraída (mostra sempre o resultado final limpo)
    assert format_editable_amount(1300.0, "renda_plan:2026:8", formulas) == "1300.00"
    # Ao inspecionar (clique/barra fx), revela a fórmula original
    info = inspect_cell_formula(1300.0, "renda_plan:2026:8", formulas)
    assert info == {"is_formula": True, "expression": "200 + 1100", "evaluated": pytest.approx(1300.0)}
    # Proteção contra fórmula desatualizada caso valor mude por fora (ex.: importação Excel)
    assert inspect_cell_formula(1500.0, "renda_plan:2026:8", formulas)["is_formula"] is False

    # Substituir por número simples remove a fórmula armazenada
    save_inline_renda_planejada(repo, [{"Mês": "Agosto", "Renda Planejada (R$)": "1400"}], ano=2026)
    assert "renda_plan:2026:8" not in load_cell_formulas(repo)

    # 2. Fórmula inválida reporta erro amigável sem salvar
    saved_bad, errs_bad = save_inline_renda_real(
        repo,
        [{"Mês": "Setembro", "Renda Real (R$)": "200 / 0"}],
        ano=2026,
    )
    assert saved_bad == 0
    assert len(errs_bad) == 1

    # 3. Expressões funcionam também em Operações, Aportes, Gastos e Controle
    s_op, e_op = save_inline_operacoes(
        repo,
        [{"Data": date(2026, 4, 1), "Ticker": "ITUB4", "Tipo": "COMPRA", "Qtd": "5 + 5", "Preço Unit.": "30 + 2,50", "Taxa": "1 + 0,5", "Corretora": "Rico", "Obs.": ""}],
        classe="ACAO_BR",
        moeda="BRL",
        default_corretora="Rico",
    )
    assert e_op == [] and s_op == 1
    op_row = repo.get_operacoes("ACAO_BR").iloc[0]
    assert op_row["quantidade"] == pytest.approx(10.0)
    assert op_row["preco_unitario"] == pytest.approx(32.5)
    assert op_row["taxa"] == pytest.approx(1.5)

    s_ap, e_ap = save_inline_aportes(
        repo,
        [{"Data": date(2026, 4, 2), "Corretora": "Rico", "Classe": "ACAO_BR", "Valor (R$)": "200 + 300", "Valor (US$)": "0"}],
    )
    assert e_ap == [] and s_ap == 1
    assert repo.get_aportes_caixa().iloc[0]["valor_brl"] == pytest.approx(500.0)

    s_ct, e_ct = save_inline_controle_resumo(
        repo,
        [{"Mês": "Maio", "Total Recebido": "200 + 1100", "Compras / Eventos": "Setup", "Total Gasto": "150 + 250"}],
        ano=2026,
    )
    assert e_ct == [] and s_ct == 1
    ct_row = repo.get_controle_resumo_mensal(2026).iloc[0]
    assert ct_row["total_recebido"] == pytest.approx(1300.0)
    assert ct_row["total_gasto"] == pytest.approx(400.0)
    assert load_cell_formulas(repo)["ctrl_rec:2026:5"] == "200 + 1100"
    assert load_cell_formulas(repo)["ctrl_gasto:2026:5"] == "150 + 250"

    # 4. Operações e Aportes guardam anotação da soma em observacao quando em branco, e Gastos guardam fórmula em celulas_formulas
    assert "Qtd: 5 + 5" in op_row["observacao"]
    assert "Valor (R$): 200 + 300" in repo.get_aportes_caixa().iloc[0]["observacao"]

    s_gm, e_gm = save_inline_gastos_mensais(
        repo,
        [{"Mês": "Junho", "Categoria": "Uso Livre", "Valor (R$)": "80 + 120", "Renda Real (opc.)": "0", "Observação": ""}],
        ano=2026,
    )
    assert e_gm == [] and s_gm == 1
    assert load_cell_formulas(repo)["gasto:2026:6:Uso Livre"] == "80 + 120"

    # 5. Zeros ficam vazios na tabela editável e viram traço (—) nas tabelas de exibição
    assert format_editable_amount(0.0) == ""
    assert format_editable_amount(1300.0) == "1300.00"

    from app.components.theme import fmt_brl, style_financial_table

    sparse_df = pd.DataFrame(
        {
            "Mês": ["Janeiro", "Fevereiro"],
            "Ações": [0.0, 250.0],
            "Qtd": [0, 3],
        }
    )
    styled = style_financial_table(sparse_df, formatters={"Ações": fmt_brl})
    rendered = styled.to_html()
    assert "R$ 0,00" not in rendered
    assert "R$ 250,00" in rendered
    assert "—" in rendered

    # 6. Edição direta por célula (save_gasto_cell e save_nota_mensal)
    s_gc, e_gc = save_gasto_cell(repo, ano=2026, mes=7, categoria="Grandes Objetivos", expr="400 + 6012")
    assert e_gc == [] and s_gc == 1
    g_jul = repo.get_gastos_mensais(2026)
    val_jul = float(g_jul[(g_jul["mes"] == 7) & (g_jul["categoria"] == "Grandes Objetivos")].iloc[0]["valor"])
    assert val_jul == pytest.approx(6412.0)
    assert load_cell_formulas(repo)["gasto:2026:7:Grandes Objetivos"] == "400 + 6012"

    # Expressão inválida não altera o valor
    s_err, e_err = save_gasto_cell(repo, ano=2026, mes=7, categoria="Grandes Objetivos", expr="10 / 0")
    assert s_err == 0 and len(e_err) == 1

    # Zerar com "0" remove fórmula salva
    s_z, e_z = save_gasto_cell(repo, ano=2026, mes=7, categoria="Grandes Objetivos", expr="0")
    assert e_z == [] and s_z == 1
    g_jul2 = repo.get_gastos_mensais(2026)
    assert float(g_jul2[(g_jul2["mes"] == 7) & (g_jul2["categoria"] == "Grandes Objetivos")].iloc[0]["valor"]) == pytest.approx(0.0)
    assert "gasto:2026:7:Grandes Objetivos" not in load_cell_formulas(repo)

    # Salvar nota mensal e depois limpar apaga também observações do mês em gastos_mensais
    repo.upsert_gasto_mensal(2026, 8, "Viagem", 1000.0, observacao="Viagem BH")
    s_n1, e_n1 = save_nota_mensal(repo, ano=2026, mes=8, texto="Viagem Belo Horizonte")
    assert e_n1 == [] and s_n1 == 1
    assert repo.get_controle_resumo_mensal(2026).set_index("mes").loc[8, "compras"] == "Viagem Belo Horizonte"

    s_n0, e_n0 = save_nota_mensal(repo, ano=2026, mes=8, texto="")
    assert e_n0 == [] and s_n0 == 1
    assert repo.get_controle_resumo_mensal(2026).set_index("mes").loc[8, "compras"] == ""
    g_ago = repo.get_gastos_mensais(2026)
    assert str(g_ago[(g_ago["mes"] == 8) & (g_ago["categoria"] == "Viagem")].iloc[0]["observacao"]) == ""

    # 7. Formatador compacto fmt_num_br sem R$ e sem centavos + fallback para "Uso Livre"
    from app.components.theme import fmt_num_br

    assert fmt_num_br(1300.0) == "1.300"
    assert fmt_num_br(-1020.4) == "-1.020"
    assert fmt_num_br(None) == "—"

    compact_df = pd.DataFrame({"Mês": ["Janeiro", "Fevereiro"], "Uso Livre": [0.0, 200.0]})
    rendered_compact = style_financial_table(compact_df, formatters={"Uso Livre": fmt_num_br}).to_html()
    assert "R$" not in rendered_compact
    assert ",00" not in rendered_compact
    assert "200" in rendered_compact
    assert "—" in rendered_compact

    s_def1, e_def1 = save_inline_gastos_mensais(
        repo,
        [{"Mês": "Dezembro", "Categoria": "", "Valor (R$)": "200", "Renda Real (opc.)": "0", "Observação": "roupas"}],
        ano=2026,
    )
    assert e_def1 == [] and s_def1 == 1
    s_def2, e_def2 = save_gasto_cell(repo, ano=2026, mes=11, categoria="", expr="150")
    assert e_def2 == [] and s_def2 == 1
    g_26 = repo.get_gastos_mensais(2026)
    assert float(g_26[(g_26["mes"] == 12) & (g_26["categoria"] == "Uso Livre")].iloc[0]["valor"]) == pytest.approx(200.0)
    assert float(g_26[(g_26["mes"] == 11) & (g_26["categoria"] == "Uso Livre")].iloc[0]["valor"]) == pytest.approx(150.0)
