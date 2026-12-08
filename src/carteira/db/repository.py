"""Repositório de leitura e escrita tipada sobre o banco SQLite."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import sqlite3
from typing import Any

import pandas as pd

from .connection import DEFAULT_DB_PATH, get_connection, init_db


def make_hash(*parts: Any) -> str:
    """Gera hash determinístico SHA-256 curto para deduplicação idempotente."""
    payload = "|".join("" if p is None else str(p).strip() for p in parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


@dataclass
class PortfolioRepository:
    db_path: Path = DEFAULT_DB_PATH

    def __post_init__(self) -> None:
        self.db_path = Path(self.db_path)
        init_db(self.db_path)

    def _query_df(self, sql: str, params: tuple[Any, ...] = ()) -> pd.DataFrame:
        with get_connection(self.db_path) as conn:
            return pd.read_sql_query(sql, conn, params=params)

    # ---- Leitura de tabelas principais ----

    def get_ativos(self, classe: str | None = None) -> pd.DataFrame:
        if classe:
            return self._query_df(
                "SELECT * FROM ativos WHERE classe = ? ORDER BY ticker",
                (classe,),
            )
        return self._query_df("SELECT * FROM ativos ORDER BY classe, ticker")

    def get_operacoes(self, classe: str | None = None) -> pd.DataFrame:
        sql = """
            SELECT
                o.id, o.data, o.ativo_id, a.ticker, a.yahoo_ticker, a.nome, a.classe, a.setor,
                o.tipo, o.quantidade, o.preco_unitario, o.taxa, o.taxa_moeda, o.moeda,
                o.corretora, o.observacao, o.fonte
            FROM operacoes o
            JOIN ativos a ON a.id = o.ativo_id
        """
        params: tuple[Any, ...] = ()
        if classe:
            sql += " WHERE a.classe = ?"
            params = (classe,)
        sql += " ORDER BY o.data ASC, o.id ASC"
        df = self._query_df(sql, params)
        if not df.empty:
            df["data"] = pd.to_datetime(df["data"])
        return df

    def get_eventos_corporativos(self, classe: str | None = None) -> pd.DataFrame:
        sql = """
            SELECT
                e.id, e.data, e.ativo_id, a.ticker, a.classe,
                e.tipo, e.fator, e.quantidade_adicional, e.custo_unitario, e.observacao
            FROM eventos_corporativos e
            JOIN ativos a ON a.id = e.ativo_id
        """
        params: tuple[Any, ...] = ()
        if classe:
            sql += " WHERE a.classe = ?"
            params = (classe,)
        sql += " ORDER BY e.data ASC, e.id ASC"
        df = self._query_df(sql, params)
        if not df.empty:
            df["data"] = pd.to_datetime(df["data"])
        return df

    def get_proventos(self, classe: str | None = None) -> pd.DataFrame:
        sql = """
            SELECT
                p.id, p.data, p.ativo_id, a.ticker, a.nome, a.classe, a.setor,
                p.tipo, p.quantidade, p.preco_unitario, p.valor_total, p.moeda, p.fonte
            FROM proventos p
            JOIN ativos a ON a.id = p.ativo_id
        """
        params: tuple[Any, ...] = ()
        if classe:
            sql += " WHERE a.classe = ?"
            params = (classe,)
        sql += " ORDER BY p.data ASC, p.id ASC"
        df = self._query_df(sql, params)
        if not df.empty:
            df["data"] = pd.to_datetime(df["data"])
        return df

    def get_renda_fixa_titulos(self) -> pd.DataFrame:
        df = self._query_df("SELECT * FROM renda_fixa_titulos ORDER BY data_compra ASC, id ASC")
        if not df.empty:
            df["data_compra"] = pd.to_datetime(df["data_compra"])
            df["data_vencimento"] = pd.to_datetime(df["data_vencimento"], errors="coerce")
        return df

    def get_renda_fixa_resgates(self) -> pd.DataFrame:
        df = self._query_df("SELECT * FROM renda_fixa_resgates ORDER BY data_resgate ASC, id ASC")
        if not df.empty:
            df["data_resgate"] = pd.to_datetime(df["data_resgate"])
        return df

    def get_aportes_caixa(self, classe: str | None = None) -> pd.DataFrame:
        if classe:
            df = self._query_df(
                "SELECT * FROM aportes_caixa WHERE classe = ? ORDER BY data ASC, id ASC",
                (classe,),
            )
        else:
            df = self._query_df("SELECT * FROM aportes_caixa ORDER BY data ASC, id ASC")
        if not df.empty:
            df["data"] = pd.to_datetime(df["data"])
        return df

    def get_precos_mercado(self, yahoo_tickers: list[str] | None = None) -> pd.DataFrame:
        if yahoo_tickers:
            placeholders = ",".join("?" for _ in yahoo_tickers)
            df = self._query_df(
                f"SELECT * FROM precos_mercado WHERE yahoo_ticker IN ({placeholders}) ORDER BY data ASC",
                tuple(yahoo_tickers),
            )
        else:
            df = self._query_df("SELECT * FROM precos_mercado ORDER BY yahoo_ticker, data ASC")
        if not df.empty:
            df["data"] = pd.to_datetime(df["data"])
        return df

    def get_latest_prices(self) -> dict[str, dict[str, Any]]:
        sql = """
            SELECT p.yahoo_ticker, p.data, p.close, p.adj_close
            FROM precos_mercado p
            INNER JOIN (
                SELECT yahoo_ticker, MAX(data) AS max_data
                FROM precos_mercado
                WHERE close IS NOT NULL
                GROUP BY yahoo_ticker
            ) latest
            ON p.yahoo_ticker = latest.yahoo_ticker AND p.data = latest.max_data
        """
        df = self._query_df(sql)
        result: dict[str, dict[str, Any]] = {}
        for row in df.itertuples(index=False):
            result[row.yahoo_ticker] = {
                "data": row.data,
                "close": float(row.close),
                "adj_close": float(row.adj_close) if pd.notna(row.adj_close) else float(row.close),
            }
        return result

    def get_indices_bcb(self, serie: int | None = None) -> pd.DataFrame:
        if serie is not None:
            df = self._query_df(
                "SELECT * FROM indices_bcb WHERE serie = ? ORDER BY data ASC",
                (serie,),
            )
        else:
            df = self._query_df("SELECT * FROM indices_bcb ORDER BY serie, data ASC")
        if not df.empty:
            df["data"] = pd.to_datetime(df["data"])
        return df

    def get_metadados(self) -> dict[str, str]:
        df = self._query_df("SELECT chave, valor FROM metadados")
        return dict(zip(df["chave"], df["valor"])) if not df.empty else {}

    # ---- Escrita / Upsert ----

    def upsert_ativo(
        self,
        ticker: str,
        yahoo_ticker: str,
        nome: str,
        classe: str,
        setor: str = "Outros",
        moeda: str = "BRL",
        besst: bool = False,
        meta_pct: float = 0.0,
        ativo: bool = True,
        conn: sqlite3.Connection | None = None,
    ) -> int:
        def _run(c: sqlite3.Connection) -> int:
            c.execute(
                """
                INSERT INTO ativos (ticker, yahoo_ticker, nome, classe, setor, moeda, besst, meta_pct, ativo)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(ticker) DO UPDATE SET
                    yahoo_ticker = excluded.yahoo_ticker,
                    nome = excluded.nome,
                    classe = excluded.classe,
                    setor = CASE WHEN excluded.setor <> 'Outros' THEN excluded.setor ELSE ativos.setor END,
                    moeda = excluded.moeda,
                    besst = CASE WHEN excluded.besst = 1 THEN 1 ELSE ativos.besst END,
                    meta_pct = CASE WHEN excluded.meta_pct > 0 THEN excluded.meta_pct ELSE ativos.meta_pct END,
                    ativo = excluded.ativo
                """,
                (
                    ticker.strip().upper(),
                    yahoo_ticker.strip(),
                    nome.strip(),
                    classe,
                    setor.strip() or "Outros",
                    moeda,
                    1 if besst else 0,
                    float(meta_pct),
                    1 if ativo else 0,
                ),
            )
            row = c.execute(
                "SELECT id FROM ativos WHERE ticker = ?",
                (ticker.strip().upper(),),
            ).fetchone()
            return int(row["id"])

        if conn is not None:
            return _run(conn)
        with get_connection(self.db_path) as c:
            return _run(c)

    def insert_operacao(
        self,
        data: str,
        ativo_id: int,
        tipo: str,
        quantidade: float,
        preco_unitario: float,
        taxa: float = 0.0,
        taxa_moeda: str = "BRL",
        moeda: str = "BRL",
        corretora: str = "",
        observacao: str = "",
        fonte: str = "manual",
        hash_dedup: str | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> bool:
        h = hash_dedup or make_hash(
            "op", data, ativo_id, tipo, f"{quantidade:.8f}", f"{preco_unitario:.8f}", f"{taxa:.8f}", observacao
        )

        def _run(c: sqlite3.Connection) -> bool:
            cur = c.execute(
                """
                INSERT OR IGNORE INTO operacoes
                (data, ativo_id, tipo, quantidade, preco_unitario, taxa, taxa_moeda, moeda, corretora, observacao, fonte, hash_dedup)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data,
                    ativo_id,
                    tipo,
                    float(quantidade),
                    float(preco_unitario),
                    float(taxa),
                    taxa_moeda,
                    moeda,
                    corretora.strip(),
                    observacao.strip(),
                    fonte,
                    h,
                ),
            )
            return cur.rowcount > 0

        if conn is not None:
            return _run(conn)
        with get_connection(self.db_path) as c:
            return _run(c)

    def insert_evento_corporativo(
        self,
        data: str,
        ativo_id: int,
        tipo: str,
        fator: float = 1.0,
        quantidade_adicional: float = 0.0,
        custo_unitario: float = 0.0,
        observacao: str = "",
        hash_dedup: str | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> bool:
        h = hash_dedup or make_hash(
            "ev", data, ativo_id, tipo, f"{fator:.6f}", f"{quantidade_adicional:.6f}", observacao
        )

        def _run(c: sqlite3.Connection) -> bool:
            cur = c.execute(
                """
                INSERT OR IGNORE INTO eventos_corporativos
                (data, ativo_id, tipo, fator, quantidade_adicional, custo_unitario, observacao, hash_dedup)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data,
                    ativo_id,
                    tipo,
                    float(fator),
                    float(quantidade_adicional),
                    float(custo_unitario),
                    observacao.strip(),
                    h,
                ),
            )
            return cur.rowcount > 0

        if conn is not None:
            return _run(conn)
        with get_connection(self.db_path) as c:
            return _run(c)

    def insert_provento(
        self,
        data: str,
        ativo_id: int,
        tipo: str,
        quantidade: float,
        preco_unitario: float,
        valor_total: float,
        moeda: str = "BRL",
        fonte: str = "manual",
        hash_dedup: str | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> bool:
        h = hash_dedup or make_hash(
            "prov", data, ativo_id, tipo, f"{quantidade:.6f}", f"{valor_total:.4f}", moeda
        )

        def _run(c: sqlite3.Connection) -> bool:
            cur = c.execute(
                """
                INSERT OR IGNORE INTO proventos
                (data, ativo_id, tipo, quantidade, preco_unitario, valor_total, moeda, fonte, hash_dedup)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data,
                    ativo_id,
                    tipo,
                    float(quantidade),
                    float(preco_unitario),
                    float(valor_total),
                    moeda,
                    fonte,
                    h,
                ),
            )
            return cur.rowcount > 0

        if conn is not None:
            return _run(conn)
        with get_connection(self.db_path) as c:
            return _run(c)

    def insert_renda_fixa_titulo(
        self,
        data_compra: str,
        emissor: str,
        produto: str,
        tipo_indexador: str,
        taxa_contratada: float,
        quantidade: float,
        preco_unitario: float,
        valor_aplicado: float,
        data_vencimento: str | None = None,
        isento_ir: bool = False,
        observacao: str = "",
        hash_dedup: str | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> int:
        h = hash_dedup or make_hash(
            "rf",
            data_compra,
            emissor,
            produto,
            tipo_indexador,
            f"{taxa_contratada:.6f}",
            f"{valor_aplicado:.6f}",
            data_vencimento or "",
        )

        def _run(c: sqlite3.Connection) -> int:
            c.execute(
                """
                INSERT OR IGNORE INTO renda_fixa_titulos
                (data_compra, emissor, produto, tipo_indexador, taxa_contratada, quantidade, preco_unitario, valor_aplicado, data_vencimento, isento_ir, observacao, hash_dedup)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data_compra,
                    emissor.strip(),
                    produto.strip(),
                    tipo_indexador,
                    float(taxa_contratada),
                    float(quantidade),
                    float(preco_unitario),
                    float(valor_aplicado),
                    data_vencimento,
                    1 if isento_ir else 0,
                    observacao.strip(),
                    h,
                ),
            )
            row = c.execute("SELECT id FROM renda_fixa_titulos WHERE hash_dedup = ?", (h,)).fetchone()
            return int(row["id"])

        if conn is not None:
            return _run(conn)
        with get_connection(self.db_path) as c:
            return _run(c)

    def insert_renda_fixa_resgate(
        self,
        titulo_id: int,
        data_resgate: str,
        valor_bruto: float,
        taxas: float,
        valor_liquido: float,
        observacao: str = "",
        hash_dedup: str | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> bool:
        h = hash_dedup or make_hash("rf_resg", titulo_id, data_resgate, f"{valor_liquido:.4f}")

        def _run(c: sqlite3.Connection) -> bool:
            cur = c.execute(
                """
                INSERT OR IGNORE INTO renda_fixa_resgates
                (titulo_id, data_resgate, valor_bruto, taxas, valor_liquido, observacao, hash_dedup)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    titulo_id,
                    data_resgate,
                    float(valor_bruto),
                    float(taxas),
                    float(valor_liquido),
                    observacao.strip(),
                    h,
                ),
            )
            return cur.rowcount > 0

        if conn is not None:
            return _run(conn)
        with get_connection(self.db_path) as c:
            return _run(c)

    def insert_aporte_caixa(
        self,
        data: str,
        classe: str,
        valor_brl: float,
        corretora: str = "",
        valor_usd: float | None = None,
        cambio_vet: float | None = None,
        taxas_brl: float = 0.0,
        observacao: str = "",
        hash_dedup: str | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> bool:
        corr = corretora.strip() or {
            "ACAO_BR": "Rico",
            "ACAO_EUA": "Inter / Avenue",
            "CRIPTO": "BitBank",
            "RENDA_FIXA": "Rico / Inter",
        }.get(classe, "")
        h = hash_dedup or make_hash(
            "ap", data, classe, corr, f"{valor_brl:.4f}", valor_usd or "", observacao
        )

        def _run(c: sqlite3.Connection) -> bool:
            cur = c.execute(
                """
                INSERT OR IGNORE INTO aportes_caixa
                (data, classe, corretora, valor_brl, valor_usd, cambio_vet, taxas_brl, observacao, hash_dedup)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data,
                    classe,
                    corr,
                    float(valor_brl),
                    None if valor_usd is None else float(valor_usd),
                    None if cambio_vet is None else float(cambio_vet),
                    float(taxas_brl),
                    observacao.strip(),
                    h,
                ),
            )
            return cur.rowcount > 0

        if conn is not None:
            return _run(conn)
        with get_connection(self.db_path) as c:
            return _run(c)

    def delete_aporte_caixa(self, aporte_id: int) -> bool:
        with get_connection(self.db_path) as conn:
            cur = conn.execute("DELETE FROM aportes_caixa WHERE id = ?", (int(aporte_id),))
            return cur.rowcount > 0

    def set_saldo_conta(self, chave: str, valor: float) -> None:
        from .connection import set_metadata

        with get_connection(self.db_path) as conn:
            set_metadata(conn, chave, f"{float(valor):.2f}")

    def set_metadado(self, chave: str, valor: str) -> None:
        from .connection import set_metadata

        with get_connection(self.db_path) as conn:
            set_metadata(conn, chave, str(valor))

    # ---- Controle Financeiro Pessoal ----

    def get_orcamento_metas(self, ano: int | None = None) -> pd.DataFrame:
        if ano is not None:
            return self._query_df(
                "SELECT * FROM orcamento_metas WHERE ano = ? ORDER BY percentual DESC, categoria",
                (int(ano),),
            )
        return self._query_df("SELECT * FROM orcamento_metas ORDER BY ano DESC, percentual DESC, categoria")

    def get_orcamento_mensal(self, ano: int | None = None) -> pd.DataFrame:
        if ano is not None:
            return self._query_df(
                "SELECT * FROM orcamento_mensal WHERE ano = ? ORDER BY mes ASC",
                (int(ano),),
            )
        return self._query_df("SELECT * FROM orcamento_mensal ORDER BY ano DESC, mes ASC")

    def get_gastos_mensais(self, ano: int | None = None) -> pd.DataFrame:
        if ano is not None:
            return self._query_df(
                "SELECT * FROM gastos_mensais WHERE ano = ? ORDER BY mes ASC, categoria ASC",
                (int(ano),),
            )
        return self._query_df("SELECT * FROM gastos_mensais ORDER BY ano DESC, mes ASC, categoria ASC")

    def get_controle_resumo_mensal(self, ano: int | None = None) -> pd.DataFrame:
        if ano is not None:
            return self._query_df(
                "SELECT * FROM controle_resumo_mensal WHERE ano = ? ORDER BY mes ASC",
                (int(ano),),
            )
        return self._query_df("SELECT * FROM controle_resumo_mensal ORDER BY ano ASC, mes ASC")

    def upsert_orcamento_meta(
        self,
        ano: int,
        categoria: str,
        percentual: float,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        def _run(c: sqlite3.Connection) -> None:
            c.execute(
                """
                INSERT INTO orcamento_metas (ano, categoria, percentual)
                VALUES (?, ?, ?)
                ON CONFLICT(ano, categoria) DO UPDATE SET percentual = excluded.percentual
                """,
                (int(ano), categoria.strip(), float(percentual)),
            )

        if conn is not None:
            _run(conn)
            return
        with get_connection(self.db_path) as c:
            _run(c)

    def upsert_orcamento_mensal(
        self,
        ano: int,
        mes: int,
        renda_planejada: float | None = None,
        renda_real: float | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        def _run(c: sqlite3.Connection) -> None:
            row = c.execute(
                "SELECT renda_planejada, renda_real FROM orcamento_mensal WHERE ano = ? AND mes = ?",
                (int(ano), int(mes)),
            ).fetchone()
            rp = float(renda_planejada) if renda_planejada is not None else (float(row["renda_planejada"]) if row else 0.0)
            rr = float(renda_real) if renda_real is not None else (float(row["renda_real"]) if row else 0.0)
            c.execute(
                """
                INSERT INTO orcamento_mensal (ano, mes, renda_planejada, renda_real)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(ano, mes) DO UPDATE SET
                    renda_planejada = excluded.renda_planejada,
                    renda_real = excluded.renda_real
                """,
                (int(ano), int(mes), rp, rr),
            )

        if conn is not None:
            _run(conn)
            return
        with get_connection(self.db_path) as c:
            _run(c)

    def upsert_gasto_mensal(
        self,
        ano: int,
        mes: int,
        categoria: str,
        valor: float,
        observacao: str = "",
        fonte: str = "manual",
        conn: sqlite3.Connection | None = None,
    ) -> None:
        def _run(c: sqlite3.Connection) -> None:
            c.execute(
                """
                INSERT INTO gastos_mensais (ano, mes, categoria, valor, observacao, fonte)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(ano, mes, categoria) DO UPDATE SET
                    valor = excluded.valor,
                    observacao = CASE WHEN excluded.observacao <> '' THEN excluded.observacao ELSE gastos_mensais.observacao END,
                    fonte = excluded.fonte
                """,
                (int(ano), int(mes), categoria.strip(), float(valor), observacao.strip(), fonte),
            )

        if conn is not None:
            _run(conn)
            return
        with get_connection(self.db_path) as c:
            _run(c)

    def upsert_controle_resumo_mensal(
        self,
        ano: int,
        mes: int,
        total_recebido: float,
        compras: str,
        total_gasto: float,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        def _run(c: sqlite3.Connection) -> None:
            c.execute(
                """
                INSERT INTO controle_resumo_mensal (ano, mes, total_recebido, compras, total_gasto)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(ano, mes) DO UPDATE SET
                    total_recebido = excluded.total_recebido,
                    compras = excluded.compras,
                    total_gasto = excluded.total_gasto
                """,
                (int(ano), int(mes), float(total_recebido), compras.strip(), float(total_gasto)),
            )

        if conn is not None:
            _run(conn)
            return
        with get_connection(self.db_path) as c:
            _run(c)

    def upsert_nota_mensal(
        self,
        ano: int,
        mes: int,
        compras: str,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        """Atualiza apenas a nota textual mensal (compras/eventos) sem sobrescrever valores numéricos."""
        def _run(c: sqlite3.Connection) -> None:
            c.execute(
                """
                INSERT INTO controle_resumo_mensal (ano, mes, total_recebido, compras, total_gasto)
                VALUES (?, ?, 0.0, ?, 0.0)
                ON CONFLICT(ano, mes) DO UPDATE SET compras = excluded.compras
                """,
                (int(ano), int(mes), str(compras or "").strip()),
            )

        if conn is not None:
            _run(conn)
            return
        with get_connection(self.db_path) as c:
            _run(c)

    def clear_gastos_observacao_mes(
        self,
        ano: int,
        mes: int,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        """Limpa as observações dos gastos de um mês específico."""
        def _run(c: sqlite3.Connection) -> None:
            c.execute(
                "UPDATE gastos_mensais SET observacao = '' WHERE ano = ? AND mes = ?",
                (int(ano), int(mes)),
            )

        if conn is not None:
            _run(conn)
            return
        with get_connection(self.db_path) as c:
            _run(c)

    def upsert_precos_mercado(self, df: pd.DataFrame) -> int:
        if df.empty:
            return 0
        rows = [
            (
                str(r.yahoo_ticker),
                str(r.data),
                None if pd.isna(r.open) else float(r.open),
                None if pd.isna(r.high) else float(r.high),
                None if pd.isna(r.low) else float(r.low),
                None if pd.isna(r.close) else float(r.close),
                None if pd.isna(r.adj_close) else float(r.adj_close),
                None if pd.isna(r.volume) else float(r.volume),
                0.0 if pd.isna(r.dividends) else float(r.dividends),
                0.0 if pd.isna(r.stock_splits) else float(r.stock_splits),
            )
            for r in df.itertuples(index=False)
        ]
        with get_connection(self.db_path) as conn:
            conn.executemany(
                """
                INSERT INTO precos_mercado
                (yahoo_ticker, data, open, high, low, close, adj_close, volume, dividends, stock_splits)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(yahoo_ticker, data) DO UPDATE SET
                    open = excluded.open,
                    high = excluded.high,
                    low = excluded.low,
                    close = excluded.close,
                    adj_close = excluded.adj_close,
                    volume = excluded.volume,
                    dividends = excluded.dividends,
                    stock_splits = excluded.stock_splits
                """,
                rows,
            )
        return len(rows)

    def upsert_indices_bcb(self, serie: int, df: pd.DataFrame) -> int:
        if df.empty:
            return 0
        rows = [(int(serie), str(r.data), float(r.valor)) for r in df.itertuples(index=False)]
        with get_connection(self.db_path) as conn:
            conn.executemany(
                """
                INSERT INTO indices_bcb (serie, data, valor)
                VALUES (?, ?, ?)
                ON CONFLICT(serie, data) DO UPDATE SET valor = excluded.valor
                """,
                rows,
            )
        return len(rows)
