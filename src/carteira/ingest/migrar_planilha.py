"""Migração completa da planilha 'Carteira de Investimentos' para SQLite."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import openpyxl

from carteira.db.connection import get_connection, set_metadata
from carteira.db.repository import PortfolioRepository, make_hash
from carteira.ingest.normalizacao import (
    classificar_tipo_provento,
    normalizar_data,
    normalizar_nome_empresa,
    normalizar_numero,
    normalizar_setor,
    normalizar_texto,
    normalizar_ticker,
    parse_indexador_rf,
)

SETORES_INTER: dict[str, str] = {
    "TTWO": "Tecnologia / Games",
    "SCHD": "ETF Internacional",
}


@dataclass
class MigrationSummary:
    arquivo_origem: str
    ativos: int = 0
    operacoes_b3: int = 0
    operacoes_eua: int = 0
    operacoes_cripto: int = 0
    eventos_corporativos: int = 0
    proventos: int = 0
    renda_fixa_titulos: int = 0
    renda_fixa_resgates: int = 0
    aportes_caixa: int = 0
    snapshot_planilha: dict[str, Any] = field(default_factory=dict)


def _cell(ws: Any, row: int, col: int) -> Any:
    return ws.cell(row, col).value


def _read_barsi_besst(wb: openpyxl.Workbook) -> dict[str, bool]:
    if "Barsi" not in wb.sheetnames:
        return {}
    ws = wb["Barsi"]
    flags: dict[str, bool] = {}
    for r in range(3, ws.max_row + 1):
        ticker = normalizar_ticker(_cell(ws, r, 2))
        if not ticker:
            continue
        val = _cell(ws, r, 3)
        flags[ticker] = bool(val) if isinstance(val, bool) else normalizar_texto(val) in {"true", "sim", "1"}
    return flags


def _read_metas(wb: openpyxl.Workbook) -> dict[str, float]:
    if "Score de avaliação" not in wb.sheetnames:
        return {}
    ws = wb["Score de avaliação"]
    metas: dict[str, float] = {}
    for r in range(3, ws.max_row + 1):
        ticker = normalizar_ticker(_cell(ws, r, 2))
        meta = normalizar_numero(_cell(ws, r, 4))
        if ticker and meta is not None:
            metas[ticker] = meta
    return metas


def _read_snapshot_planilha(wb: openpyxl.Workbook) -> dict[str, Any]:
    """Captura valores reportados na planilha para o relatório de conciliação."""
    snap: dict[str, Any] = {}
    if "Dados Consolidados" in wb.sheetnames:
        ws = wb["Dados Consolidados"]
        snap["acoes_br_valor"] = normalizar_numero(_cell(ws, 3, 16), 0.0)
        snap["renda_fixa_valor"] = normalizar_numero(_cell(ws, 4, 16), 0.0)
        snap["cripto_valor"] = normalizar_numero(_cell(ws, 5, 16), 0.0)
        snap["acoes_eua_valor"] = normalizar_numero(_cell(ws, 6, 16), 0.0)
        snap["total_reportado_planilha"] = normalizar_numero(_cell(ws, 7, 16), 0.0)
    if "Custódia-Ações" in wb.sheetnames:
        ws = wb["Custódia-Ações"]
        snap["b3_valor_gasto_planilha"] = normalizar_numero(_cell(ws, 2, 17), 0.0)
        snap["b3_lucro_carteira_planilha"] = normalizar_numero(_cell(ws, 10, 17), 0.0)
        snap["b3_renda_passiva_planilha"] = normalizar_numero(_cell(ws, 8, 17), 0.0)
        snap["b3_saldo_conta"] = normalizar_numero(_cell(ws, 5, 17), 0.0)
    return snap


def migrar_planilha_drive(
    xlsx_path: Path | str,
    repo: PortfolioRepository,
) -> MigrationSummary:
    """Migra todos os dados da planilha Carteira de Investimentos (.xlsx) para o SQLite."""
    path = Path(xlsx_path)
    wb = openpyxl.load_workbook(path, data_only=True)
    summary = MigrationSummary(arquivo_origem=str(path))
    summary.snapshot_planilha = _read_snapshot_planilha(wb)

    besst_map = _read_barsi_besst(wb)
    meta_map = _read_metas(wb)

    with get_connection(repo.db_path) as conn:
        ticker_to_id: dict[str, int] = {}

        # 1. Ativos B3 a partir de Apoio
        if "Apoio" in wb.sheetnames:
            ws = wb["Apoio"]
            for r in range(1, ws.max_row + 1):
                raw_ticker = _cell(ws, r, 1)
                ticker = normalizar_ticker(raw_ticker)
                if not ticker or str(raw_ticker or "").strip().upper() in {"VIIA3", "VVAR3"}:
                    continue
                nome = normalizar_nome_empresa(_cell(ws, r, 2), fallback=ticker)
                setor = normalizar_setor(_cell(ws, r, 3))
                ativo_id = repo.upsert_ativo(
                    ticker=ticker,
                    yahoo_ticker=f"{ticker}.SA",
                    nome=nome,
                    classe="ACAO_BR",
                    setor=setor,
                    moeda="BRL",
                    besst=besst_map.get(ticker, False),
                    meta_pct=meta_map.get(ticker, 0.0),
                    conn=conn,
                )
                ticker_to_id[ticker] = ativo_id
                summary.ativos += 1

        # 2. Compras-Ações (B3) + bonificações (preco_unitario == 0)
        if "Compras-Ações" in wb.sheetnames:
            ws = wb["Compras-Ações"]
            for r in range(2, ws.max_row + 1):
                data_iso = normalizar_data(_cell(ws, r, 1))
                ticker = normalizar_ticker(_cell(ws, r, 3))
                preco = normalizar_numero(_cell(ws, r, 4))
                qtd = normalizar_numero(_cell(ws, r, 5))
                taxa = normalizar_numero(_cell(ws, r, 6), default=0.0) or 0.0
                if not data_iso or not ticker or qtd is None:
                    continue
                if ticker not in ticker_to_id:
                    nome = normalizar_nome_empresa(_cell(ws, r, 2), fallback=ticker)
                    ticker_to_id[ticker] = repo.upsert_ativo(
                        ticker=ticker,
                        yahoo_ticker=f"{ticker}.SA",
                        nome=nome,
                        classe="ACAO_BR",
                        moeda="BRL",
                        besst=besst_map.get(ticker, False),
                        conn=conn,
                    )
                    summary.ativos += 1
                if qtd <= 0:
                    # Watchlist (ex.: ISAE4 com quantidade 0) - ativo cadastrado sem operação inválida
                    continue
                if preco is not None and preco == 0.0:
                    ok = repo.insert_evento_corporativo(
                        data=data_iso,
                        ativo_id=ticker_to_id[ticker],
                        tipo="BONIFICACAO",
                        fator=1.0,
                        quantidade_adicional=qtd,
                        custo_unitario=0.0,
                        observacao="Bonificação migrada de Compras-Ações",
                        hash_dedup=make_hash("ev_bonif", data_iso, ticker, f"{qtd:.4f}"),
                        conn=conn,
                    )
                    if ok:
                        summary.eventos_corporativos += 1
                    continue
                if preco is None:
                    continue
                ok = repo.insert_operacao(
                    data=data_iso,
                    ativo_id=ticker_to_id[ticker],
                    tipo="COMPRA",
                    quantidade=qtd,
                    preco_unitario=preco,
                    taxa=taxa,
                    taxa_moeda="BRL",
                    moeda="BRL",
                    corretora="Rico/XP",
                    fonte="migracao_planilha",
                    hash_dedup=make_hash("op_b3_c", r, data_iso, ticker, f"{qtd:.6f}", f"{preco:.6f}"),
                    conn=conn,
                )
                if ok:
                    summary.operacoes_b3 += 1

        # 3. Evento de Grupamento da BHIA3 (detectado em Movimentação-Ações / Compras-Ações)
        if "BHIA3" in ticker_to_id:
            data_grup = "2023-12-18"
            if "Movimentação-Ações" in wb.sheetnames:
                ws_mv = wb["Movimentação-Ações"]
                for r in range(2, ws_mv.max_row + 1):
                    if (
                        normalizar_texto(_cell(ws_mv, r, 3)) == "grupamento"
                        and normalizar_ticker(_cell(ws_mv, r, 4)) == "BHIA3"
                    ):
                        d = normalizar_data(_cell(ws_mv, r, 2))
                        if d:
                            data_grup = d
                            break
            # Antes do grupamento havia 20 ações (5 + 1 + 14) que viraram 1 ação na B3 (grupamento 25:1 com arredondamento para 1)
            ok = repo.insert_evento_corporativo(
                data=data_grup,
                ativo_id=ticker_to_id["BHIA3"],
                tipo="GRUPAMENTO",
                fator=20.0,
                quantidade_adicional=0.0,
                custo_unitario=0.0,
                observacao="Grupamento BHIA3 (20 -> 1 ação na custódia B3)",
                hash_dedup=make_hash("ev_grup", data_grup, "BHIA3", "20.0"),
                conn=conn,
            )
            if ok:
                summary.eventos_corporativos += 1

        # 4. Vendas-Ações (B3)
        if "Vendas-Ações" in wb.sheetnames:
            ws = wb["Vendas-Ações"]
            for r in range(2, ws.max_row + 1):
                data_iso = normalizar_data(_cell(ws, r, 1))
                ticker = normalizar_ticker(_cell(ws, r, 3))
                preco_venda = normalizar_numero(_cell(ws, r, 5))
                qtd = normalizar_numero(_cell(ws, r, 6))
                taxa = normalizar_numero(_cell(ws, r, 8), default=0.0) or 0.0
                if not data_iso or not ticker or preco_venda is None or qtd is None or qtd <= 0:
                    continue
                if ticker not in ticker_to_id:
                    nome = normalizar_nome_empresa(_cell(ws, r, 2), fallback=ticker)
                    ticker_to_id[ticker] = repo.upsert_ativo(
                        ticker=ticker,
                        yahoo_ticker=f"{ticker}.SA",
                        nome=nome,
                        classe="ACAO_BR",
                        moeda="BRL",
                        conn=conn,
                    )
                    summary.ativos += 1
                ok = repo.insert_operacao(
                    data=data_iso,
                    ativo_id=ticker_to_id[ticker],
                    tipo="VENDA",
                    quantidade=qtd,
                    preco_unitario=preco_venda,
                    taxa=taxa,
                    taxa_moeda="BRL",
                    moeda="BRL",
                    corretora="Rico/XP",
                    fonte="migracao_planilha",
                    hash_dedup=make_hash("op_b3_v", r, data_iso, ticker, f"{qtd:.6f}", f"{preco_venda:.6f}"),
                    conn=conn,
                )
                if ok:
                    summary.operacoes_b3 += 1

        # 5. Proventos (Renda Passiva-Ações) - usa o mesmo hash_dedup do importador B3!
        if "Renda Passiva-Ações" in wb.sheetnames:
            ws = wb["Renda Passiva-Ações"]
            for r in range(2, ws.max_row + 1):
                entrada = normalizar_texto(_cell(ws, r, 1))
                if entrada == "debito":
                    continue
                data_iso = normalizar_data(_cell(ws, r, 2))
                tipo_prov = classificar_tipo_provento(_cell(ws, r, 3))
                ticker = normalizar_ticker(_cell(ws, r, 4))
                qtd = normalizar_numero(_cell(ws, r, 5), default=0.0) or 0.0
                preco_unit = normalizar_numero(_cell(ws, r, 6), default=0.0) or 0.0
                valor_total = normalizar_numero(_cell(ws, r, 7))
                if not data_iso or not tipo_prov or not ticker or valor_total is None or valor_total <= 0:
                    continue
                if ticker not in ticker_to_id:
                    ticker_to_id[ticker] = repo.upsert_ativo(
                        ticker=ticker,
                        yahoo_ticker=f"{ticker}.SA",
                        nome=normalizar_nome_empresa(ticker, fallback=ticker),
                        classe="ACAO_BR",
                        moeda="BRL",
                        conn=conn,
                    )
                    summary.ativos += 1
                ok = repo.insert_provento(
                    data=data_iso,
                    ativo_id=ticker_to_id[ticker],
                    tipo=tipo_prov,
                    quantidade=qtd,
                    preco_unitario=preco_unit,
                    valor_total=valor_total,
                    moeda="BRL",
                    fonte="migracao_planilha",
                    hash_dedup=make_hash("prov_b3", data_iso, ticker, tipo_prov, f"{valor_total:.4f}"),
                    conn=conn,
                )
                if ok:
                    summary.proventos += 1

        # 6. Aportes B3 e saldo em conta (Custódia-Ações)
        if "Custódia-Ações" in wb.sheetnames:
            ws = wb["Custódia-Ações"]
            saldo_conta = normalizar_numero(_cell(ws, 5, 17), default=0.0) or 0.0
            set_metadata(conn, "saldo_conta_b3", f"{saldo_conta:.2f}")
            for r in range(18, 35):
                data_iso = normalizar_data(_cell(ws, r, 16))
                valor = normalizar_numero(_cell(ws, r, 17))
                if data_iso and valor is not None and valor > 0:
                    ok = repo.insert_aporte_caixa(
                        data=data_iso,
                        classe="ACAO_BR",
                        corretora="Rico",
                        valor_brl=valor,
                        observacao="Aporte B3 migrado da planilha",
                        hash_dedup=make_hash("ap_b3", data_iso, f"{valor:.2f}"),
                        conn=conn,
                    )
                    if ok:
                        summary.aportes_caixa += 1

        # 7. Ações Internacionais (Compras-Ações Inter.)
        if "Compras-Ações Inter." in wb.sheetnames:
            ws = wb["Compras-Ações Inter."]
            # 7a. Remessas de câmbio (colunas K..P, linhas 2..7)
            for r in range(2, 8):
                data_iso = normalizar_data(_cell(ws, r, 11))
                val_usd = normalizar_numero(_cell(ws, r, 12))
                val_brl = normalizar_numero(_cell(ws, r, 13))
                vet = normalizar_numero(_cell(ws, r, 14))
                taxas_brl = normalizar_numero(_cell(ws, r, 16), default=0.0) or 0.0
                if data_iso and val_usd and val_brl:
                    vet_calc = vet if vet else (val_brl + taxas_brl) / val_usd
                    ok = repo.insert_aporte_caixa(
                        data=data_iso,
                        classe="ACAO_EUA",
                        valor_brl=val_brl + taxas_brl,
                        valor_usd=val_usd,
                        cambio_vet=vet_calc,
                        taxas_brl=taxas_brl,
                        observacao="Remessa USD migrada da planilha",
                        hash_dedup=make_hash("ap_eua", data_iso, f"{val_usd:.4f}", f"{val_brl:.2f}"),
                        conn=conn,
                    )
                    if ok:
                        summary.aportes_caixa += 1

            # 7b. Compras EUA (colunas J..O, linhas 9..max_row)
            for r in range(9, ws.max_row + 1):
                data_iso = normalizar_data(_cell(ws, r, 10))
                nome_raw = _cell(ws, r, 11)
                ticker = normalizar_ticker(_cell(ws, r, 12))
                preco_usd = normalizar_numero(_cell(ws, r, 13))
                qtd = normalizar_numero(_cell(ws, r, 14))
                if not data_iso or not ticker or preco_usd is None or qtd is None or qtd <= 0:
                    continue
                if ticker not in ticker_to_id:
                    ticker_to_id[ticker] = repo.upsert_ativo(
                        ticker=ticker,
                        yahoo_ticker=ticker,
                        nome=normalizar_nome_empresa(nome_raw, fallback=ticker),
                        classe="ACAO_EUA",
                        setor=SETORES_INTER.get(ticker, "Internacional"),
                        moeda="USD",
                        conn=conn,
                    )
                    summary.ativos += 1
                ok = repo.insert_operacao(
                    data=data_iso,
                    ativo_id=ticker_to_id[ticker],
                    tipo="COMPRA",
                    quantidade=qtd,
                    preco_unitario=preco_usd,
                    taxa=0.0,
                    taxa_moeda="USD",
                    moeda="USD",
                    corretora="Inter/Avenue",
                    fonte="migracao_planilha",
                    hash_dedup=make_hash("op_eua", r, data_iso, ticker, f"{qtd:.8f}", f"{preco_usd:.6f}"),
                    conn=conn,
                )
                if ok:
                    summary.operacoes_eua += 1

        # 8. Renda Fixa
        if "Renda Fixa" in wb.sheetnames:
            ws = wb["Renda Fixa"]
            for r in range(3, ws.max_row + 1):
                data_compra = normalizar_data(_cell(ws, r, 4))
                emissor = str(_cell(ws, r, 5) or "").strip()
                produto = str(_cell(ws, r, 6) or "").strip()
                preco_unit = normalizar_numero(_cell(ws, r, 7))
                qtd = normalizar_numero(_cell(ws, r, 9), default=1.0) or 1.0
                valor_aplicado = normalizar_numero(_cell(ws, r, 10))
                data_venc = normalizar_data(_cell(ws, r, 12))
                obs = str(_cell(ws, r, 13) or "").strip()

                if not data_compra or not produto or valor_aplicado is None or valor_aplicado <= 0:
                    continue

                tipo_idx, taxa_contr = parse_indexador_rf(produto)
                isento = any(k in normalizar_texto(produto) for k in ("lci", "lca", "cri", "cra", "debenture incentivada"))
                titulo_id = repo.insert_renda_fixa_titulo(
                    data_compra=data_compra,
                    emissor=emissor or "Emissor",
                    produto=produto,
                    tipo_indexador=tipo_idx,
                    taxa_contratada=taxa_contr,
                    quantidade=qtd,
                    preco_unitario=preco_unit if preco_unit is not None else valor_aplicado / qtd,
                    valor_aplicado=valor_aplicado,
                    data_vencimento=data_venc,
                    isento_ir=isento,
                    observacao=obs,
                    hash_dedup=make_hash("rf_t", r, data_compra, emissor, produto, f"{valor_aplicado:.4f}"),
                    conn=conn,
                )
                summary.renda_fixa_titulos += 1

                # Resgate associado na mesma linha (colunas O..S)
                data_resg = normalizar_data(_cell(ws, r, 15))
                val_bruto = normalizar_numero(_cell(ws, r, 16))
                taxas_rf = normalizar_numero(_cell(ws, r, 17), default=0.0) or 0.0
                val_liq = normalizar_numero(_cell(ws, r, 18))
                obs_resg = str(_cell(ws, r, 19) or "").strip()
                if data_resg and (val_liq is not None or val_bruto is not None):
                    liq = val_liq if val_liq is not None else (val_bruto - taxas_rf)
                    bruto = val_bruto if val_bruto is not None else (liq + taxas_rf)
                    ok_r = repo.insert_renda_fixa_resgate(
                        titulo_id=titulo_id,
                        data_resgate=data_resg,
                        valor_bruto=bruto,
                        taxas=taxas_rf,
                        valor_liquido=liq,
                        observacao=obs_resg,
                        hash_dedup=make_hash("rf_r", titulo_id, data_resg, f"{liq:.4f}"),
                        conn=conn,
                    )
                    if ok_r:
                        summary.renda_fixa_resgates += 1

        # 9. Cripto (Transações-Cripto + Aportes de Custódia-Cripto)
        if "Transações-Cripto" in wb.sheetnames:
            ws = wb["Transações-Cripto"]
            btc_id = repo.upsert_ativo(
                ticker="BTC",
                yahoo_ticker="BTC-BRL",
                nome="Bitcoin",
                classe="CRIPTO",
                setor="Criptoativos",
                moeda="BRL",
                conn=conn,
            )
            ticker_to_id["BTC"] = btc_id
            summary.ativos += 1

            for r in range(2, ws.max_row + 1):
                data_iso = normalizar_data(_cell(ws, r, 1))
                op_raw = normalizar_texto(_cell(ws, r, 2))
                exchange = str(_cell(ws, r, 3) or "").strip()
                preco = normalizar_numero(_cell(ws, r, 5), default=0.0) or 0.0
                qtd = normalizar_numero(_cell(ws, r, 6))
                taxa_btc = normalizar_numero(_cell(ws, r, 7), default=0.0) or 0.0
                if not data_iso or not op_raw or qtd is None or qtd <= 0:
                    continue
                if "compra" in op_raw:
                    tipo_op = "COMPRA"
                elif "venda" in op_raw:
                    tipo_op = "VENDA"
                elif "transfer" in op_raw:
                    tipo_op = "TRANSFERENCIA"
                else:
                    continue
                ok = repo.insert_operacao(
                    data=data_iso,
                    ativo_id=btc_id,
                    tipo=tipo_op,
                    quantidade=qtd,
                    preco_unitario=preco,
                    taxa=taxa_btc,
                    taxa_moeda="BTC",
                    moeda="BRL",
                    corretora=exchange,
                    fonte="migracao_planilha",
                    hash_dedup=make_hash("op_btc", r, data_iso, tipo_op, f"{qtd:.8f}", f"{preco:.2f}", f"{taxa_btc:.8f}"),
                    conn=conn,
                )
                if ok:
                    summary.operacoes_cripto += 1

        if "Custódia-Cripto" in wb.sheetnames:
            ws = wb["Custódia-Cripto"]
            for r in range(3, 10):
                data_iso = normalizar_data(_cell(ws, r, 14))
                val = normalizar_numero(_cell(ws, r, 15))
                if data_iso and val is not None and val > 0:
                    ok = repo.insert_aporte_caixa(
                        data=data_iso,
                        classe="CRIPTO",
                        valor_brl=val,
                        observacao="Aporte Cripto migrado da planilha",
                        hash_dedup=make_hash("ap_btc", data_iso, f"{val:.2f}"),
                        conn=conn,
                    )
                    if ok:
                        summary.aportes_caixa += 1

        set_metadata(conn, "ultima_migracao_arquivo", path.name)

    wb.close()
    return summary
