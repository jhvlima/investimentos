"""Coleta histórica e incremental de cotações e proventos de mercado via Yahoo Finance."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import time

import pandas as pd
import yfinance as yf

from carteira.db.connection import get_connection, set_metadata
from carteira.db.repository import PortfolioRepository

BENCHMARK_TICKERS: tuple[str, ...] = (
    "USDBRL=X",
    "BTC-USD",
    "^BVSP",
    "^GSPC",
)


def sintetizar_btc_brl(repo: PortfolioRepository) -> int:
    """Constrói a série diária BTC-BRL combinando BTC-USD e USDBRL=X do cache SQLite."""
    precos = repo.get_precos_mercado(["BTC-USD", "USDBRL=X"])
    if precos.empty:
        return 0
    btc = precos[precos["yahoo_ticker"] == "BTC-USD"].set_index("data").sort_index()
    fx = precos[precos["yahoo_ticker"] == "USDBRL=X"].set_index("data").sort_index()
    if btc.empty or fx.empty:
        return 0

    fx_close = fx["close"].reindex(btc.index, method="ffill").bfill()
    df_brl = pd.DataFrame(
        {
            "yahoo_ticker": "BTC-BRL",
            "data": btc.index.strftime("%Y-%m-%d"),
            "open": btc["open"].values * fx_close.values,
            "high": btc["high"].values * fx_close.values,
            "low": btc["low"].values * fx_close.values,
            "close": btc["close"].values * fx_close.values,
            "adj_close": btc["adj_close"].values * fx_close.values,
            "volume": btc["volume"].values,
            "dividends": 0.0,
            "stock_splits": 0.0,
        }
    ).dropna(subset=["close"])
    return repo.upsert_precos_mercado(df_brl)


@dataclass
class YahooSyncResult:
    atualizados: dict[str, int] = field(default_factory=dict)
    erros: dict[str, str] = field(default_factory=dict)


def baixar_serie_yahoo(
    yahoo_ticker: str,
    start: str | None = None,
    tentativas: int = 3,
    incluir_hoje: bool = True,
) -> pd.DataFrame:
    """Baixa histórico diário de um ativo no Yahoo Finance com retry exponencial."""
    ultimo_erro: Exception | None = None
    for tentativa in range(1, tentativas + 1):
        try:
            kwargs = {
                "interval": "1d",
                "auto_adjust": False,
                "actions": True,
                "repair": False,
            }
            if start:
                kwargs["start"] = start
            else:
                kwargs["period"] = "max"
            hist = yf.Ticker(yahoo_ticker).history(**kwargs)
            if hist.empty:
                raise ValueError("DataFrame vazio retornado pelo Yahoo Finance")

            if not incluir_hoje:
                tz = hist.index.tz
                hoje = pd.Timestamp.now(tz=tz).date() if tz else datetime.now().date()
                hist = hist[hist.index.date < hoje]

            if hist.empty:
                return pd.DataFrame()

            dados = hist.copy().reset_index()
            col_data = "Date" if "Date" in dados.columns else "Datetime"
            datas = pd.to_datetime(dados.pop(col_data), utc=True, errors="coerce")
            dados.insert(0, "data", datas.dt.strftime("%Y-%m-%d"))
            dados.insert(0, "yahoo_ticker", yahoo_ticker)

            rename_map = {
                "Open": "open",
                "High": "high",
                "Low": "low",
                "Close": "close",
                "Adj Close": "adj_close",
                "Volume": "volume",
                "Dividends": "dividends",
                "Stock Splits": "stock_splits",
            }
            dados = dados.rename(columns=rename_map)
            for col in ("open", "high", "low", "close", "adj_close", "volume"):
                if col not in dados.columns:
                    dados[col] = pd.NA
            for col in ("dividends", "stock_splits"):
                if col not in dados.columns:
                    dados[col] = 0.0
            dados["adj_close"] = dados["adj_close"].fillna(dados["close"])
            dados = dados.dropna(subset=["data", "close"])
            dados = dados.drop_duplicates(subset=["yahoo_ticker", "data"], keep="last")
            return dados[
                [
                    "yahoo_ticker",
                    "data",
                    "open",
                    "high",
                    "low",
                    "close",
                    "adj_close",
                    "volume",
                    "dividends",
                    "stock_splits",
                ]
            ]
        except Exception as exc:
            ultimo_erro = exc
            if tentativa < tentativas:
                time.sleep(1.5 * tentativa)

    raise RuntimeError(f"Falha ao baixar {yahoo_ticker}: {ultimo_erro}") from ultimo_erro


def sync_precos_yahoo(
    repo: PortfolioRepository,
    tickers: list[str] | None = None,
    full_refresh: bool = False,
) -> YahooSyncResult:
    """Sincroniza cotações dos ativos da carteira e benchmarks no SQLite."""
    result = YahooSyncResult()

    if tickers:
        lista_tickers = list(dict.fromkeys(tickers))
    else:
        ativos_df = repo.get_ativos()
        carteira_tickers = ativos_df["yahoo_ticker"].dropna().unique().tolist() if not ativos_df.empty else []
        lista_tickers = list(dict.fromkeys([*carteira_tickers, *BENCHMARK_TICKERS]))

    latest = repo.get_latest_prices()
    sintetizar_btc = "BTC-BRL" in lista_tickers or tickers is None
    lista_download = [t for t in lista_tickers if t != "BTC-BRL"]
    if sintetizar_btc:
        for req in ("BTC-USD", "USDBRL=X"):
            if req not in lista_download:
                lista_download.append(req)

    for yt in lista_download:
        start_str: str | None = None
        if not full_refresh and yt in latest:
            # Rebaixa últimos 10 dias para capturar ajustes e dividendos recentes
            dt_ult = pd.to_datetime(latest[yt]["data"]).date()
            start_str = (dt_ult - timedelta(days=10)).isoformat()
        try:
            df = baixar_serie_yahoo(yt, start=start_str)
            n = repo.upsert_precos_mercado(df)
            result.atualizados[yt] = n
        except Exception as exc:
            result.erros[yt] = str(exc)

    if sintetizar_btc:
        n_brl = sintetizar_btc_brl(repo)
        if n_brl > 0:
            result.atualizados["BTC-BRL"] = n_brl

    with get_connection(repo.db_path) as conn:
        set_metadata(conn, "ultima_sync_yahoo", datetime.now(timezone.utc).isoformat(timespec="seconds"))

    return result
