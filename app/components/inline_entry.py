"""Componentes reutilizáveis de lançamento direto em tabela (st.data_editor + SQLite/Turso)."""

from __future__ import annotations

import ast
from datetime import date, datetime
import html
import json
import math
import operator
import re
from typing import Any, Callable

import pandas as pd
import streamlit as st

from app.components.auth import is_demo_mode
from app.components.theme import (
    fmt_brl,
    fmt_num_br,
    fmt_pct,
    push_cloud_if_configured,
    render_section_header,
    style_financial_table,
)
from carteira.db import PortfolioRepository
from carteira.ingest import MESES_NOMES

MES_NOME_TO_NUM: dict[str, int] = {nome.lower(): num for num, nome in MESES_NOMES.items()}
MES_NUM_TO_NOME: dict[int, str] = {num: nome for num, nome in MESES_NOMES.items()}


def _parse_iso_date(val: Any) -> str | None:
    """Normaliza date, datetime, Timestamp ou texto ISO/BR para YYYY-MM-DD."""
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    if isinstance(val, pd.Timestamp):
        if pd.isna(val):
            return None
        return val.date().isoformat()
    if isinstance(val, datetime):
        return val.date().isoformat()
    if isinstance(val, date):
        return val.isoformat()
    txt = str(val).strip()
    if not txt or txt.lower() in {"nat", "none", "nan"}:
        return None
    if "/" in txt and len(txt) == 10:
        try:
            return datetime.strptime(txt, "%d/%m/%Y").date().isoformat()
        except ValueError:
            pass
    try:
        return date.fromisoformat(txt[:10]).isoformat()
    except ValueError:
        return None


_NUMBER_TOKEN_RE = re.compile(r"\d+(?:[.,]\d+)*")
_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}
FORMULAS_METADATA_KEY = "celulas_formulas"


def _normalize_number_token(token: str) -> str:
    has_comma = "," in token
    has_dot = "." in token
    if has_comma and has_dot:
        if token.rfind(",") > token.rfind("."):
            return token.replace(".", "").replace(",", ".")
        return token.replace(",", "")
    if has_comma:
        if token.count(",") == 1:
            return token.replace(",", ".")
        return token.replace(",", "")
    if token.count(".") > 1:
        return token.replace(".", "")
    return token


def _eval_math_ast(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_math_ast(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ValueError("Constante inválida na expressão.")
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval_math_ast(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        left = _eval_math_ast(node.left)
        right = _eval_math_ast(node.right)
        if isinstance(node.op, ast.Div) and right == 0.0:
            raise ValueError("Divisão por zero.")
        return _BIN_OPS[type(node.op)](left, right)
    raise ValueError("Operação não permitida na expressão matemática.")


def evaluate_math_expr(val: Any) -> float:
    """Avalia número ou expressão aritmética segura (+, -, *, /, parênteses) via AST."""
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return 0.0
    if isinstance(val, bool):
        raise ValueError("Valor booleano inválido.")
    if isinstance(val, (int, float)):
        num = float(val)
        if not math.isfinite(num):
            raise ValueError("Número não finito.")
        return num

    txt = str(val).strip()
    if not txt or txt.lower() in {"none", "nan", "+ novo", "—"}:
        return 0.0
    if txt.startswith("="):
        txt = txt[1:].strip()
    txt = (
        txt.replace("R$", "")
        .replace("US$", "")
        .replace("×", "*")
        .replace("÷", "/")
        .replace("−", "-")
        .strip()
    )
    if not txt:
        return 0.0
    normalized = _NUMBER_TOKEN_RE.sub(lambda m: _normalize_number_token(m.group(0)), txt)
    try:
        tree = ast.parse(normalized, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"Expressão inválida: {val}") from exc
    result = _eval_math_ast(tree)
    if not math.isfinite(result):
        raise ValueError(f"Resultado inválido: {val}")
    return result


def is_math_formula(val: Any) -> bool:
    """Indica se o valor digitado é uma conta/fórmula e não um número simples."""
    if not isinstance(val, str):
        return False
    txt = val.strip()
    if not txt:
        return False
    if txt.startswith("="):
        return True
    body = txt.lstrip("+- ")
    return any(op in body for op in ("+", "-", "*", "/", "×", "÷", "−", "(", ")"))


def _try_parse_number(val: Any) -> tuple[float, str | None]:
    try:
        return evaluate_math_expr(val), None
    except ValueError as exc:
        return 0.0, str(exc)


def _to_float(val: Any, default: float = 0.0) -> float:
    try:
        return evaluate_math_expr(val)
    except ValueError:
        return default


def load_cell_formulas(repo: PortfolioRepository) -> dict[str, str]:
    """Lê fórmulas salvas por célula em metadados."""
    raw = repo.get_metadados().get(FORMULAS_METADATA_KEY, "")
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return {str(k): str(v) for k, v in parsed.items() if v}
    except json.JSONDecodeError:
        pass
    return {}


def _update_cell_formulas(repo: PortfolioRepository, updates: dict[str, str | None]) -> None:
    if not updates:
        return
    formulas = load_cell_formulas(repo)
    changed = False
    for key, expr in updates.items():
        if expr is not None:
            if formulas.get(key) != expr:
                formulas[key] = expr
                changed = True
        elif key in formulas:
            formulas.pop(key, None)
            changed = True
    if changed:
        repo.set_metadado(FORMULAS_METADATA_KEY, json.dumps(formulas, ensure_ascii=False, sort_keys=True))


def save_cell_formula(repo: PortfolioRepository, cell_key: str, raw_value: Any) -> None:
    """Salva a expressão original se for fórmula ou remove se passou a ser número simples."""
    expr = str(raw_value).strip() if is_math_formula(raw_value) else None
    _update_cell_formulas(repo, {cell_key: expr})


def inspect_cell_formula(
    value: float,
    cell_key: str | None = None,
    formulas: dict[str, str] | None = None,
    decimals: int = 2,
) -> dict[str, Any]:
    """Retorna metadados da célula (se é fórmula salva consistente ou valor direto)."""
    num = float(value)
    if cell_key and formulas and cell_key in formulas:
        expr = formulas[cell_key]
        try:
            if abs(evaluate_math_expr(expr) - num) <= 0.01:
                return {"is_formula": True, "expression": expr, "evaluated": num}
        except ValueError:
            pass
    return {"is_formula": False, "expression": f"{num:.{decimals}f}", "evaluated": num}


def format_editable_amount(
    value: float,
    cell_key: str | None = None,
    formulas: dict[str, str] | None = None,
    decimals: int = 2,
) -> str:
    """Abstrai fórmulas e oculta zeros na grade editável, exibindo valor limpo ou célula vazia."""
    _ = (cell_key, formulas)
    num = float(value)
    if abs(num) < 1e-9:
        return ""
    return f"{num:.{decimals}f}"


def _is_filled_text(val: Any) -> bool:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return False
    txt = str(val).strip()
    return bool(txt) and txt.lower() not in {"none", "nan", "+ novo"}


def _parse_mes(val: Any) -> int | None:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    if isinstance(val, (int, float)):
        m = int(val)
        return m if 1 <= m <= 12 else None
    txt = str(val).strip()
    if not txt or txt == "+ Novo":
        return None
    if txt.isdigit():
        m = int(txt)
        return m if 1 <= m <= 12 else None
    return MES_NOME_TO_NUM.get(txt.lower())


def resolve_or_create_ativo_id(
    repo: PortfolioRepository,
    ticker: str,
    classe: str,
    moeda: str,
) -> int:
    """Retorna o ID do ativo existente (preservando metadados) ou cria um novo com ticker Yahoo padrão."""
    tk = str(ticker).strip().upper()
    ativos = repo.get_ativos()
    if not ativos.empty:
        match = ativos[ativos["ticker"].str.upper() == tk]
        if not match.empty:
            return int(match.iloc[0]["id"])

    if classe == "ACAO_BR" and not tk.endswith(".SA"):
        yahoo_ticker = f"{tk}.SA"
    elif classe == "CRIPTO" and not tk.endswith("-BRL"):
        yahoo_ticker = f"{tk}-BRL"
    else:
        yahoo_ticker = tk

    return repo.upsert_ativo(
        ticker=tk,
        yahoo_ticker=yahoo_ticker,
        nome=tk,
        classe=classe,
        setor="Outros",
        moeda=moeda,
    )


def extract_candidate_rows(
    edited_df: pd.DataFrame,
    editor_state: dict[str, Any] | None,
    original_row_count: int,
) -> list[dict[str, Any]]:
    """Extrai linhas candidatas a inserção: Row 0 se editada, mais linhas adicionadas ao final (num_rows='dynamic')."""
    if edited_df is None or edited_df.empty:
        return []

    state = editor_state or {}
    edited_rows = state.get("edited_rows", {}) or {}
    candidates: list[dict[str, Any]] = []

    if 0 in edited_rows or "0" in edited_rows:
        candidates.append(edited_df.iloc[0].to_dict())

    if len(edited_df) > original_row_count:
        for idx in range(original_row_count, len(edited_df)):
            candidates.append(edited_df.iloc[idx].to_dict())

    return candidates


_FORMULA_HELP = "Aceita contas, ex.: 200 + 1100"


def _parse_number_fields(row: dict[str, Any], fields: list[str], context: str) -> tuple[dict[str, float], str | None]:
    parsed: dict[str, float] = {}
    for field in fields:
        val, err = _try_parse_number(row.get(field))
        if err:
            return {}, f"{context} ({field}): {err}"
        parsed[field] = val
    return parsed, None


def save_inline_operacoes(
    repo: PortfolioRepository,
    rows: list[dict[str, Any]],
    *,
    classe: str,
    moeda: str,
    default_corretora: str,
    taxa_moeda: str | None = None,
) -> tuple[int, list[str]]:
    """Persiste operações inseridas diretamente na tabela de histórico."""
    saved = 0
    errors: list[str] = []
    for row in rows:
        if not _is_filled_text(row.get("Ticker")):
            continue
        dt_iso = _parse_iso_date(row.get("Data")) or date.today().isoformat()
        tk = str(row["Ticker"]).strip().upper()
        tipo = str(row.get("Tipo") or "COMPRA").strip().upper()
        nums, num_err = _parse_number_fields(row, ["Qtd", "Preço Unit.", "Taxa"], tk)
        if num_err:
            errors.append(num_err)
            continue
        qtd, preco, taxa = nums["Qtd"], nums["Preço Unit."], nums["Taxa"]
        corretora = str(row.get("Corretora") or "").strip() or default_corretora
        obs = str(row.get("Obs.") or "").strip()
        if not obs:
            formula_parts = [
                f"{fld}: {str(row.get(fld)).strip()}"
                for fld in ("Qtd", "Preço Unit.", "Taxa")
                if is_math_formula(row.get(fld))
            ]
            if formula_parts:
                obs = " | ".join(formula_parts)

        if qtd <= 0 or preco <= 0:
            errors.append(f"{tk}: informe Quantidade e Preço Unitário maiores que zero.")
            continue

        aid = resolve_or_create_ativo_id(repo, tk, classe, moeda)
        ok = repo.insert_operacao(
            data=dt_iso,
            ativo_id=aid,
            tipo=tipo,
            quantidade=qtd,
            preco_unitario=preco,
            taxa=taxa,
            taxa_moeda=taxa_moeda or moeda,
            moeda=moeda,
            corretora=corretora,
            observacao=obs,
            fonte="tabela_direta",
        )
        if ok:
            saved += 1
        else:
            errors.append(f"{tk} em {dt_iso}: operação idêntica já existe no banco.")
    return saved, errors


def save_inline_renda_fixa(
    repo: PortfolioRepository,
    rows: list[dict[str, Any]],
) -> tuple[int, list[str]]:
    """Persiste novos títulos de Renda Fixa inseridos diretamente na tabela."""
    saved = 0
    errors: list[str] = []
    for row in rows:
        emissor = str(row.get("Emissor") or "").strip()
        produto = str(row.get("Produto") or "").strip()
        if not _is_filled_text(emissor) and not _is_filled_text(produto):
            continue
        if not _is_filled_text(emissor) or not _is_filled_text(produto):
            errors.append("Renda Fixa: preencha Emissor e Produto.")
            continue

        dt_comp = _parse_iso_date(row.get("Compra")) or date.today().isoformat()
        dt_venc = _parse_iso_date(row.get("Vencimento"))
        indexador = str(row.get("Indexador") or "CDI").strip().upper()
        nums, num_err = _parse_number_fields(row, ["Taxa", "Aplicado"], f"{emissor} — {produto}")
        if num_err:
            errors.append(num_err)
            continue
        taxa, valor = nums["Taxa"], nums["Aplicado"]
        isento = bool(row.get("Isento IR", False))

        if valor <= 0 or taxa <= 0:
            errors.append(f"{emissor} — {produto}: informe Taxa e Aplicado maiores que zero.")
            continue

        repo.insert_renda_fixa_titulo(
            data_compra=dt_comp,
            emissor=emissor,
            produto=produto,
            tipo_indexador=indexador,
            taxa_contratada=taxa,
            quantidade=1.0,
            preco_unitario=valor,
            valor_aplicado=valor,
            data_vencimento=dt_venc,
            isento_ir=isento,
            observacao="Lançamento direto na tabela",
        )
        saved += 1
    return saved, errors


def save_inline_proventos(
    repo: PortfolioRepository,
    rows: list[dict[str, Any]],
) -> tuple[int, list[str]]:
    """Persiste novos proventos inseridos diretamente na tabela."""
    saved = 0
    errors: list[str] = []
    for row in rows:
        if not _is_filled_text(row.get("Ticker")):
            continue
        dt_iso = _parse_iso_date(row.get("Data")) or date.today().isoformat()
        tk = str(row["Ticker"]).strip().upper()
        tipo = str(row.get("Tipo") or "DIVIDENDO").strip().upper()
        nums, num_err = _parse_number_fields(row, ["Qtd Base", "Preço Unit.", "Valor Total"], tk)
        if num_err:
            errors.append(num_err)
            continue
        qtd, pu, total = nums["Qtd Base"], nums["Preço Unit."], nums["Valor Total"]
        moeda = str(row.get("Moeda") or "BRL").strip().upper() or "BRL"

        if total <= 0 and qtd > 0 and pu > 0:
            total = qtd * pu
        if pu <= 0 and total > 0 and qtd > 0:
            pu = total / qtd
        if qtd <= 0:
            qtd = 1.0
        if pu <= 0 and total > 0:
            pu = total

        if total <= 0:
            errors.append(f"{tk}: informe Valor Total maior que zero.")
            continue

        classe = "ACAO_EUA" if moeda == "USD" else "ACAO_BR"
        aid = resolve_or_create_ativo_id(repo, tk, classe, moeda)
        ok = repo.insert_provento(
            data=dt_iso,
            ativo_id=aid,
            tipo=tipo,
            quantidade=qtd,
            preco_unitario=pu,
            valor_total=total,
            moeda=moeda,
            fonte="tabela_direta",
        )
        if ok:
            saved += 1
        else:
            errors.append(f"{tk} ({dt_iso}): provento idêntico já existe no banco.")
    return saved, errors


def save_inline_aportes(
    repo: PortfolioRepository,
    rows: list[dict[str, Any]],
) -> tuple[int, list[str]]:
    """Persiste novos aportes/remessas inseridos diretamente na tabela de aportes."""
    saved = 0
    errors: list[str] = []
    for row in rows:
        corretora = str(row.get("Corretora") or "").strip()
        nums, num_err = _parse_number_fields(row, ["Valor (R$)", "Valor (US$)"], corretora or "Aporte")
        if num_err:
            errors.append(num_err)
            continue
        val_brl, val_usd = nums["Valor (R$)"], nums["Valor (US$)"]
        if val_brl <= 0 and not _is_filled_text(corretora):
            continue
        if val_brl <= 0:
            errors.append("Aporte: informe Valor (R$) maior que zero.")
            continue

        dt_iso = _parse_iso_date(row.get("Data")) or date.today().isoformat()
        classe = str(row.get("Classe") or "ACAO_BR").strip().upper() or "ACAO_BR"
        corr_final = corretora if _is_filled_text(corretora) else "Rico"
        usd_opt = val_usd if val_usd > 0 else None
        vet_opt = (val_brl / usd_opt) if usd_opt else None
        obs_ap = "Lançamento direto na tabela"
        formula_parts = [
            f"{fld}: {str(row.get(fld)).strip()}"
            for fld in ("Valor (R$)", "Valor (US$)")
            if is_math_formula(row.get(fld))
        ]
        if formula_parts:
            obs_ap = " | ".join(formula_parts)

        ok = repo.insert_aporte_caixa(
            data=dt_iso,
            classe=classe,
            valor_brl=val_brl,
            corretora=corr_final,
            valor_usd=usd_opt,
            cambio_vet=vet_opt,
            observacao=obs_ap,
        )
        if ok:
            saved += 1
        else:
            errors.append(f"{corr_final} em {dt_iso}: aporte idêntico já existe.")
    return saved, errors


def save_inline_gastos_mensais(
    repo: PortfolioRepository,
    rows: list[dict[str, Any]],
    *,
    ano: int,
) -> tuple[int, list[str]]:
    """Persiste gastos mensais (e renda real opcional) lançados diretamente na tabela."""
    saved = 0
    errors: list[str] = []
    formula_updates: dict[str, str | None] = {}
    for row in rows:
        mes_num = _parse_mes(row.get("Mês"))
        cat = str(row.get("Categoria") or "").strip()
        obs = str(row.get("Observação") or "").strip()
        raw_val = row.get("Valor (R$)")
        raw_rr = row.get("Renda Real (opc.)")
        nums, num_err = _parse_number_fields(row, ["Valor (R$)", "Renda Real (opc.)"], cat or "Gasto")
        if num_err:
            errors.append(num_err)
            continue
        valor, renda_real = nums["Valor (R$)"], nums["Renda Real (opc.)"]

        if mes_num is None and valor <= 0 and renda_real <= 0:
            continue
        if mes_num is None:
            errors.append("Gasto mensal: selecione um Mês válido.")
            continue
        if valor <= 0 and renda_real <= 0:
            continue

        if renda_real > 0:
            repo.upsert_orcamento_mensal(ano=int(ano), mes=mes_num, renda_real=renda_real)
            formula_updates[f"renda_real:{int(ano)}:{mes_num}"] = (
                str(raw_rr).strip() if is_math_formula(raw_rr) else None
            )
            saved += 1
        if valor > 0:
            if not _is_filled_text(cat):
                cat = "Uso Livre"
            repo.upsert_gasto_mensal(
                ano=int(ano),
                mes=mes_num,
                categoria=cat,
                valor=valor,
                observacao=obs,
                fonte="tabela_direta",
            )
            formula_updates[f"gasto:{int(ano)}:{mes_num}:{cat}"] = (
                str(raw_val).strip() if is_math_formula(raw_val) else None
            )
            saved += 1
    _update_cell_formulas(repo, formula_updates)
    return saved, errors


def save_gasto_cell(
    repo: PortfolioRepository,
    *,
    ano: int,
    mes: int,
    categoria: str,
    expr: Any,
) -> tuple[int, list[str]]:
    """Persiste uma única célula da planilha de gastos (aceita fórmula ou 0/vazio para zerar)."""
    val, err = _try_parse_number(expr)
    if err:
        return 0, [f"{categoria} ({MES_NUM_TO_NOME.get(int(mes), mes)}): {err}"]
    val = max(0.0, val)
    cat = str(categoria or "").strip() or "Uso Livre"
    repo.upsert_gasto_mensal(
        ano=int(ano),
        mes=int(mes),
        categoria=cat,
        valor=val,
        observacao="",
        fonte="barra_fx",
    )
    formula_expr = str(expr).strip() if (val > 0 and is_math_formula(expr)) else None
    _update_cell_formulas(repo, {f"gasto:{int(ano)}:{int(mes)}:{cat}": formula_expr})
    return 1, []


def save_nota_mensal(
    repo: PortfolioRepository,
    *,
    ano: int,
    mes: int,
    texto: str,
) -> tuple[int, list[str]]:
    """Persiste ou limpa a nota mensal (Compras / Eventos) da linha."""
    clean = str(texto or "").strip()
    repo.upsert_nota_mensal(int(ano), int(mes), clean)
    if clean == "":
        repo.clear_gastos_observacao_mes(int(ano), int(mes))
    return 1, []


def save_inline_controle_resumo(
    repo: PortfolioRepository,
    rows: list[dict[str, Any]],
    *,
    ano: int,
) -> tuple[int, list[str]]:
    """Persiste ou atualiza linhas de Controle & Compras diretamente pela tabela."""
    saved = 0
    errors: list[str] = []
    formula_updates: dict[str, str | None] = {}
    for row in rows:
        mes_num = _parse_mes(row.get("Mês"))
        raw_rec = row.get("Total Recebido")
        raw_gasto = row.get("Total Gasto")
        nums, num_err = _parse_number_fields(row, ["Total Recebido", "Total Gasto"], "Controle Anual")
        if num_err:
            errors.append(num_err)
            continue
        rec, gasto = nums["Total Recebido"], nums["Total Gasto"]
        compras = str(row.get("Compras / Eventos") or "").strip()
        if compras == "+ Novo":
            compras = ""

        if mes_num is None and rec <= 0 and gasto <= 0 and not compras:
            continue
        if mes_num is None:
            errors.append("Controle Anual: selecione um Mês válido.")
            continue

        repo.upsert_controle_resumo_mensal(
            ano=int(ano),
            mes=mes_num,
            total_recebido=rec,
            compras=compras,
            total_gasto=gasto,
        )
        formula_updates[f"ctrl_rec:{int(ano)}:{mes_num}"] = str(raw_rec).strip() if is_math_formula(raw_rec) else None
        formula_updates[f"ctrl_gasto:{int(ano)}:{mes_num}"] = str(raw_gasto).strip() if is_math_formula(raw_gasto) else None
        saved += 1
    _update_cell_formulas(repo, formula_updates)
    return saved, errors


def _save_inline_renda_col(
    repo: PortfolioRepository,
    rows: list[dict[str, Any]],
    *,
    ano: int,
    col_name: str,
    label: str,
    target_field: str,
    formula_prefix: str,
) -> tuple[int, list[str]]:
    saved = 0
    errors: list[str] = []
    formula_updates: dict[str, str | None] = {}
    for row in rows:
        mes_num = _parse_mes(row.get("Mês"))
        if mes_num is None:
            errors.append(f"{label}: mês inválido na linha editada.")
            continue
        raw_val = row.get(col_name)
        val, err = _try_parse_number(raw_val)
        if err:
            errors.append(f"{label} ({MES_NUM_TO_NOME[mes_num]}): {err}")
            continue
        val = max(0.0, val)
        repo.upsert_orcamento_mensal(ano=int(ano), mes=mes_num, **{target_field: val})
        formula_updates[f"{formula_prefix}:{int(ano)}:{mes_num}"] = (
            str(raw_val).strip() if is_math_formula(raw_val) else None
        )
        saved += 1
    _update_cell_formulas(repo, formula_updates)
    return saved, errors


def save_inline_renda_planejada(
    repo: PortfolioRepository,
    rows: list[dict[str, Any]],
    *,
    ano: int,
) -> tuple[int, list[str]]:
    """Persiste renda planejada mensal editada diretamente na tabela."""
    return _save_inline_renda_col(
        repo,
        rows,
        ano=ano,
        col_name="Renda Planejada (R$)",
        label="Renda Planejada",
        target_field="renda_planejada",
        formula_prefix="renda_plan",
    )


def save_inline_renda_real(
    repo: PortfolioRepository,
    rows: list[dict[str, Any]],
    *,
    ano: int,
) -> tuple[int, list[str]]:
    """Persiste renda real mensal editada diretamente na tabela."""
    return _save_inline_renda_col(
        repo,
        rows,
        ano=ano,
        col_name="Renda Real (R$)",
        label="Renda Real",
        target_field="renda_real",
        formula_prefix="renda_real",
    )


def _editor_nonce(key: str) -> int:
    return int(st.session_state.get(f"_nonce_{key}", 0))


def _bump_nonce(key: str) -> None:
    st.session_state[f"_nonce_{key}"] = _editor_nonce(key) + 1


def _finalize_save(repo: PortfolioRepository, key: str, saved: int, errors: list[str]) -> None:
    if errors:
        for err in errors:
            st.warning(err)
    if saved > 0:
        st.cache_data.clear()
        push_cloud_if_configured(repo)
        _bump_nonce(key)
        st.session_state[f"_flash_{key}"] = (
            f"{saved} lançamento(s) salvo(s) no banco de dados e posicionado(s) pela data real."
        )
        st.rerun()
    elif not errors:
        st.info("Preencha a primeira linha (+ Novo) ou a última linha (+) antes de salvar.")


def _show_flash(key: str) -> None:
    msg = st.session_state.pop(f"_flash_{key}", None)
    if msg:
        st.success(msg)


# ---- RENDERIZADORES POR TABELA ----


def render_inline_operacoes_table(
    repo: PortfolioRepository,
    *,
    classe: str,
    moeda: str,
    default_corretora: str,
    key: str,
    title: str,
    taxa_moeda: str | None = None,
) -> None:
    """Renderiza histórico de operações com linha de entrada direta no topo e no rodapé."""
    render_section_header(title, icon="bars")
    ops = repo.get_operacoes(classe)
    _show_flash(key)

    hist_rows = pd.DataFrame(
        {
            "Data": ops["data"].dt.date if not ops.empty else pd.Series([], dtype="object"),
            "Ticker": ops["ticker"] if not ops.empty else pd.Series([], dtype="object"),
            "Tipo": ops["tipo"] if not ops.empty else pd.Series([], dtype="object"),
            "Qtd": (
                ops["quantidade"].map(lambda v: format_editable_amount(float(v), decimals=6 if classe != "ACAO_BR" else 2))
                if not ops.empty
                else pd.Series([], dtype="object")
            ),
            "Preço Unit.": ops["preco_unitario"].map(lambda v: format_editable_amount(float(v), decimals=2)) if not ops.empty else pd.Series([], dtype="object"),
            "Taxa": (
                ops["taxa"].map(lambda v: format_editable_amount(float(v), decimals=4 if taxa_moeda else 2))
                if not ops.empty
                else pd.Series([], dtype="object")
            ),
            "Corretora": ops["corretora"] if not ops.empty else pd.Series([], dtype="object"),
            "Obs.": ops["observacao"] if not ops.empty else pd.Series([], dtype="object"),
        }
    )
    if not hist_rows.empty:
        hist_rows = hist_rows.sort_values("Data", ascending=False).reset_index(drop=True)

    if is_demo_mode():
        if hist_rows.empty:
            st.info("Nenhuma operação registrada nesta classe.")
        else:
            st.dataframe(hist_rows, width="stretch", hide_index=True)
        return

    new_row = pd.DataFrame(
        [
            {
                "Data": date.today(),
                "Ticker": "",
                "Tipo": "COMPRA",
                "Qtd": "",
                "Preço Unit.": "",
                "Taxa": "",
                "Corretora": default_corretora,
                "Obs.": "",
            }
        ]
    )
    editor_df = pd.concat([new_row, hist_rows], ignore_index=True)
    orig_len = len(editor_df)
    widget_key = f"{key}_{_editor_nonce(key)}"

    edited = st.data_editor(
        editor_df,
        key=widget_key,
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        column_config={
            "Data": st.column_config.DateColumn("Data", format="DD/MM/YYYY", default=date.today()),
            "Ticker": st.column_config.TextColumn("Ticker", help="Ex.: PETR4, NVDA, BTC"),
            "Tipo": st.column_config.SelectboxColumn("Tipo", options=["COMPRA", "VENDA"], default="COMPRA"),
            "Qtd": st.column_config.TextColumn("Qtd", default="", help=_FORMULA_HELP),
            "Preço Unit.": st.column_config.TextColumn(f"Preço ({moeda})", default="", help=_FORMULA_HELP),
            "Taxa": st.column_config.TextColumn(f"Taxa ({taxa_moeda or moeda})", default="", help=_FORMULA_HELP),
            "Corretora": st.column_config.TextColumn("Corretora", default=default_corretora),
            "Obs.": st.column_config.TextColumn("Observação", default=""),
        },
    )

    c_btn, _ = st.columns([1.1, 2.9])
    if c_btn.button("Salvar lançamento(s)", key=f"btn_{key}", icon=":material/save:", type="primary", width="stretch"):
        cands = extract_candidate_rows(edited, st.session_state.get(widget_key), orig_len)
        saved, errs = save_inline_operacoes(
            repo,
            cands,
            classe=classe,
            moeda=moeda,
            default_corretora=default_corretora,
            taxa_moeda=taxa_moeda,
        )
        _finalize_save(repo, key, saved, errs)


def render_inline_renda_fixa_table(
    repo: PortfolioRepository,
    ativos_rf: pd.DataFrame,
    *,
    key: str,
) -> None:
    """Renderiza Títulos Ativos de Renda Fixa com entrada direta na tabela no Modo Privado."""
    render_section_header("Títulos Ativos (com Lançamento Direto)", icon="shield")
    _show_flash(key)

    if not ativos_rf.empty:
        s_comp = pd.to_datetime(ativos_rf["data_compra"], errors="coerce")
        s_venc = pd.to_datetime(ativos_rf["data_vencimento"], errors="coerce")
        isento_ser = (
            ativos_rf["isento_ir"].astype("bool")
            if "isento_ir" in ativos_rf.columns
            else (ativos_rf["aliquota_ir"] == 0.0)
        )
        hist_rows = pd.DataFrame(
            {
                "Compra": s_comp.dt.date.where(s_comp.notna(), None),
                "Emissor": ativos_rf["emissor"].astype(str),
                "Produto": ativos_rf["produto"].astype(str),
                "Indexador": ativos_rf["tipo_indexador"].astype(str),
                "Taxa": ativos_rf["taxa_contratada"].map(lambda v: format_editable_amount(float(v), decimals=4)),
                "Vencimento": s_venc.dt.date.where(s_venc.notna(), None),
                "Isento IR": isento_ser.astype("bool"),
                "Aplicado": ativos_rf["valor_aplicado"].map(lambda v: format_editable_amount(float(v), decimals=2)),
                "Líquido Atual": ativos_rf["valor_liquido_atual"].map(fmt_brl),
                "Lucro Líq.": ativos_rf["lucro_liquido_aberto"].map(fmt_brl),
            }
        )
    else:
        hist_rows = pd.DataFrame(
            {
                "Compra": pd.Series([], dtype="object"),
                "Emissor": pd.Series([], dtype="object"),
                "Produto": pd.Series([], dtype="object"),
                "Indexador": pd.Series([], dtype="object"),
                "Taxa": pd.Series([], dtype="object"),
                "Vencimento": pd.Series([], dtype="object"),
                "Isento IR": pd.Series([], dtype="bool"),
                "Aplicado": pd.Series([], dtype="object"),
                "Líquido Atual": pd.Series([], dtype="object"),
                "Lucro Líq.": pd.Series([], dtype="object"),
            }
        )

    new_row = pd.DataFrame(
        [
            {
                "Compra": date.today(),
                "Emissor": "",
                "Produto": "",
                "Indexador": "CDI",
                "Taxa": "",
                "Vencimento": date(date.today().year + 2, 1, 1),
                "Isento IR": False,
                "Aplicado": "",
                "Líquido Atual": "+ Novo",
                "Lucro Líq.": "—",
            }
        ]
    )
    editor_df = pd.concat([new_row, hist_rows], ignore_index=True)
    orig_len = len(editor_df)
    widget_key = f"{key}_{_editor_nonce(key)}"

    edited = st.data_editor(
        editor_df,
        key=widget_key,
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        disabled=["Líquido Atual", "Lucro Líq."],
        column_config={
            "Compra": st.column_config.DateColumn("Compra", format="DD/MM/YYYY", default=date.today()),
            "Emissor": st.column_config.TextColumn("Emissor"),
            "Produto": st.column_config.TextColumn("Produto"),
            "Indexador": st.column_config.SelectboxColumn("Indexador", options=["CDI", "PREFIXADO", "IPCA"], default="CDI"),
            "Taxa": st.column_config.TextColumn("Taxa (1.05 = 105% CDI)", default="", help=_FORMULA_HELP),
            "Vencimento": st.column_config.DateColumn("Vencimento", format="DD/MM/YYYY"),
            "Isento IR": st.column_config.CheckboxColumn("Isento IR", default=False),
            "Aplicado": st.column_config.TextColumn("Aplicado (R$)", default="", help=_FORMULA_HELP),
            "Líquido Atual": st.column_config.TextColumn("Líquido Atual"),
            "Lucro Líq.": st.column_config.TextColumn("Lucro Líq."),
        },
    )

    c_btn, _ = st.columns([1.1, 2.9])
    if c_btn.button("Salvar título(s)", key=f"btn_{key}", icon=":material/save:", type="primary", width="stretch"):
        cands = extract_candidate_rows(edited, st.session_state.get(widget_key), orig_len)
        saved, errs = save_inline_renda_fixa(repo, cands)
        _finalize_save(repo, key, saved, errs)


def render_inline_proventos_table(
    repo: PortfolioRepository,
    *,
    key: str,
) -> None:
    """Renderiza histórico de proventos recebidos com lançamento direto na 1ª/última linha."""
    render_section_header("Lançamentos de Proventos (Direto na Tabela)", icon="dividends")
    prov_df = repo.get_proventos()
    _show_flash(key)

    if not prov_df.empty:
        prov_sorted = prov_df.sort_values("data", ascending=False).reset_index(drop=True)
        hist_rows = pd.DataFrame(
            {
                "Data": prov_sorted["data"].dt.date,
                "Ticker": prov_sorted["ticker"].astype(str),
                "Tipo": prov_sorted["tipo"].astype(str),
                "Qtd Base": prov_sorted["quantidade"].map(lambda v: format_editable_amount(float(v), decimals=2)),
                "Preço Unit.": prov_sorted["preco_unitario"].map(lambda v: format_editable_amount(float(v), decimals=4)),
                "Valor Total": prov_sorted["valor_total"].map(lambda v: format_editable_amount(float(v), decimals=2)),
                "Moeda": prov_sorted["moeda"].astype(str),
            }
        )
    else:
        hist_rows = pd.DataFrame(
            {
                "Data": pd.Series([], dtype="object"),
                "Ticker": pd.Series([], dtype="object"),
                "Tipo": pd.Series([], dtype="object"),
                "Qtd Base": pd.Series([], dtype="object"),
                "Preço Unit.": pd.Series([], dtype="object"),
                "Valor Total": pd.Series([], dtype="object"),
                "Moeda": pd.Series([], dtype="object"),
            }
        )

    if is_demo_mode():
        if not hist_rows.empty:
            st.dataframe(hist_rows.head(20), width="stretch", hide_index=True)
        return

    new_row = pd.DataFrame(
        [
            {
                "Data": date.today(),
                "Ticker": "",
                "Tipo": "DIVIDENDO",
                "Qtd Base": "",
                "Preço Unit.": "",
                "Valor Total": "",
                "Moeda": "BRL",
            }
        ]
    )
    editor_df = pd.concat([new_row, hist_rows], ignore_index=True)
    orig_len = len(editor_df)
    widget_key = f"{key}_{_editor_nonce(key)}"

    edited = st.data_editor(
        editor_df,
        key=widget_key,
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        column_config={
            "Data": st.column_config.DateColumn("Data", format="DD/MM/YYYY", default=date.today()),
            "Ticker": st.column_config.TextColumn("Ticker"),
            "Tipo": st.column_config.SelectboxColumn(
                "Tipo",
                options=["DIVIDENDO", "JCP", "RENDIMENTO", "LEILAO_FRACAO"],
                default="DIVIDENDO",
            ),
            "Qtd Base": st.column_config.TextColumn("Qtd Base", default="", help=_FORMULA_HELP),
            "Preço Unit.": st.column_config.TextColumn("Preço Unit.", default="", help=_FORMULA_HELP),
            "Valor Total": st.column_config.TextColumn("Valor Total", default="", help=_FORMULA_HELP),
            "Moeda": st.column_config.SelectboxColumn("Moeda", options=["BRL", "USD"], default="BRL"),
        },
    )

    c_btn, _ = st.columns([1.1, 2.9])
    if c_btn.button("Salvar provento(s)", key=f"btn_{key}", icon=":material/save:", type="primary", width="stretch"):
        cands = extract_candidate_rows(edited, st.session_state.get(widget_key), orig_len)
        saved, errs = save_inline_proventos(repo, cands)
        _finalize_save(repo, key, saved, errs)


def render_inline_aportes_table(
    repo: PortfolioRepository,
    aportes_vis: pd.DataFrame,
    *,
    filtro_corr: str,
    key: str,
) -> None:
    """Renderiza histórico de aportes editável/inserível na 1ª ou última linha (Modo Privado)."""
    _show_flash(key)
    default_corr = "Rico" if filtro_corr == "Todas" else filtro_corr
    default_classe = {
        "Rico": "ACAO_BR",
        "Inter / Avenue": "ACAO_EUA",
        "BitBank": "CRIPTO",
    }.get(default_corr, "ACAO_BR")

    if not aportes_vis.empty:
        ap_sorted = aportes_vis.sort_values("data", ascending=False).reset_index(drop=True)
        hist_rows = pd.DataFrame(
            {
                "ID": ap_sorted["id"].astype(str),
                "Data": ap_sorted["data"].dt.date,
                "Corretora": ap_sorted["corretora"].astype(str),
                "Classe": ap_sorted["classe"].astype(str),
                "Valor (R$)": ap_sorted["valor_brl"].map(lambda v: format_editable_amount(float(v), decimals=2)),
                "Valor (US$)": ap_sorted["valor_usd"].fillna(0.0).map(lambda v: format_editable_amount(float(v), decimals=2)),
            }
        )
    else:
        hist_rows = pd.DataFrame(
            {
                "ID": pd.Series([], dtype="object"),
                "Data": pd.Series([], dtype="object"),
                "Corretora": pd.Series([], dtype="object"),
                "Classe": pd.Series([], dtype="object"),
                "Valor (R$)": pd.Series([], dtype="object"),
                "Valor (US$)": pd.Series([], dtype="object"),
            }
        )

    new_row = pd.DataFrame(
        [
            {
                "ID": "+ Novo",
                "Data": date.today(),
                "Corretora": default_corr,
                "Classe": default_classe,
                "Valor (R$)": "",
                "Valor (US$)": "",
            }
        ]
    )
    editor_df = pd.concat([new_row, hist_rows], ignore_index=True)
    orig_len = len(editor_df)
    widget_key = f"{key}_{_editor_nonce(key)}"

    edited = st.data_editor(
        editor_df,
        key=widget_key,
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        disabled=["ID"],
        column_config={
            "ID": st.column_config.TextColumn("ID"),
            "Data": st.column_config.DateColumn("Data", format="DD/MM/YYYY", default=date.today()),
            "Corretora": st.column_config.SelectboxColumn(
                "Corretora",
                options=["Rico", "Inter / Avenue", "BitBank", "PicPay", "Outra"],
                default=default_corr,
            ),
            "Classe": st.column_config.SelectboxColumn(
                "Classe",
                options=["ACAO_BR", "ACAO_EUA", "CRIPTO", "RENDA_FIXA"],
                default=default_classe,
            ),
            "Valor (R$)": st.column_config.TextColumn("Valor (R$)", default="", help=_FORMULA_HELP),
            "Valor (US$)": st.column_config.TextColumn("Valor (US$)", default="", help=_FORMULA_HELP),
        },
    )

    soma_vis = float(aportes_vis["valor_brl"].sum()) if not aportes_vis.empty else 0.0
    st.caption(f"Total filtrado: **{fmt_brl(soma_vis)}** ({len(aportes_vis)} aportes).")
    if st.button("Salvar aporte(s)", key=f"btn_{key}", icon=":material/save:", type="primary", width="stretch"):
        cands = extract_candidate_rows(edited, st.session_state.get(widget_key), orig_len)
        saved, errs = save_inline_aportes(repo, cands)
        _finalize_save(repo, key, saved, errs)


def render_inline_gastos_table(
    repo: PortfolioRepository,
    gastos_df: pd.DataFrame,
    *,
    ano: int,
    key: str,
) -> None:
    """Renderiza histórico de lançamentos de gastos mensais com inserção direta na tabela."""
    render_section_header(f"Lançamento Direto na Tabela — Gastos de {ano}", icon="settings")
    _show_flash(key)

    cats = [
        "Uso Livre",
        "Ações",
        "Bitcoin",
        "Reserva de Emergência",
        "Doações",
        "Educação / Cursos",
        "Grandes Objetivos",
        "Transporte",
        "Viagem",
    ]

    if not gastos_df.empty:
        g_sorted = gastos_df.sort_values(["mes", "categoria"], ascending=[False, True]).reset_index(drop=True)
        hist_rows = pd.DataFrame(
            {
                "Mês": g_sorted["mes"].map(lambda m: MES_NUM_TO_NOME.get(int(m), str(m))),
                "Categoria": g_sorted["categoria"].astype(str),
                "Valor (R$)": g_sorted["valor"].map(lambda v: format_editable_amount(float(v), decimals=2)),
                "Renda Real (opc.)": pd.Series([""] * len(g_sorted), dtype="object"),
                "Observação": g_sorted["observacao"].fillna("").astype(str),
            }
        )
    else:
        hist_rows = pd.DataFrame(
            {
                "Mês": pd.Series([], dtype="object"),
                "Categoria": pd.Series([], dtype="object"),
                "Valor (R$)": pd.Series([], dtype="object"),
                "Renda Real (opc.)": pd.Series([], dtype="object"),
                "Observação": pd.Series([], dtype="object"),
            }
        )

    if is_demo_mode():
        return

    mes_default = MES_NUM_TO_NOME[date.today().month]
    new_row = pd.DataFrame(
        [
            {
                "Mês": mes_default,
                "Categoria": cats[0],
                "Valor (R$)": "",
                "Renda Real (opc.)": "",
                "Observação": "+ Novo",
            }
        ]
    )
    editor_df = pd.concat([new_row, hist_rows], ignore_index=True)
    orig_len = len(editor_df)
    widget_key = f"{key}_{_editor_nonce(key)}"

    edited = st.data_editor(
        editor_df,
        key=widget_key,
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        column_config={
            "Mês": st.column_config.SelectboxColumn("Mês", options=list(MES_NUM_TO_NOME.values()), default=mes_default),
            "Categoria": st.column_config.SelectboxColumn(
                "Categoria",
                options=cats,
                default="Uso Livre",
                help="Padrão: Uso Livre (caso o gasto não se encaixe em outra categoria)",
            ),
            "Valor (R$)": st.column_config.TextColumn("Valor (R$)", default="", help=_FORMULA_HELP),
            "Renda Real (opc.)": st.column_config.TextColumn("Renda Real (opc.)", default="", help=_FORMULA_HELP),
            "Observação": st.column_config.TextColumn("Observação", default=""),
        },
    )

    c_btn, _ = st.columns([1.1, 2.9])
    if c_btn.button("Salvar gasto(s)", key=f"btn_{key}", icon=":material/save:", type="primary", width="stretch"):
        cands = extract_candidate_rows(edited, st.session_state.get(widget_key), orig_len)
        for c in cands:
            if str(c.get("Observação", "")).strip() == "+ Novo":
                c["Observação"] = ""
        saved, errs = save_inline_gastos_mensais(repo, cands, ano=ano)
        _finalize_save(repo, key, saved, errs)


def render_inline_controle_resumo_table(
    repo: PortfolioRepository,
    sub_ctrl: pd.DataFrame,
    *,
    ano: int,
    key: str,
) -> None:
    """Renderiza Detalhe Mensal de Compras por Ano editável e com linha de entrada direta."""
    _show_flash(key)
    if not sub_ctrl.empty:
        sub_sorted = sub_ctrl.sort_values("mes", ascending=True).reset_index(drop=True)
        hist_rows = pd.DataFrame(
            {
                "Mês": sub_sorted["mes"].map(lambda m: MES_NUM_TO_NOME.get(int(m), str(m))),
                "Total Recebido": [format_editable_amount(float(r.total_recebido)) for r in sub_sorted.itertuples(index=False)],
                "Compras / Eventos": sub_sorted["compras"].fillna("").astype(str),
                "Total Gasto": [format_editable_amount(float(r.total_gasto)) for r in sub_sorted.itertuples(index=False)],
                "Saldo": (sub_sorted["total_recebido"] - sub_sorted["total_gasto"]).astype("float64"),
            }
        )
    else:
        hist_rows = pd.DataFrame(
            {
                "Mês": pd.Series([], dtype="object"),
                "Total Recebido": pd.Series([], dtype="object"),
                "Compras / Eventos": pd.Series([], dtype="object"),
                "Total Gasto": pd.Series([], dtype="object"),
                "Saldo": pd.Series([], dtype="float64"),
            }
        )

    mes_default = MES_NUM_TO_NOME[date.today().month]
    new_row = pd.DataFrame(
        [
            {
                "Mês": mes_default,
                "Total Recebido": "",
                "Compras / Eventos": "+ Novo",
                "Total Gasto": "",
                "Saldo": 0.0,
            }
        ]
    )
    editor_df = pd.concat([new_row, hist_rows], ignore_index=True)
    orig_len = len(editor_df)
    widget_key = f"{key}_{_editor_nonce(key)}"

    edited = st.data_editor(
        editor_df,
        key=widget_key,
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        disabled=["Saldo"],
        column_config={
            "Mês": st.column_config.SelectboxColumn("Mês", options=list(MES_NUM_TO_NOME.values()), default=mes_default),
            "Total Recebido": st.column_config.TextColumn("Total Recebido (R$)", default="", help=_FORMULA_HELP),
            "Compras / Eventos": st.column_config.TextColumn("Compras / Eventos", default=""),
            "Total Gasto": st.column_config.TextColumn("Total Gasto (R$)", default="", help=_FORMULA_HELP),
            "Saldo": st.column_config.NumberColumn("Saldo (R$)", format="%.2f"),
        },
    )

    tot_rec = float(sub_ctrl["total_recebido"].sum()) if not sub_ctrl.empty else 0.0
    tot_gasto = float(sub_ctrl["total_gasto"].sum()) if not sub_ctrl.empty else 0.0
    st.caption(
        f"Total {ano}: Recebido **{fmt_brl(tot_rec)}** · Gasto **{fmt_brl(tot_gasto)}** · "
        f"Saldo **{fmt_brl(tot_rec - tot_gasto)}**."
    )
    if st.button("Salvar controle mensal", key=f"btn_{key}", icon=":material/save:", type="primary", width="stretch"):
        state = st.session_state.get(widget_key) or {}
        edited_rows = state.get("edited_rows", {}) or {}
        cands: list[dict[str, Any]] = []
        # Permite tanto inserir via Row 0 / (+) quanto editar meses existentes na tabela
        seen_idx: set[int] = set()
        for raw_idx in edited_rows:
            idx = int(raw_idx)
            if 0 <= idx < len(edited):
                cands.append(edited.iloc[idx].to_dict())
                seen_idx.add(idx)
        for idx in range(orig_len, len(edited)):
            if idx not in seen_idx:
                cands.append(edited.iloc[idx].to_dict())
        saved, errs = save_inline_controle_resumo(repo, cands, ano=ano)
        _finalize_save(repo, key, saved, errs)


def render_inline_planejamento_mensal_table(
    repo: PortfolioRepository,
    mensal_df: pd.DataFrame,
    metas_df: pd.DataFrame,
    *,
    ano: int,
    key: str,
) -> None:
    """Renderiza matriz mensal planejada onde cada mês aceita sua própria renda e recalcula as categorias."""
    _show_flash(key)
    renda_serie = (
        mensal_df["renda_planejada"]
        .where(mensal_df["renda_planejada"] > 0, mensal_df["renda_real"])
        .astype("float64")
    )
    base_df = pd.DataFrame(
        {
            "Mês": mensal_df["mes_nome"].astype(str),
            "Renda Planejada (R$)": renda_serie,
        }
    )

    metas_ativas = (
        metas_df[metas_df["percentual"] > 0].sort_values("percentual", ascending=False)
        if not metas_df.empty
        else pd.DataFrame(columns=["categoria", "percentual"])
    )
    cat_cols: list[str] = []
    for rm in metas_ativas.itertuples(index=False):
        pct = float(rm.percentual)
        lbl = f"{rm.categoria} ({pct * 100:.0f}%)"
        base_df[lbl] = (renda_serie * pct).astype("float64")
        cat_cols.append(lbl)
    base_df["Total Planejado"] = (
        base_df[cat_cols].sum(axis=1).astype("float64")
        if cat_cols
        else pd.Series([0.0] * len(base_df), dtype="float64")
    )

    if is_demo_mode():
        tot_row: dict[str, Any] = {"Mês": "TOTAL ANUAL"}
        for col in base_df.columns:
            if col != "Mês":
                tot_row[col] = float(base_df[col].sum())
        df_show = pd.concat([base_df, pd.DataFrame([tot_row])], ignore_index=True)
        styled = style_financial_table(
            df_show,
            tint_cols={"Total Planejado": (13, 148, 136)},
            formatters={col: fmt_num_br for col in df_show.columns if col != "Mês"},
        )
        st.dataframe(styled, width="stretch", hide_index=True)
        return

    formulas = load_cell_formulas(repo)
    _ = formulas  # mantido para consistência; célula da grade exibe apenas resultado limpo
    editor_df = base_df.copy()
    editor_df["Renda Planejada (R$)"] = [format_editable_amount(float(r_val)) for r_val in renda_serie]

    widget_key = f"{key}_{_editor_nonce(key)}"
    col_cfg: dict[str, Any] = {
        "Mês": st.column_config.TextColumn("Mês"),
        "Renda Planejada (R$)": st.column_config.TextColumn(
            "Renda Planejada (R$)",
            help="Edite o valor ou conta do mês (ex.: 200 + 1100).",
        ),
        "Total Planejado": st.column_config.NumberColumn("Total Planejado", format="%.0f"),
    }
    for c_lbl in cat_cols:
        col_cfg[c_lbl] = st.column_config.NumberColumn(c_lbl, format="%.0f")

    disabled_cols = ["Mês", *cat_cols, "Total Planejado"]
    edited = st.data_editor(
        editor_df,
        key=widget_key,
        num_rows="fixed",
        hide_index=True,
        width="stretch",
        disabled=disabled_cols,
        column_config=col_cfg,
    )

    total_ano_edit = sum(max(0.0, _to_float(v)) for v in edited["Renda Planejada (R$)"])
    c_btn, c_hint = st.columns([1.2, 2.8])
    c_hint.caption(
        f"Total previsto em {ano}: **{fmt_brl(total_ano_edit)}** "
        f"(média de **{fmt_brl(total_ano_edit / 12.0)}/mês**)."
    )
    if c_btn.button("Salvar rendas planejadas", key=f"btn_{key}", icon=":material/save:", type="primary", width="stretch"):
        state = st.session_state.get(widget_key) or {}
        edited_rows = state.get("edited_rows", {}) or {}
        cands = [edited.iloc[int(idx)].to_dict() for idx in edited_rows if 0 <= int(idx) < len(edited)]
        saved, errs = save_inline_renda_planejada(repo, cands, ano=ano)
        _finalize_save(repo, key, saved, errs)


def render_inline_renda_real_table(
    repo: PortfolioRepository,
    mensal_df: pd.DataFrame,
    *,
    ano: int,
    key: str,
) -> None:
    """Renderiza edição mensal de Renda Real para refletir entradas variáveis mês a mês."""
    _show_flash(key)
    base_df = pd.DataFrame(
        {
            "Mês": mensal_df["mes_nome"].astype(str),
            "Renda Real (R$)": [format_editable_amount(float(r_val)) for r_val in mensal_df["renda_real"]],
            "Renda Planejada (ref.)": mensal_df["renda_planejada"].astype("float64"),
        }
    )
    widget_key = f"{key}_{_editor_nonce(key)}"
    edited = st.data_editor(
        base_df,
        key=widget_key,
        num_rows="fixed",
        hide_index=True,
        width="stretch",
        disabled=["Mês", "Renda Planejada (ref.)"],
        column_config={
            "Mês": st.column_config.TextColumn("Mês"),
            "Renda Real (R$)": st.column_config.TextColumn(
                "Renda Real (R$)",
                help=_FORMULA_HELP,
            ),
            "Renda Planejada (ref.)": st.column_config.NumberColumn("Renda Planejada (ref.)", format="%.2f"),
        },
    )
    total_real_edit = sum(max(0.0, _to_float(v)) for v in edited["Renda Real (R$)"])
    st.caption(f"Renda Real acumulada em {ano}: **{fmt_brl(total_real_edit)}**.")
    if st.button("Salvar rendas reais", key=f"btn_{key}", icon=":material/save:", type="primary", width="stretch"):
        state = st.session_state.get(widget_key) or {}
        edited_rows = state.get("edited_rows", {}) or {}
        cands = [edited.iloc[int(idx)].to_dict() for idx in edited_rows if 0 <= int(idx) < len(edited)]
        saved, errs = save_inline_renda_real(repo, cands, ano=ano)
        _finalize_save(repo, key, saved, errs)


def render_inline_renda_planejada_table(
    repo: PortfolioRepository,
    mensal_df: pd.DataFrame,
    *,
    ano: int,
    key: str,
) -> None:
    """Renderiza edição mensal de Renda Planejada em tabela direta."""
    _show_flash(key)
    base_df = pd.DataFrame(
        {
            "Mês": mensal_df["mes_nome"].astype(str),
            "Renda Planejada (R$)": [format_editable_amount(float(r_val)) for r_val in mensal_df["renda_planejada"]],
            "Renda Real (ref.)": mensal_df["renda_real"].astype("float64"),
        }
    )
    widget_key = f"{key}_{_editor_nonce(key)}"
    edited = st.data_editor(
        base_df,
        key=widget_key,
        num_rows="fixed",
        hide_index=True,
        width="stretch",
        disabled=["Mês", "Renda Real (ref.)"],
        column_config={
            "Mês": st.column_config.TextColumn("Mês"),
            "Renda Planejada (R$)": st.column_config.TextColumn(
                "Renda Planejada (R$)",
                help=_FORMULA_HELP,
            ),
            "Renda Real (ref.)": st.column_config.NumberColumn("Renda Real (ref.)", format="%.2f"),
        },
    )
    if st.button("Salvar renda planejada", key=f"btn_{key}", icon=":material/save:", type="primary", width="stretch"):
        state = st.session_state.get(widget_key) or {}
        edited_rows = state.get("edited_rows", {}) or {}
        cands = [edited.iloc[int(idx)].to_dict() for idx in edited_rows if 0 <= int(idx) < len(edited)]
        saved, errs = save_inline_renda_planejada(repo, cands, ano=ano)
        _finalize_save(repo, key, saved, errs)


# ---- BARRA DE FÓRMULA ESTILO GOOGLE SHEETS (fx) ----


def resolve_clicked_cell(event: Any, df_columns: Any) -> tuple[int, str] | None:
    """Extrai `(row_idx, col_name)` do retorno de `st.dataframe(..., selection_mode='single-cell')`."""
    selection = getattr(event, "selection", None)
    cells = getattr(selection, "cells", None) if selection is not None else None
    if not cells:
        return None
    cell = cells[0]
    if isinstance(cell, dict):
        row_idx = int(cell.get("row", 0))
        col_ref = cell.get("column")
    else:
        row_idx = int(cell[0])
        col_ref = cell[1]
    cols = list(df_columns)
    if isinstance(col_ref, int):
        if 0 <= col_ref < len(cols):
            return row_idx, str(cols[col_ref])
        return None
    return row_idx, str(col_ref)


def render_fx_placeholder() -> None:
    """Mantém espaço vazio discreto quando nenhuma célula foi clicada."""
    return None


def _render_fx_shell(cell_label: str, tag: str, expr_text: str) -> None:
    st.markdown(
        f'<div class="fx-bar">'
        f'<span class="fx-pill">fx</span>'
        f'<span class="fx-cell-ref">{html.escape(cell_label)}</span>'
        f'<span class="fx-tag">{html.escape(tag)}</span>'
        f'<span class="fx-expr">{html.escape(expr_text)}</span>'
        f"</div>",
        unsafe_allow_html=True,
    )


def render_formula_bar(
    repo: PortfolioRepository,
    *,
    cell_label: str,
    value: float,
    cell_key: str | None,
    formulas: dict[str, str],
    derived_formula: str | None = None,
    on_save_expr: Callable[[str], tuple[int, list[str]]] | None = None,
    bar_key: str = "fx",
) -> None:
    """Exibe a barra `fx` para a célula selecionada e permite editar a fórmula no Modo Privado."""
    info = inspect_cell_formula(value, cell_key, formulas)
    if info["is_formula"]:
        tag = "Fórmula"
        expr_text = f"= {info['expression']}  ->  {fmt_brl(value)}"
    elif derived_formula:
        tag = "Calculado"
        expr_text = f"= {derived_formula}  ->  {fmt_brl(value)}"
    else:
        tag = "Valor direto"
        expr_text = fmt_brl(value)

    _render_fx_shell(cell_label, tag, expr_text)

    if on_save_expr is not None and not is_demo_mode():
        with st.form(key=f"fx_form_{bar_key}_{cell_key or cell_label}"):
            c_in, c_ok = st.columns([3.2, 0.9])
            raw_expr = c_in.text_input(
                "Valor ou fórmula",
                value=info["expression"],
                label_visibility="collapsed",
                placeholder="Ex.: 200 + 1100",
            )
            if c_ok.form_submit_button("Aplicar", icon=":material/check:", type="primary", width="stretch"):
                saved, errs = on_save_expr(raw_expr)
                _finalize_save(repo, bar_key, saved, errs)


def render_text_cell_bar(
    repo: PortfolioRepository,
    *,
    cell_label: str,
    current_text: str,
    on_save_text: Callable[[str], tuple[int, list[str]]] | None = None,
    bar_key: str = "fx_txt",
) -> None:
    """Exibe e permite editar uma célula textual (ex.: Compras / Eventos) pela barra `fx`."""
    clean = "" if current_text in ("", "—") else current_text
    _render_fx_shell(cell_label, "Texto", clean or "(sem descrição)")

    if on_save_text is not None and not is_demo_mode():
        with st.form(key=f"fx_txt_form_{bar_key}_{cell_label}"):
            c_in, c_ok = st.columns([3.2, 0.9])
            new_txt = c_in.text_input(
                "Descrição das compras",
                value=clean,
                label_visibility="collapsed",
                placeholder="Ex.: notebook, viagem, livros",
            )
            if c_ok.form_submit_button("Salvar texto", icon=":material/check:", type="primary", width="stretch"):
                saved, errs = on_save_text(new_txt)
                _finalize_save(repo, bar_key, saved, errs)


def render_sheets_planejamento_mensal(
    repo: PortfolioRepository,
    mensal_df: pd.DataFrame,
    metas_df: pd.DataFrame,
    *,
    ano: int,
    key: str,
) -> None:
    """Planilha Planejada com valores finais limpos, inspeção `fx` por clique e opção de edição em lote."""
    _show_flash(key)
    mode = "Planilha (clicar célula · fx)"
    if not is_demo_mode():
        mode = st.radio(
            "Modo da tabela Planejado",
            ["Planilha (clicar célula · fx)", "Edição em lote"],
            horizontal=True,
            label_visibility="collapsed",
            key=f"mode_{key}",
        )

    if mode == "Edição em lote" and not is_demo_mode():
        render_inline_planejamento_mensal_table(repo, mensal_df, metas_df, ano=ano, key=key)
        return

    renda_serie = (
        mensal_df["renda_planejada"]
        .where(mensal_df["renda_planejada"] > 0, mensal_df["renda_real"])
        .astype(float)
    )
    tbl_df = pd.DataFrame(
        {
            "Mês": mensal_df["mes_nome"].astype(str),
            "Renda Planejada": renda_serie,
        }
    )
    metas_ativas = (
        metas_df[metas_df["percentual"] > 0].sort_values("percentual", ascending=False)
        if not metas_df.empty
        else pd.DataFrame(columns=["categoria", "percentual"])
    )
    cat_meta_map: dict[str, tuple[str, float]] = {}
    for rm in metas_ativas.itertuples(index=False):
        pct = float(rm.percentual)
        lbl = f"{rm.categoria} ({pct * 100:.0f}%)"
        tbl_df[lbl] = (renda_serie * pct).astype(float)
        cat_meta_map[lbl] = (str(rm.categoria), pct)
    cat_cols = list(cat_meta_map.keys())
    tbl_df["Total Planejado"] = tbl_df[cat_cols].sum(axis=1).astype(float) if cat_cols else 0.0

    tot_row: dict[str, Any] = {"Mês": "TOTAL ANUAL"}
    for col in tbl_df.columns:
        if col != "Mês":
            tot_row[col] = float(tbl_df[col].sum())
    tbl_show = pd.concat([tbl_df, pd.DataFrame([tot_row])], ignore_index=True)

    styled = style_financial_table(
        tbl_show,
        tint_cols={"Total Planejado": (13, 148, 136)},
        formatters={col: fmt_num_br for col in tbl_show.columns if col != "Mês"},
    )

    fx_slot = st.container()
    ev = st.dataframe(
        styled,
        width="stretch",
        hide_index=True,
        on_select="rerun",
        selection_mode="single-cell",
        key=f"tbl_{key}_{ano}",
    )

    clicked = resolve_clicked_cell(ev, tbl_show.columns)
    formulas = load_cell_formulas(repo)
    with fx_slot:
        if clicked is None:
            render_fx_placeholder()
            return
        row_idx, col_name = clicked
        if row_idx < 0 or row_idx >= len(tbl_show) or col_name == "Mês":
            render_fx_placeholder()
            return

        val = float(tbl_show.iloc[row_idx][col_name])
        row_label = str(tbl_show.iloc[row_idx]["Mês"])
        if row_idx == len(tbl_show) - 1:
            render_formula_bar(
                repo,
                cell_label=f"{row_label}/{ano} · {col_name}",
                value=val,
                cell_key=None,
                formulas=formulas,
                derived_formula="SOMA(Janeiro..Dezembro)",
                on_save_expr=None,
                bar_key=key,
            )
            return

        mes_num = int(mensal_df.iloc[row_idx]["mes"])
        if col_name == "Renda Planejada":
            render_formula_bar(
                repo,
                cell_label=f"{row_label}/{ano} · Renda Planejada",
                value=val,
                cell_key=f"renda_plan:{int(ano)}:{mes_num}",
                formulas=formulas,
                on_save_expr=lambda expr, m=row_label: save_inline_renda_planejada(
                    repo, [{"Mês": m, "Renda Planejada (R$)": expr}], ano=ano
                ),
                bar_key=key,
            )
        elif col_name in cat_meta_map:
            _, pct = cat_meta_map[col_name]
            renda_mes = float(tbl_show.iloc[row_idx]["Renda Planejada"])
            render_formula_bar(
                repo,
                cell_label=f"{row_label}/{ano} · {col_name}",
                value=val,
                cell_key=None,
                formulas=formulas,
                derived_formula=f"{fmt_brl(renda_mes)} x {fmt_pct(pct)}",
                on_save_expr=None,
                bar_key=key,
            )
        else:
            render_formula_bar(
                repo,
                cell_label=f"{row_label}/{ano} · {col_name}",
                value=val,
                cell_key=None,
                formulas=formulas,
                derived_formula="SOMA das categorias do mês",
                on_save_expr=None,
                bar_key=key,
            )


def render_sheets_controle_resumo(
    repo: PortfolioRepository,
    sub_ctrl: pd.DataFrame,
    *,
    ano: int,
    key: str,
) -> None:
    """Controle & Compras com célula abstraída (só resultado final), barra `fx` por clique e edição em lote."""
    _show_flash(key)
    mode = "Planilha (clicar célula · fx)"
    if not is_demo_mode():
        mode = st.radio(
            "Modo da tabela Controle",
            ["Planilha (clicar célula · fx)", "Edição em lote / Novo"],
            horizontal=True,
            label_visibility="collapsed",
            key=f"mode_{key}",
        )

    if mode == "Edição em lote / Novo" and not is_demo_mode():
        render_inline_controle_resumo_table(repo, sub_ctrl, ano=ano, key=key)
        return

    if sub_ctrl.empty:
        st.info(
            "Nenhum lançamento de Controle para este ano. "
            + ("Use 'Edição em lote / Novo' acima para adicionar." if not is_demo_mode() else "")
        )
        return

    sub_sorted = sub_ctrl.sort_values("mes", ascending=True).reset_index(drop=True)
    disp_ctrl = pd.DataFrame(
        {
            "Mês": sub_sorted["mes"].map(lambda m: MES_NUM_TO_NOME.get(int(m), str(m))),
            "Total Recebido": sub_sorted["total_recebido"].astype(float),
            "Compras / Eventos": sub_sorted["compras"].fillna("").astype(str),
            "Total Gasto": sub_sorted["total_gasto"].astype(float),
            "Saldo": (sub_sorted["total_recebido"] - sub_sorted["total_gasto"]).astype(float),
        }
    )
    tot_ctrl = pd.DataFrame(
        [
            {
                "Mês": "TOTAL",
                "Total Recebido": float(sub_sorted["total_recebido"].sum()),
                "Compras / Eventos": "",
                "Total Gasto": float(sub_sorted["total_gasto"].sum()),
                "Saldo": float((sub_sorted["total_recebido"] - sub_sorted["total_gasto"]).sum()),
            }
        ]
    )
    tbl_show = pd.concat([disp_ctrl, tot_ctrl], ignore_index=True)
    styled_ctrl = style_financial_table(
        tbl_show,
        diverging_cols={"Saldo": None},
        tint_cols={"Total Gasto": (217, 119, 6)},
        formatters={"Total Recebido": fmt_brl, "Total Gasto": fmt_brl, "Saldo": fmt_brl},
    )

    fx_slot = st.container()
    ev = st.dataframe(
        styled_ctrl,
        width="stretch",
        hide_index=True,
        on_select="rerun",
        selection_mode="single-cell",
        key=f"tbl_{key}_{ano}",
    )

    clicked = resolve_clicked_cell(ev, tbl_show.columns)
    formulas = load_cell_formulas(repo)
    with fx_slot:
        if clicked is None:
            render_fx_placeholder()
            return
        row_idx, col_name = clicked
        if row_idx < 0 or row_idx >= len(tbl_show) or col_name in ("Mês", "Compras / Eventos"):
            render_fx_placeholder()
            return

        val = float(tbl_show.iloc[row_idx][col_name])
        row_label = str(tbl_show.iloc[row_idx]["Mês"])
        if row_idx == len(tbl_show) - 1:
            render_formula_bar(
                repo,
                cell_label=f"{row_label}/{ano} · {col_name}",
                value=val,
                cell_key=None,
                formulas=formulas,
                derived_formula="SOMA dos meses registrados",
                on_save_expr=None,
                bar_key=key,
            )
            return

        src_row = sub_sorted.iloc[row_idx]
        mes_num = int(src_row["mes"])
        if col_name == "Total Recebido":
            render_formula_bar(
                repo,
                cell_label=f"{row_label}/{ano} · Total Recebido",
                value=val,
                cell_key=f"ctrl_rec:{int(ano)}:{mes_num}",
                formulas=formulas,
                on_save_expr=lambda expr, m=row_label, r=src_row: save_inline_controle_resumo(
                    repo,
                    [
                        {
                            "Mês": m,
                            "Total Recebido": expr,
                            "Compras / Eventos": str(r["compras"] or ""),
                            "Total Gasto": float(r["total_gasto"]),
                        }
                    ],
                    ano=ano,
                ),
                bar_key=key,
            )
        elif col_name == "Total Gasto":
            render_formula_bar(
                repo,
                cell_label=f"{row_label}/{ano} · Total Gasto",
                value=val,
                cell_key=f"ctrl_gasto:{int(ano)}:{mes_num}",
                formulas=formulas,
                on_save_expr=lambda expr, m=row_label, r=src_row: save_inline_controle_resumo(
                    repo,
                    [
                        {
                            "Mês": m,
                            "Total Recebido": float(r["total_recebido"]),
                            "Compras / Eventos": str(r["compras"] or ""),
                            "Total Gasto": expr,
                        }
                    ],
                    ano=ano,
                ),
                bar_key=key,
            )
        else:
            rec_v = float(src_row["total_recebido"])
            gas_v = float(src_row["total_gasto"])
            render_formula_bar(
                repo,
                cell_label=f"{row_label}/{ano} · Saldo",
                value=val,
                cell_key=None,
                formulas=formulas,
                derived_formula=f"{fmt_brl(rec_v)} - {fmt_brl(gas_v)}",
                on_save_expr=None,
                bar_key=key,
            )
