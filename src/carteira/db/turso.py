"""Sincronização bidirecional entre SQLite local e Turso (libSQL Hrana v2 HTTP API)."""

from __future__ import annotations

import base64
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

from .connection import DEFAULT_DB_PATH, PROJECT_ROOT, SCHEMA_PATH, init_db, reset_init_cache

# Ordem respeita dependências de Foreign Keys para inserção (reversa para deleção).
# Tabelas de cache de mercado (precos_mercado, indices_bcb) ficam apenas locais por performance.
USER_TABLES: tuple[str, ...] = (
    "ativos",
    "operacoes",
    "eventos_corporativos",
    "proventos",
    "renda_fixa_titulos",
    "renda_fixa_resgates",
    "aportes_caixa",
    "metadados",
    "orcamento_metas",
    "orcamento_mensal",
    "gastos_mensais",
    "controle_resumo_mensal",
)


def _load_dotenv_if_present(dotenv_path: Path | None = None) -> None:
    """Carrega variáveis de `.env` na raiz do projeto sem sobrescrever variáveis já definidas."""
    path = dotenv_path or (PROJECT_ROOT / ".env")
    if not path.is_file():
        return
    try:
        content = path.read_text(encoding="utf-8")
    except OSError:
        return
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
            val = val[1:-1]
        if key:
            os.environ.setdefault(key, val)


def normalize_turso_url(raw_url: str) -> str:
    """Normaliza URL `libsql://` ou `wss://` para endpoint HTTP `/v2/pipeline`."""
    url = raw_url.strip()
    if url.startswith("libsql://"):
        url = "https://" + url[len("libsql://") :]
    elif url.startswith("wss://"):
        url = "https://" + url[len("wss://") :]
    elif url.startswith("ws://"):
        url = "http://" + url[len("ws://") :]
    elif not url.startswith(("http://", "https://")):
        url = "https://" + url

    url = url.rstrip("/")
    if not url.endswith("/v2/pipeline"):
        url = f"{url}/v2/pipeline"
    return url


@dataclass(frozen=True)
class TursoConfig:
    """Credenciais de conexão com um banco Turso/libSQL."""

    database_url: str
    auth_token: str

    @property
    def pipeline_url(self) -> str:
        return normalize_turso_url(self.database_url)


def get_turso_config(url: str | None = None, token: str | None = None) -> TursoConfig | None:
    """Resolve URL e token do Turso a partir dos parâmetros, ambiente ou `.env`."""
    _load_dotenv_if_present()
    resolved_url = (url if url is not None else os.environ.get("TURSO_DATABASE_URL", "")).strip()
    resolved_token = (token if token is not None else os.environ.get("TURSO_AUTH_TOKEN", "")).strip()
    if not resolved_url or not resolved_token:
        return None
    return TursoConfig(database_url=resolved_url, auth_token=resolved_token)


def is_turso_configured() -> bool:
    """Indica se as credenciais do Turso estão disponíveis no ambiente."""
    return get_turso_config() is not None


def _encode_arg(value: Any) -> dict[str, Any]:
    """Codifica um valor Python para argumento Hrana v2."""
    if value is None:
        return {"type": "null"}
    if isinstance(value, bool):
        return {"type": "integer", "value": "1" if value else "0"}
    if isinstance(value, int):
        return {"type": "integer", "value": str(value)}
    if isinstance(value, float):
        return {"type": "float", "value": value}
    if isinstance(value, (bytes, bytearray)):
        return {"type": "blob", "base64": base64.b64encode(bytes(value)).decode("ascii")}
    return {"type": "text", "value": str(value)}


def _decode_cell(cell: dict[str, Any]) -> Any:
    """Decodifica uma célula de resultado Hrana v2 para tipo nativo Python."""
    ctype = cell.get("type")
    if ctype == "null" or ctype is None:
        return None
    if ctype == "integer":
        return int(cell["value"])
    if ctype == "float":
        return float(cell["value"])
    if ctype == "blob":
        return base64.b64decode(cell["base64"])
    return str(cell.get("value", ""))


def _split_sql_statements(sql_script: str) -> list[str]:
    """Divide um script SQL em instruções individuais, preservando integridade com sqlite3.complete_statement."""
    statements: list[str] = []
    buffer: list[str] = []
    for raw_line in sql_script.splitlines():
        stripped = raw_line.strip()
        if not buffer and (not stripped or stripped.startswith("--")):
            continue
        buffer.append(raw_line)
        candidate = "\n".join(buffer)
        if sqlite3.complete_statement(candidate):
            stmt = candidate.strip()
            if stmt:
                statements.append(stmt)
            buffer.clear()
    leftover = "\n".join(buffer).strip()
    if leftover:
        statements.append(leftover)
    return statements


class TursoClient:
    """Cliente minimalista da API HTTP Hrana v2 (`/v2/pipeline`) usando apenas `requests`."""

    def __init__(self, config: TursoConfig, timeout: float = 30.0) -> None:
        self.config = config
        self.timeout = timeout

    def execute_batch(self, statements: list[tuple[str, list[Any]]]) -> list[list[dict[str, Any]]]:
        """Executa uma lista de `(sql, args)` em um único pipeline HTTP."""
        if not statements:
            return []

        reqs: list[dict[str, Any]] = []
        for sql, args in statements:
            reqs.append(
                {
                    "type": "execute",
                    "stmt": {
                        "sql": sql,
                        "args": [_encode_arg(a) for a in args],
                    },
                }
            )
        reqs.append({"type": "close"})

        resp = requests.post(
            self.config.pipeline_url,
            headers={
                "Authorization": f"Bearer {self.config.auth_token}",
                "Content-Type": "application/json",
            },
            json={"requests": reqs},
            timeout=self.timeout,
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Turso HTTP {resp.status_code}: {resp.text[:300]}")

        payload = resp.json()
        results = payload.get("results", [])
        parsed: list[list[dict[str, Any]]] = []
        for idx, item in enumerate(results[: len(statements)]):
            if item.get("type") == "error":
                err = item.get("error", {})
                msg = err.get("message", str(err))
                raise RuntimeError(f"Erro SQL no Turso (stmt #{idx + 1}): {msg}")
            response_obj = item.get("response", {})
            result_obj = response_obj.get("result", {})
            cols = [c.get("name") for c in result_obj.get("cols", [])]
            rows_out: list[dict[str, Any]] = []
            for raw_row in result_obj.get("rows", []):
                row_dict = {cols[c_idx]: _decode_cell(cell) for c_idx, cell in enumerate(raw_row)}
                rows_out.append(row_dict)
            parsed.append(rows_out)
        return parsed

    def execute(self, sql: str, args: list[Any] | None = None) -> list[dict[str, Any]]:
        """Executa uma única instrução SQL no Turso."""
        res = self.execute_batch([(sql, args or [])])
        return res[0] if res else []

    def ensure_schema(self) -> None:
        """Aplica todas as instruções do `schema.sql` no banco remoto."""
        schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
        stmts = [(stmt, []) for stmt in _split_sql_statements(schema_sql)]
        if stmts:
            self.execute_batch(stmts)


def _table_columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()]


def push_to_turso(
    db_path: Path | str = DEFAULT_DB_PATH,
    config: TursoConfig | None = None,
) -> dict[str, int]:
    """Envia todas as tabelas de dados do usuário do SQLite local para o Turso."""
    cfg = config or get_turso_config()
    if cfg is None:
        raise RuntimeError("TURSO_DATABASE_URL e TURSO_AUTH_TOKEN não configurados.")

    local_path = init_db(db_path)
    client = TursoClient(cfg)
    client.ensure_schema()

    counts: dict[str, int] = {}
    statements: list[tuple[str, list[Any]]] = [("BEGIN", [])]

    for table in reversed(USER_TABLES):
        statements.append((f"DELETE FROM {table}", []))

    with sqlite3.connect(local_path) as conn:
        conn.row_factory = sqlite3.Row
        for table in USER_TABLES:
            cols = _table_columns(conn, table)
            rows = conn.execute(f"SELECT {', '.join(cols)} FROM {table}").fetchall()
            counts[table] = len(rows)
            if not rows:
                continue

            col_list = ", ".join(cols)
            row_placeholder = f"({', '.join('?' for _ in cols)})"
            max_rows_per_stmt = max(1, 450 // max(1, len(cols)))
            for start in range(0, len(rows), max_rows_per_stmt):
                chunk = rows[start : start + max_rows_per_stmt]
                placeholders = ", ".join(row_placeholder for _ in chunk)
                sql = f"INSERT INTO {table} ({col_list}) VALUES {placeholders}"
                flat_args: list[Any] = []
                for row in chunk:
                    flat_args.extend(row[c] for c in cols)
                statements.append((sql, flat_args))

    statements.append(("COMMIT", []))
    client.execute_batch(statements)
    return counts


def pull_from_turso(
    db_path: Path | str = DEFAULT_DB_PATH,
    config: TursoConfig | None = None,
) -> dict[str, int]:
    """Baixa as tabelas do usuário do Turso para o SQLite local sem apagar dados locais caso o remoto esteja vazio."""
    cfg = config or get_turso_config()
    if cfg is None:
        raise RuntimeError("TURSO_DATABASE_URL e TURSO_AUTH_TOKEN não configurados.")

    client = TursoClient(cfg)
    try:
        fetched = client.execute_batch([(f"SELECT * FROM {table}", []) for table in USER_TABLES])
    except RuntimeError as exc:
        if "no such table" in str(exc).lower():
            return {table: 0 for table in USER_TABLES}
        raise

    remote_data = dict(zip(USER_TABLES, fetched))
    total_remote_rows = sum(len(rows) for rows in remote_data.values())
    if total_remote_rows == 0:
        # Banco remoto ainda vazio: preserva dados locais existentes até o primeiro push.
        return {table: 0 for table in USER_TABLES}

    local_path = init_db(db_path)
    counts: dict[str, int] = {}

    with sqlite3.connect(local_path) as conn:
        conn.execute("PRAGMA foreign_keys = OFF;")
        conn.execute("BEGIN;")
        try:
            for table in reversed(USER_TABLES):
                conn.execute(f"DELETE FROM {table}")

            for table in USER_TABLES:
                rows = remote_data[table]
                counts[table] = len(rows)
                if not rows:
                    continue
                local_cols = _table_columns(conn, table)
                remote_cols = set(rows[0].keys())
                shared_cols = [c for c in local_cols if c in remote_cols]
                if not shared_cols:
                    continue
                placeholders = ", ".join("?" for _ in shared_cols)
                sql = f"INSERT INTO {table} ({', '.join(shared_cols)}) VALUES ({placeholders})"
                conn.executemany(sql, [[row.get(c) for c in shared_cols] for row in rows])

            conn.execute("COMMIT;")
        except Exception:
            conn.execute("ROLLBACK;")
            raise
        finally:
            conn.execute("PRAGMA foreign_keys = ON;")

    reset_init_cache(local_path)
    return counts
