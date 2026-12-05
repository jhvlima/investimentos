"""Gerenciamento de conexão e inicialização do banco SQLite."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
from typing import Iterator

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DB_PATH = Path(os.environ.get("CARTEIRA_DB_PATH", str(PROJECT_ROOT / "data" / "carteira.db")))
SCHEMA_PATH = Path(__file__).resolve().with_name("schema.sql")
_INITIALIZED_DBS: set[Path] = set()


def reset_init_cache(db_path: Path | str | None = None) -> None:
    """Limpa o cache em memória de bancos já inicializados."""
    if db_path is None:
        _INITIALIZED_DBS.clear()
    else:
        _INITIALIZED_DBS.discard(Path(db_path).resolve())


def init_db(db_path: Path | str = DEFAULT_DB_PATH) -> Path:
    """Garante que o diretório e todas as tabelas SQLite existam."""
    path = Path(db_path)
    resolved = path.resolve()
    if resolved in _INITIALIZED_DBS and path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    with sqlite3.connect(path) as conn:
        conn.executescript(schema_sql)
        # Migração leve para bancos existentes sem a coluna `corretora` em aportes_caixa
        cols = {row[1] for row in conn.execute("PRAGMA table_info(aportes_caixa)").fetchall()}
        if "corretora" not in cols:
            conn.execute("ALTER TABLE aportes_caixa ADD COLUMN corretora TEXT NOT NULL DEFAULT ''")
            conn.execute("UPDATE aportes_caixa SET corretora = 'Rico' WHERE classe = 'ACAO_BR' AND corretora = ''")
            conn.execute(
                "UPDATE aportes_caixa SET corretora = 'Inter / Avenue' WHERE classe = 'ACAO_EUA' AND corretora = ''"
            )
            conn.execute("UPDATE aportes_caixa SET corretora = 'BitBank' WHERE classe = 'CRIPTO' AND corretora = ''")
        conn.commit()
    _INITIALIZED_DBS.add(resolved)
    return path


@contextmanager
def get_connection(db_path: Path | str = DEFAULT_DB_PATH) -> Iterator[sqlite3.Connection]:
    """Abre conexão SQLite com foreign keys e Row factory ativados."""
    path = init_db(db_path)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def set_metadata(conn: sqlite3.Connection, chave: str, valor: str) -> None:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn.execute(
        """
        INSERT INTO metadados (chave, valor, atualizado_em)
        VALUES (?, ?, ?)
        ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor, atualizado_em = excluded.atualizado_em
        """,
        (chave, valor, now),
    )


def get_metadata(conn: sqlite3.Connection, chave: str) -> str | None:
    row = conn.execute("SELECT valor FROM metadados WHERE chave = ?", (chave,)).fetchone()
    return row["valor"] if row else None
