"""Interface de linha de comando (CLI) da Carteira de Investimentos."""

from __future__ import annotations

import argparse
from pathlib import Path

from carteira.db import DEFAULT_DB_PATH, PortfolioRepository, pull_from_turso, push_to_turso
from carteira.engine import (
    analisar_posicoes_encerradas,
    analisar_proventos,
    calcular_barsi,
    consolidar_carteira,
)
from carteira.ingest import importar_extrato_b3, migrar_controle_financeiro, migrar_planilha_drive
from carteira.market import sync_indices_bcb, sync_precos_yahoo


def _fmt_brl(v: float) -> str:
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def cmd_migrate(args: argparse.Namespace) -> None:
    repo = PortfolioRepository(args.db)
    res = migrar_planilha_drive(args.arquivo, repo)
    print(f"Migração concluída a partir de {res.arquivo_origem}:")
    print(f"  Ativos:               {res.ativos}")
    print(f"  Operações B3:         {res.operacoes_b3}")
    print(f"  Operações EUA:        {res.operacoes_eua}")
    print(f"  Operações Cripto:     {res.operacoes_cripto}")
    print(f"  Eventos corporativos: {res.eventos_corporativos}")
    print(f"  Proventos:            {res.proventos}")
    print(f"  Renda Fixa títulos:   {res.renda_fixa_titulos} (resgates: {res.renda_fixa_resgates})")
    print(f"  Aportes/Remessas:     {res.aportes_caixa}")


def cmd_migrate_controle(args: argparse.Namespace) -> None:
    repo = PortfolioRepository(args.db)
    res = migrar_controle_financeiro(args.arquivo, repo)
    print(f"Migração de Controle Financeiro concluída ({res.arquivo_origem}):")
    print(f"  Metas de orçamento:   {res.metas}")
    print(f"  Meses planejados:     {res.meses_orcamento}")
    print(f"  Gastos por categoria: {res.gastos_registros}")
    print(f"  Resumos de controle:  {res.resumos_controle}")
    print(f"  Valor em conta:       {_fmt_brl(res.valor_em_conta_corrente)}")


def cmd_sync(args: argparse.Namespace) -> None:
    repo = PortfolioRepository(args.db)
    print("Sincronizando cotações (Yahoo Finance)...")
    r_yf = sync_precos_yahoo(repo, full_refresh=args.full)
    print(f"  Atualizados: {len(r_yf.atualizados)} séries ({sum(r_yf.atualizados.values())} registros)")
    if r_yf.erros:
        print(f"  Erros Yahoo: {r_yf.erros}")
    print("Sincronizando índices oficiais (Banco Central SGS)...")
    r_bcb = sync_indices_bcb(repo, full_refresh=args.full)
    print(f"  Atualizados: {r_bcb.atualizados}")
    if r_bcb.erros:
        print(f"  Erros BCB: {r_bcb.erros}")


def cmd_import_b3(args: argparse.Namespace) -> None:
    repo = PortfolioRepository(args.db)
    res = importar_extrato_b3(args.arquivo, repo)
    print(f"Extrato B3 processado ({res.arquivo}):")
    print(f"  Linhas lidas:       {res.linhas_lidas}")
    print(f"  Proventos novos:    {res.proventos_novos}")
    print(f"  Duplicados:         {res.proventos_duplicados}")
    print(f"  Outros/ignorados:   {res.eventos_ignorados}")


def cmd_turso_push(args: argparse.Namespace) -> None:
    counts = push_to_turso(args.db)
    total = sum(counts.values())
    print(f"Push concluído para o Turso ({total} registros enviados):")
    for table, qty in counts.items():
        if qty:
            print(f"  {table:24s} {qty}")


def cmd_turso_pull(args: argparse.Namespace) -> None:
    counts = pull_from_turso(args.db)
    total = sum(counts.values())
    if total == 0:
        print("Banco remoto Turso está vazio; banco local preservado sem alterações.")
        return
    print(f"Pull concluído do Turso para {args.db} ({total} registros sincronizados):")
    for table, qty in counts.items():
        if qty:
            print(f"  {table:24s} {qty}")


def cmd_resumo(args: argparse.Namespace) -> None:
    repo = PortfolioRepository(args.db)
    cons = consolidar_carteira(repo)
    tot = cons["totais"]
    print("=" * 72)
    print("RESUMO CONSOLIDADO DA CARTEIRA")
    print("=" * 72)
    print(f"Patrimônio Investido (RF líq. IR): {_fmt_brl(tot['patrimonio_total'])}")
    print(f"Patrimônio + Caixa Corretoras:     {_fmt_brl(tot['patrimonio_com_caixa'])}")
    print(f"Custo das Posições Abertas:        {_fmt_brl(tot['custo_aberto_total'])}")
    print(f"Lucro Não Realizado:               {_fmt_brl(tot['lucro_aberto_total'])}")
    print(f"Lucro Realizado (B3 + RF):         {_fmt_brl(tot['lucro_realizado_total'])}")
    print(f"Proventos Acumulados:              {_fmt_brl(tot['proventos_totais'])}")
    print(f"Resultado Total Geral:             {_fmt_brl(tot['lucro_geral'])}")
    if tot["xirr"] is not None:
        print(f"XIRR Anualizado:                   {tot['xirr'] * 100:.2f}% a.a.")
    print("\nAlocação por Classe (soma = 100%):")
    for r in cons["classes"].itertuples(index=False):
        print(
            f"  {r.classe:12s} | Atual: {_fmt_brl(r.valor_atual):>12s} | Peso: {r.peso * 100:6.2f}% | "
            f"Custo: {_fmt_brl(r.custo_aberto):>12s} | Lucro Total: {_fmt_brl(r.lucro_total):>12s}"
        )

    prov = analisar_proventos(repo)
    print(f"\nProventos Totais: {_fmt_brl(prov['total_geral'])} | Últimos 12m: {_fmt_brl(prov['total_12m'])}")
    if not prov["anual"].empty:
        print("Proventos por Ano:")
        for r in prov["anual"].itertuples(index=False):
            print(f"  {int(r.ano)}: {_fmt_brl(r.TOTAL)} (Div: {_fmt_brl(r.DIVIDENDO)}, JCP: {_fmt_brl(r.JCP)})")

    barsi = calcular_barsi(repo)
    if not barsi.empty:
        print("\nMétodo Barsi (DPA Mercado 5 anos, Yield-alvo 6%):")
        for r in barsi[barsi["status"] != "ENCERRADA"].itertuples(index=False):
            tag = "BESST" if r.besst else "     "
            print(
                f"  {r.ticker:6s} [{tag}] | Cot: {_fmt_brl(r.cotacao_atual):>9s} | "
                f"DPA 5a: {_fmt_brl(r.dpa_mercado_5a):>8s} | Teto: {_fmt_brl(r.preco_teto):>10s} | "
                f"Margem: {r.margem_seguranca * 100:+6.1f}%"
            )

    enc = analisar_posicoes_encerradas(repo)
    if enc["detalhes"]:
        print("\nPosições Encerradas:")
        for tk, info in enc["detalhes"].items():
            rs = info["resumo"]
            print(
                f"  {tk}: Compras={_fmt_brl(rs['valor_compras'])}, Vendas={_fmt_brl(rs['valor_vendas'])}, "
                f"Proventos={_fmt_brl(rs['proventos_recebidos'])}, Resultado={_fmt_brl(rs['resultado_total'])} "
                f"({rs['retorno_simples'] * 100:+.1f}%)"
            )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="carteira", description="CLI da Carteira de Investimentos.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="Caminho para o banco SQLite.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_mig = sub.add_parser("migrate", help="Migra planilha Carteira de Investimentos (.xlsx) para SQLite.")
    p_mig.add_argument("arquivo", type=Path)
    p_mig.set_defaults(func=cmd_migrate)

    p_mig_cf = sub.add_parser("migrate-controle", help="Migra planilha Controle_Financeiro (.xlsx) para SQLite.")
    p_mig_cf.add_argument("arquivo", type=Path)
    p_mig_cf.set_defaults(func=cmd_migrate_controle)

    p_sync = sub.add_parser("sync", help="Atualiza cotações (Yahoo) e CDI/SELIC/IPCA (BCB).")
    p_sync.add_argument("--full", action="store_true", help="Rebaixa histórico completo.")
    p_sync.set_defaults(func=cmd_sync)

    p_b3 = sub.add_parser("import-b3", help="Importa proventos de extrato .xlsx da B3 (idempotente).")
    p_b3.add_argument("arquivo", type=Path)
    p_b3.set_defaults(func=cmd_import_b3)

    p_res = sub.add_parser("resumo", help="Exibe resumo consolidado da carteira no terminal.")
    p_res.set_defaults(func=cmd_resumo)

    p_tp = sub.add_parser("turso-push", help="Envia todas as tabelas locais de dados do usuário para o Turso.")
    p_tp.set_defaults(func=cmd_turso_push)

    p_tl = sub.add_parser("turso-pull", help="Baixa os dados do Turso para o banco SQLite local.")
    p_tl.set_defaults(func=cmd_turso_pull)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
