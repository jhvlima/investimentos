"""Testes unitários da sincronização diária automática de mercado (Yahoo Finance + BCB SGS)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

import pandas as pd
import pytest
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.components.theme import (  # noqa: E402
    MARKET_SYNC_TZ,
    ensure_daily_market_synced,
    is_market_sync_stale,
)
from carteira.db import PortfolioRepository  # noqa: E402


def test_is_market_sync_stale_brt_calendar() -> None:
    now_brt = datetime(2026, 12, 30, 9, 0, tzinfo=MARKET_SYNC_TZ)

    assert is_market_sync_stale(None, now=now_brt) is True
    assert is_market_sync_stale("", now=now_brt) is True
    assert is_market_sync_stale("data-invalida", now=now_brt) is True

    # Ontem em BRT
    assert is_market_sync_stale("2026-12-29T23:55:00-03:00", now=now_brt) is True
    # Virada UTC vs BRT: 01:30Z de 30/12 ainda é 22:30 de 29/12 em BRT -> stale
    assert is_market_sync_stale("2026-12-30T01:30:00Z", now=now_brt) is True

    # Hoje em BRT (ou equivalente UTC 11:30Z = 08:30 BRT) -> atualizado
    assert is_market_sync_stale("2026-12-30T08:00:00-03:00", now=now_brt) is False
    assert is_market_sync_stale("2026-12-30T11:30:00Z", now=now_brt) is False
    # Naive timestamp é assumido UTC
    assert is_market_sync_stale("2026-12-30T11:30:00", now=now_brt) is False


def test_ensure_daily_market_synced_runs_once_per_day_and_respects_guards(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = PortfolioRepository(tmp_path / "sync.db")
    now_brt = datetime(2026, 12, 30, 9, 0, tzinfo=MARKET_SYNC_TZ)
    yesterday_iso = (now_brt - timedelta(days=1)).astimezone(timezone.utc).isoformat(timespec="seconds")
    today_iso = now_brt.astimezone(timezone.utc).isoformat(timespec="seconds")

    yf_calls: list[bool] = []
    bcb_calls: list[bool] = []

    def fake_yf(r: PortfolioRepository, full_refresh: bool = False) -> None:
        yf_calls.append(full_refresh)
        r.set_metadado("ultima_sync_yahoo", today_iso)

    def fake_bcb(r: PortfolioRepository, full_refresh: bool = False) -> None:
        bcb_calls.append(full_refresh)
        r.set_metadado("ultima_sync_bcb", today_iso)

    monkeypatch.setattr("carteira.market.sync_precos_yahoo", fake_yf)
    monkeypatch.setattr("carteira.market.sync_indices_bcb", fake_bcb)
    monkeypatch.delenv("CARTEIRA_DISABLE_AUTO_MARKET_SYNC", raising=False)

    fake_session: dict = {}
    monkeypatch.setattr(st, "session_state", fake_session)

    # 1. Ignora em Modo Demo
    monkeypatch.setattr("app.components.theme.is_demo_mode", lambda: True)
    assert ensure_daily_market_synced(repo, now=now_brt) is False
    assert yf_calls == [] and bcb_calls == []

    # 2. Ignora quando desabilitado por env var
    monkeypatch.setattr("app.components.theme.is_demo_mode", lambda: False)
    monkeypatch.setenv("CARTEIRA_DISABLE_AUTO_MARKET_SYNC", "1")
    fake_session.clear()
    assert ensure_daily_market_synced(repo, now=now_brt) is False
    assert yf_calls == [] and bcb_calls == []

    # 3. Ignora em banco vazio sem ativos
    monkeypatch.delenv("CARTEIRA_DISABLE_AUTO_MARKET_SYNC", raising=False)
    fake_session.clear()
    assert ensure_daily_market_synced(repo, now=now_brt) is False
    assert yf_calls == [] and bcb_calls == []

    # 4. Com ativo e sync desatualizada (ontem), dispara Yahoo e BCB uma única vez
    repo.upsert_ativo("ITUB4", "ITUB4.SA", "Itaú", "ACAO_BR", "Bancos", "BRL")
    repo.upsert_precos_mercado(
        pd.DataFrame(
            [
                {
                    "yahoo_ticker": "ITUB4.SA",
                    "data": "2026-12-29",
                    "open": 30.0,
                    "high": 30.0,
                    "low": 30.0,
                    "close": 30.0,
                    "adj_close": 30.0,
                    "volume": 100.0,
                    "dividends": 0.0,
                    "stock_splits": 0.0,
                }
            ]
        )
    )
    repo.upsert_indices_bcb(12, pd.DataFrame([{"data": "2026-12-29", "valor": 0.04}]))
    repo.set_metadado("ultima_sync_yahoo", yesterday_iso)
    repo.set_metadado("ultima_sync_bcb", yesterday_iso)

    fake_session.clear()
    assert ensure_daily_market_synced(repo, now=now_brt) is True
    assert yf_calls == [False]
    assert bcb_calls == [False]

    # Mesma sessão -> não repete
    assert ensure_daily_market_synced(repo, now=now_brt) is False
    assert len(yf_calls) == 1 and len(bcb_calls) == 1

    # Nova sessão no mesmo dia -> timestamp já é de hoje, não repete
    fake_session.clear()
    assert ensure_daily_market_synced(repo, now=now_brt) is False
    assert len(yf_calls) == 1 and len(bcb_calls) == 1

    # 5. Erro de rede nos mocks não derruba a página e grava _market_sync_error
    def boom_yf(r: PortfolioRepository, full_refresh: bool = False) -> None:
        raise RuntimeError("sem internet")

    monkeypatch.setattr("carteira.market.sync_precos_yahoo", boom_yf)
    repo.set_metadado("ultima_sync_yahoo", yesterday_iso)
    fake_session.clear()
    assert ensure_daily_market_synced(repo, now=now_brt) is False
    assert "sem internet" in fake_session.get("_market_sync_error", "")
