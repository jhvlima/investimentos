"""Coleta oficial de séries macroeconômicas via API SGS do Banco Central do Brasil."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import requests

from carteira.db.connection import get_connection, set_metadata
from carteira.db.repository import PortfolioRepository

SERIE_SELIC_DIARIA = 11
SERIE_CDI_DIARIO = 12
SERIE_IPCA_MENSAL = 433

BCB_SGS_URL = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{serie}/dados"


@dataclass
class BcbSyncResult:
    atualizados: dict[int, int] = field(default_factory=dict)
    erros: dict[int, str] = field(default_factory=dict)


def baixar_serie_bcb(
    serie: int,
    data_inicial: date,
    data_final: date | None = None,
    timeout: int = 20,
) -> pd.DataFrame:
    """Baixa uma série do SGS em janelas de até 5 anos (limite da API do BCB)."""
    fim = data_final or date.today()
    if data_inicial > fim:
        return pd.DataFrame(columns=["data", "valor"])

    frames: list[pd.DataFrame] = []
    cursor = data_inicial
    headers = {"Accept": "application/json", "User-Agent": "carteira-investimentos-python/0.1"}

    while cursor <= fim:
        janela_fim = min(date(cursor.year + 5, cursor.month, min(cursor.day, 28)), fim)
        params = {
            "formato": "json",
            "dataInicial": cursor.strftime("%d/%m/%Y"),
            "dataFinal": janela_fim.strftime("%d/%m/%Y"),
        }
        resp = requests.get(BCB_SGS_URL.format(serie=serie), params=params, headers=headers, timeout=timeout)
        resp.raise_for_status()
        payload = resp.json()
        if isinstance(payload, list) and payload:
            df_chunk = pd.DataFrame(payload)
            if {"data", "valor"}.issubset(df_chunk.columns):
                df_chunk["data"] = pd.to_datetime(df_chunk["data"], format="%d/%m/%Y", errors="coerce").dt.strftime(
                    "%Y-%m-%d"
                )
                df_chunk["valor"] = pd.to_numeric(
                    df_chunk["valor"].astype(str).str.replace(",", ".", regex=False),
                    errors="coerce",
                )
                df_chunk = df_chunk.dropna(subset=["data", "valor"])
                frames.append(df_chunk[["data", "valor"]])
        cursor = janela_fim + timedelta(days=1)

    if not frames:
        return pd.DataFrame(columns=["data", "valor"])
    out = pd.concat(frames, ignore_index=True).drop_duplicates(subset=["data"], keep="last")
    return out.sort_values("data").reset_index(drop=True)


def sync_indices_bcb(
    repo: PortfolioRepository,
    series: tuple[int, ...] = (SERIE_CDI_DIARIO, SERIE_SELIC_DIARIA, SERIE_IPCA_MENSAL),
    data_inicio_padrao: date = date(2020, 12, 1),
    full_refresh: bool = False,
) -> BcbSyncResult:
    """Sincroniza CDI diário, SELIC e IPCA no banco SQLite."""
    result = BcbSyncResult()
    hoje = date.today()

    for serie in series:
        inicio = data_inicio_padrao
        if not full_refresh:
            existente = repo.get_indices_bcb(serie)
            if not existente.empty:
                ult = existente["data"].max().date()
                inicio = max(data_inicio_padrao, ult - timedelta(days=15))
        try:
            df = baixar_serie_bcb(serie, data_inicial=inicio, data_final=hoje)
            n = repo.upsert_indices_bcb(serie, df)
            result.atualizados[serie] = n
        except Exception as exc:
            result.erros[serie] = str(exc)

    with get_connection(repo.db_path) as conn:
        set_metadata(conn, "ultima_sync_bcb", datetime.now(timezone.utc).isoformat(timespec="seconds"))

    return result
