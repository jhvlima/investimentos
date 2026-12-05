"""Testes unitários e de round-trip da sincronização Turso (Hrana v2 HTTP API)."""

from __future__ import annotations

import base64
import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from carteira.db import (
    USER_TABLES,
    PortfolioRepository,
    TursoConfig,
    get_connection,
    get_turso_config,
    pull_from_turso,
    push_to_turso,
)
from carteira.db.turso import _decode_cell, _encode_arg, normalize_turso_url


class _MockHranaResponse:
    def __init__(self, status_code: int, payload: dict[str, Any]) -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload)

    def json(self) -> dict[str, Any]:
        return self._payload


def _encode_sqlite_cell_to_hrana(val: Any) -> dict[str, Any]:
    if val is None:
        return {"type": "null"}
    if isinstance(val, int) and not isinstance(val, bool):
        return {"type": "integer", "value": str(val)}
    if isinstance(val, float):
        return {"type": "float", "value": val}
    if isinstance(val, (bytes, bytearray)):
        return {"type": "blob", "base64": base64.b64encode(bytes(val)).decode("ascii")}
    return {"type": "text", "value": str(val)}


def _decode_hrana_arg(arg: dict[str, Any]) -> Any:
    t = arg["type"]
    if t == "null":
        return None
    if t == "integer":
        assert isinstance(arg["value"], str), "Hrana v2 exige inteiros codificados como string"
        return int(arg["value"])
    if t == "float":
        assert isinstance(arg["value"], (int, float))
        return float(arg["value"])
    if t == "blob":
        return base64.b64decode(arg["base64"])
    return str(arg["value"])


def _install_mock_turso_server(monkeypatch: pytest.MonkeyPatch, remote_conn: sqlite3.Connection) -> list[str]:
    """Simula um servidor Turso Hrana v2 (`/v2/pipeline`) usando um sqlite3 em memória."""
    calls: list[str] = []

    def fake_post(url: str, headers: dict[str, str], json: dict[str, Any], timeout: float) -> _MockHranaResponse:
        assert url.endswith("/v2/pipeline")
        assert headers.get("Authorization") == "Bearer tok-teste"
        calls.append(url)

        results: list[dict[str, Any]] = []
        for req in json["requests"]:
            if req["type"] == "close":
                results.append({"type": "ok", "response": {"type": "close"}})
                continue

            stmt = req["stmt"]
            sql = stmt["sql"]
            args = [_decode_hrana_arg(a) for a in stmt.get("args", [])]
            try:
                cur = remote_conn.execute(sql, args)
                cols = [{"name": d[0]} for d in (cur.description or [])]
                rows = [
                    [_encode_sqlite_cell_to_hrana(cell) for cell in row]
                    for row in (cur.fetchall() if cur.description else [])
                ]
                results.append(
                    {
                        "type": "ok",
                        "response": {
                            "type": "execute",
                            "result": {"cols": cols, "rows": rows},
                        },
                    }
                )
            except sqlite3.Error as exc:
                results.append({"type": "error", "error": {"message": str(exc)}})

        return _MockHranaResponse(200, {"results": results})

    monkeypatch.setattr("carteira.db.turso.requests.post", fake_post)
    return calls


def test_normalize_turso_url() -> None:
    assert normalize_turso_url("libsql://carteira-user.turso.io") == "https://carteira-user.turso.io/v2/pipeline"
    assert normalize_turso_url("wss://carteira-user.turso.io/") == "https://carteira-user.turso.io/v2/pipeline"
    assert normalize_turso_url("https://carteira-user.turso.io/v2/pipeline") == "https://carteira-user.turso.io/v2/pipeline"
    assert normalize_turso_url("http://127.0.0.1:8080") == "http://127.0.0.1:8080/v2/pipeline"


def test_hrana_encode_decode_roundtrip() -> None:
    assert _encode_arg(None) == {"type": "null"}
    assert _decode_cell({"type": "null"}) is None

    assert _encode_arg(True) == {"type": "integer", "value": "1"}
    assert _encode_arg(42) == {"type": "integer", "value": "42"}
    assert _decode_cell({"type": "integer", "value": "42"}) == 42

    assert _encode_arg(3.14) == {"type": "float", "value": 3.14}
    assert _decode_cell({"type": "float", "value": 3.14}) == pytest.approx(3.14)

    assert _encode_arg("PETR4") == {"type": "text", "value": "PETR4"}
    assert _decode_cell({"type": "text", "value": "PETR4"}) == "PETR4"

    blob_enc = _encode_arg(b"\x01\x02")
    assert blob_enc == {"type": "blob", "base64": "AQI="}
    assert _decode_cell(blob_enc) == b"\x01\x02"


def test_push_and_pull_roundtrip_all_user_tables(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src_db = tmp_path / "src.db"
    dst_db = tmp_path / "dst.db"
    repo = PortfolioRepository(src_db)

    aid = repo.upsert_ativo("PETR4", "PETR4.SA", nome="Petrobras PN", classe="ACAO_BR", setor="Petróleo", besst=True)
    repo.insert_operacao("2025-02-10", aid, "COMPRA", 100.0, 35.50, taxa=1.25, corretora="Rico")
    repo.insert_evento_corporativo("2025-03-01", aid, "DESDOBRAMENTO", fator=2.0, observacao="2:1")
    repo.insert_provento(
        "2025-04-05",
        aid,
        "DIVIDENDO",
        quantidade=200.0,
        preco_unitario=0.60,
        valor_total=120.0,
        fonte="teste",
    )
    tid = repo.insert_renda_fixa_titulo("2025-01-15", "Banco Inter", "CDB 110% CDI", "CDI", 1.10, 1.0, 5000.0, 5000.0)
    repo.insert_renda_fixa_resgate(tid, "2026-01-15", 5600.0, taxas=90.0, valor_liquido=5510.0)
    repo.insert_aporte_caixa("2025-01-10", "ACAO_BR", 4000.0, corretora="Rico")
    repo.set_saldo_conta("saldo_conta_b3", 525.75)
    repo.upsert_orcamento_meta(2026, "Investimentos", 0.35)
    repo.upsert_orcamento_mensal(2026, 3, renda_planejada=8000.0, renda_real=8500.0)
    repo.upsert_gasto_mensal(2026, 3, "Investimentos", 3000.0, observacao="Aporte")
    repo.upsert_controle_resumo_mensal(2026, 3, 8500.0, "Livros", 4200.0)

    # Cache de mercado local NÃO deve ir para o Turso
    with get_connection(repo.db_path) as conn:
        conn.execute(
            "INSERT INTO precos_mercado (yahoo_ticker, data, close, volume) VALUES (?, ?, ?, ?)",
            ("PETR4.SA", "2026-01-10", 38.0, 1000.0),
        )
        conn.execute("INSERT INTO indices_bcb (serie, data, valor) VALUES (?, ?, ?)", (12, "2026-01-10", 0.05))
        conn.commit()

    remote_conn = sqlite3.connect(":memory:")
    _install_mock_turso_server(monkeypatch, remote_conn)
    cfg = TursoConfig(database_url="libsql://mock-carteira.turso.io", auth_token="tok-teste")

    pushed = push_to_turso(src_db, config=cfg)
    assert set(pushed.keys()) == set(USER_TABLES)
    assert all(pushed[t] == 1 for t in USER_TABLES)

    # Cache de mercado não deve existir populado remotamente
    assert remote_conn.execute("SELECT COUNT(*) FROM precos_mercado").fetchone()[0] == 0
    assert remote_conn.execute("SELECT COUNT(*) FROM indices_bcb").fetchone()[0] == 0

    pulled = pull_from_turso(dst_db, config=cfg)
    assert pulled == pushed

    dst_repo = PortfolioRepository(dst_db)
    assert dst_repo.get_ativos()["ticker"].tolist() == ["PETR4"]
    assert len(dst_repo.get_operacoes()) == 1
    assert len(dst_repo.get_eventos_corporativos()) == 1
    assert len(dst_repo.get_proventos()) == 1
    assert len(dst_repo.get_renda_fixa_titulos()) == 1
    assert len(dst_repo.get_renda_fixa_resgates()) == 1
    assert len(dst_repo.get_aportes_caixa()) == 1
    assert dst_repo.get_metadados().get("saldo_conta_b3") == "525.75"
    assert dst_repo.get_orcamento_metas(2026)["percentual"].tolist() == [pytest.approx(0.35)]
    assert dst_repo.get_orcamento_mensal(2026)["renda_real"].tolist() == [pytest.approx(8500.0)]
    assert dst_repo.get_gastos_mensais(2026)["valor"].tolist() == [pytest.approx(3000.0)]
    assert dst_repo.get_controle_resumo_mensal(2026)["compras"].tolist() == ["Livros"]


def test_pull_from_empty_remote_preserves_local_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    local_db = tmp_path / "local.db"
    repo = PortfolioRepository(local_db)
    aid = repo.upsert_ativo("ITUB4", "ITUB4.SA", nome="Itaú Unibanco", classe="ACAO_BR", besst=True)
    repo.insert_operacao("2025-05-01", aid, "COMPRA", 50.0, 34.0, corretora="Rico")

    # Remoto possui o schema mas nenhuma linha ainda
    from carteira.db.connection import SCHEMA_PATH

    remote_conn = sqlite3.connect(":memory:")
    remote_conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    _install_mock_turso_server(monkeypatch, remote_conn)
    cfg = TursoConfig(database_url="libsql://mock-carteira.turso.io", auth_token="tok-teste")

    pulled = pull_from_turso(local_db, config=cfg)
    assert sum(pulled.values()) == 0
    assert repo.get_ativos()["ticker"].tolist() == ["ITUB4"]
    assert len(repo.get_operacoes()) == 1


def test_get_turso_config_returns_none_when_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TURSO_DATABASE_URL", "")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    assert get_turso_config() is None
