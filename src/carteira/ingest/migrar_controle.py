"""Migração da planilha 'Controle_Financeiro' (Planejado, Gastos Reais e Controle) para SQLite."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any

import openpyxl
from openpyxl.utils import range_boundaries

from carteira.db.connection import get_connection, set_metadata
from carteira.db.repository import PortfolioRepository
from carteira.ingest.normalizacao import normalizar_numero, normalizar_texto

MESES_PT: dict[str, int] = {
    "janeiro": 1,
    "fevereiro": 2,
    "marco": 3,
    "abril": 4,
    "maio": 5,
    "junho": 6,
    "julho": 7,
    "agosto": 8,
    "setembro": 9,
    "outubro": 10,
    "novembro": 11,
    "dezembro": 12,
}

MESES_NOMES: dict[int, str] = {
    1: "Janeiro",
    2: "Fevereiro",
    3: "Março",
    4: "Abril",
    5: "Maio",
    6: "Junho",
    7: "Julho",
    8: "Agosto",
    9: "Setembro",
    10: "Outubro",
    11: "Novembro",
    12: "Dezembro",
}


@dataclass
class ControleMigrationSummary:
    arquivo_origem: str
    metas: int = 0
    meses_orcamento: int = 0
    gastos_registros: int = 0
    resumos_controle: int = 0
    valor_em_conta_corrente: float = 0.0


def _mes_para_int(valor: Any) -> int | None:
    return MESES_PT.get(normalizar_texto(valor))


def _extrair_ano_nome(nome_tabela: str) -> int | None:
    m = re.search(r"(20\d{2})", nome_tabela)
    return int(m.group(1)) if m else None


def _iter_table_rows(ws: Any, ref: str) -> list[list[Any]]:
    min_col, min_row, max_col, max_row = range_boundaries(ref)
    rows = []
    for r in range(min_row, max_row + 1):
        rows.append([ws.cell(r, c).value for c in range(min_col, max_col + 1)])
    return rows


def migrar_controle_financeiro(
    xlsx_path: Path | str,
    repo: PortfolioRepository,
) -> ControleMigrationSummary:
    """Importa Planejado, Gastos Reais e Controle de Controle_Financeiro.xlsx de forma idempotente."""
    path = Path(xlsx_path)
    wb = openpyxl.load_workbook(path, data_only=True)
    summary = ControleMigrationSummary(arquivo_origem=str(path))

    with get_connection(repo.db_path) as conn:
        # 1. ABA PLANEJADO (rendas planejadas + metas percentuais por ano)
        if "Planejado" in wb.sheetnames:
            ws = wb["Planejado"]
            tabelas_planejado = [
                (name, ref) for name, ref in ws.tables.items() if "planejado" in normalizar_texto(name)
            ]
            # Ordena pela linha inicial para associar com a tabela de referência ao lado (colunas K:L)
            tabelas_planejado.sort(key=lambda item: range_boundaries(item[1])[1])

            for tname, ref in tabelas_planejado:
                ano = _extrair_ano_nome(tname)
                if ano is None:
                    continue
                min_col, min_row, max_col, max_row = range_boundaries(ref)
                # Renda planejada mensal
                for r in range(min_row + 1, max_row + 1):
                    mes = _mes_para_int(ws.cell(r, min_col).value)
                    renda_plan = normalizar_numero(ws.cell(r, min_col + 1).value, default=0.0) or 0.0
                    if mes is not None:
                        repo.upsert_orcamento_mensal(ano=ano, mes=mes, renda_planejada=renda_plan, conn=conn)
                        summary.meses_orcamento += 1

                # Metas percentuais nas colunas K:L alinhadas ao mesmo bloco de linhas
                for r in range(min_row + 1, max_row + 1):
                    cat = str(ws.cell(r, 11).value or "").strip()
                    pct = normalizar_numero(ws.cell(r, 12).value)
                    if not cat or normalizar_texto(cat) == "total" or pct is None:
                        continue
                    repo.upsert_orcamento_meta(ano=ano, categoria=cat, percentual=pct, conn=conn)
                    summary.metas += 1

        # 2. ABA GASTOS REAIS (renda real + gastos por categoria por mês)
        if "Gastos Reais" in wb.sheetnames:
            ws = wb["Gastos Reais"]
            tabelas_gastos = [
                (name, ref) for name, ref in ws.tables.items() if "gastos" in normalizar_texto(name)
            ]
            for tname, ref in tabelas_gastos:
                ano = _extrair_ano_nome(tname)
                if ano is None:
                    continue
                rows = _iter_table_rows(ws, ref)
                if len(rows) < 2:
                    continue
                headers = [str(h or "").strip() for h in rows[0]]
                for row in rows[1:]:
                    mes = _mes_para_int(row[0] if row else None)
                    if mes is None:
                        continue
                    renda_real = normalizar_numero(row[1] if len(row) > 1 else None, default=0.0) or 0.0
                    repo.upsert_orcamento_mensal(ano=ano, mes=mes, renda_real=renda_real, conn=conn)

                    for idx_c in range(2, len(headers)):
                        cat = headers[idx_c]
                        if not cat or "total" in normalizar_texto(cat):
                            continue
                        val = normalizar_numero(row[idx_c] if idx_c < len(row) else None)
                        if val is not None and val > 0:
                            repo.upsert_gasto_mensal(
                                ano=ano,
                                mes=mes,
                                categoria=cat,
                                valor=val,
                                fonte="migracao_controle",
                                conn=conn,
                            )
                            summary.gastos_registros += 1

        # 3. ABA CONTROLE (valor em conta corrente + resumos anuais com compras)
        if "Controle" in wb.sheetnames:
            ws = wb["Controle"]
            # Procura linha 'Valor em conta' nas primeiras 10 linhas
            for r in range(1, 10):
                lbl = normalizar_texto(ws.cell(r, 1).value)
                if "valor em conta" in lbl:
                    val_conta = normalizar_numero(ws.cell(r, 2).value, default=0.0) or 0.0
                    set_metadata(conn, "valor_em_conta_corrente", f"{val_conta:.2f}")
                    summary.valor_em_conta_corrente = val_conta
                    break

            for tname, ref in ws.tables.items():
                if "resumo" not in normalizar_texto(tname):
                    continue
                ano = _extrair_ano_nome(tname)
                if ano is None:
                    continue
                rows = _iter_table_rows(ws, ref)
                for row in rows[1:]:
                    mes = _mes_para_int(row[0] if row else None)
                    if mes is None:
                        continue
                    recebido = normalizar_numero(row[1] if len(row) > 1 else None, default=0.0) or 0.0
                    compras = str(row[2] or "").strip() if len(row) > 2 else ""
                    gasto = normalizar_numero(row[3] if len(row) > 3 else None, default=0.0) or 0.0
                    repo.upsert_controle_resumo_mensal(
                        ano=ano,
                        mes=mes,
                        total_recebido=recebido,
                        compras=compras,
                        total_gasto=gasto,
                        conn=conn,
                    )
                    summary.resumos_controle += 1

        set_metadata(conn, "ultima_migracao_controle", path.name)

    wb.close()
    return summary
