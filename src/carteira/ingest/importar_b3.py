"""Importador idempotente de extratos de movimentação da B3 (.xlsx)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from carteira.db.connection import get_connection
from carteira.db.repository import PortfolioRepository, make_hash
from carteira.ingest.normalizacao import (
    classificar_tipo_provento,
    normalizar_data,
    normalizar_nome_empresa,
    normalizar_numero,
    normalizar_texto,
    normalizar_ticker,
)


@dataclass
class B3ImportResult:
    arquivo: str
    linhas_lidas: int
    proventos_novos: int
    proventos_duplicados: int
    eventos_ignorados: int
    detalhes_novos: pd.DataFrame


def _ler_planilha_b3(source: Path | str | Any) -> pd.DataFrame:
    xl = pd.ExcelFile(source, engine="openpyxl")
    sheet = "Movimentação" if "Movimentação" in xl.sheet_names else xl.sheet_names[0]
    df = pd.read_excel(xl, sheet_name=sheet)
    df.columns = [str(c).strip() for c in df.columns]
    return df


def _extrair_proventos_b3(df: pd.DataFrame) -> tuple[list[dict[str, Any]], int]:
    registros: list[dict[str, Any]] = []
    ignorados = 0
    for row in df.to_dict(orient="records"):
        entrada_saida = normalizar_texto(row.get("Entrada/Saída"))
        if entrada_saida != "credito":
            ignorados += 1
            continue
        tipo_prov = classificar_tipo_provento(row.get("Movimentação"))
        if not tipo_prov:
            ignorados += 1
            continue

        data_iso = normalizar_data(row.get("Data"))
        produto_raw = str(row.get("Produto") or "").strip()
        ticker = normalizar_ticker(produto_raw)
        valor_total = normalizar_numero(row.get("Valor da Operação"))
        quantidade = normalizar_numero(row.get("Quantidade"), default=0.0) or 0.0
        preco_unit = normalizar_numero(row.get("Preço unitário"), default=0.0) or 0.0

        if not data_iso or not ticker or valor_total is None or valor_total <= 0:
            ignorados += 1
            continue

        nome_bruto = produto_raw.split(" - ", 1)[1].strip() if " - " in produto_raw else ticker
        h = make_hash("prov_b3", data_iso, ticker, tipo_prov, f"{valor_total:.4f}")
        registros.append(
            {
                "data": data_iso,
                "ticker": ticker,
                "nome": normalizar_nome_empresa(nome_bruto, fallback=ticker),
                "tipo": tipo_prov,
                "quantidade": quantidade,
                "preco_unitario": preco_unit,
                "valor_total": valor_total,
                "hash_dedup": h,
            }
        )
    return registros, ignorados


def preview_extrato_b3(
    source: Path | str | Any,
    repo: PortfolioRepository,
    nome_arquivo: str = "",
) -> B3ImportResult:
    """Analisa um extrato B3 sem gravar no banco, retornando o que é novo vs. duplicado."""
    df = _ler_planilha_b3(source)
    registros, ignorados = _extrair_proventos_b3(df)

    with get_connection(repo.db_path) as conn:
        existentes = {
            r["hash_dedup"]
            for r in conn.execute("SELECT hash_dedup FROM proventos WHERE hash_dedup IS NOT NULL").fetchall()
        }

    novos = []
    vistos_no_arquivo: set[str] = set()
    duplicados = 0
    for rec in registros:
        h = rec["hash_dedup"]
        if h in existentes or h in vistos_no_arquivo:
            duplicados += 1
        else:
            vistos_no_arquivo.add(h)
            novos.append(rec)

    return B3ImportResult(
        arquivo=nome_arquivo or str(source),
        linhas_lidas=len(df),
        proventos_novos=len(novos),
        proventos_duplicados=duplicados,
        eventos_ignorados=ignorados,
        detalhes_novos=pd.DataFrame(novos),
    )


def importar_extrato_b3(
    source: Path | str | Any,
    repo: PortfolioRepository,
    nome_arquivo: str = "",
) -> B3ImportResult:
    """Importa proventos de um extrato B3 (.xlsx) de forma idempotente no SQLite."""
    preview = preview_extrato_b3(source, repo, nome_arquivo=nome_arquivo)
    if preview.detalhes_novos.empty:
        return preview

    ativos_df = repo.get_ativos()
    ticker_to_id = dict(zip(ativos_df["ticker"], ativos_df["id"])) if not ativos_df.empty else {}

    inseridos = 0
    with get_connection(repo.db_path) as conn:
        for rec in preview.detalhes_novos.to_dict(orient="records"):
            ticker = rec["ticker"]
            if ticker not in ticker_to_id:
                ativo_id = repo.upsert_ativo(
                    ticker=ticker,
                    yahoo_ticker=f"{ticker}.SA",
                    nome=rec["nome"],
                    classe="ACAO_BR",
                    moeda="BRL",
                    conn=conn,
                )
                ticker_to_id[ticker] = ativo_id
            ok = repo.insert_provento(
                data=rec["data"],
                ativo_id=ticker_to_id[ticker],
                tipo=rec["tipo"],
                quantidade=rec["quantidade"],
                preco_unitario=rec["preco_unitario"],
                valor_total=rec["valor_total"],
                moeda="BRL",
                fonte=f"b3:{Path(preview.arquivo).name}",
                hash_dedup=rec["hash_dedup"],
                conn=conn,
            )
            if ok:
                inseridos += 1

    return B3ImportResult(
        arquivo=preview.arquivo,
        linhas_lidas=preview.linhas_lidas,
        proventos_novos=inseridos,
        proventos_duplicados=preview.proventos_duplicados + (len(preview.detalhes_novos) - inseridos),
        eventos_ignorados=preview.eventos_ignorados,
        detalhes_novos=preview.detalhes_novos,
    )
