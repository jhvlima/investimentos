"""Motor contábil e analítico para Ações B3 (PM cronológico, baixas, splits e bonificações)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

from carteira.db.repository import PortfolioRepository


@dataclass
class PosicaoAtivo:
    ativo_id: int
    ticker: str
    yahoo_ticker: str
    nome: str
    setor: str
    besst: bool
    meta_pct: float
    quantidade: float
    preco_medio: float
    custo_atual: float
    total_comprado: float
    total_vendido: float
    taxas_totais: float
    lucro_realizado: float
    cotacao_atual: float
    data_cotacao: str | None
    valor_atual: float
    lucro_nao_realizado: float
    proventos_recebidos: float
    lucro_total: float
    rentabilidade_preco: float
    rentabilidade_total: float
    peso_carteira: float = 0.0
    status: str = "ABERTA"


def calcular_custodia_b3(
    repo: PortfolioRepository,
    data_base: str | pd.Timestamp | None = None,
) -> pd.DataFrame:
    """Calcula a posição contábil exata de cada ação B3 até `data_base`."""
    ativos = repo.get_ativos("ACAO_BR")
    if ativos.empty:
        return pd.DataFrame()

    ops = repo.get_operacoes("ACAO_BR")
    eventos = repo.get_eventos_corporativos("ACAO_BR")
    proventos = repo.get_proventos("ACAO_BR")
    latest = repo.get_latest_prices()

    dt_limite = pd.Timestamp(data_base) if data_base is not None else None
    if dt_limite is not None:
        if not ops.empty:
            ops = ops[ops["data"] <= dt_limite]
        if not eventos.empty:
            eventos = eventos[eventos["data"] <= dt_limite]
        if not proventos.empty:
            proventos = proventos[proventos["data"] <= dt_limite]

    # Mapa de proventos por ativo
    prov_map = (
        proventos.groupby("ativo_id")["valor_total"].sum().to_dict()
        if not proventos.empty
        else {}
    )

    posicoes: list[dict[str, Any]] = []

    for ativo in ativos.itertuples(index=False):
        aid = int(ativo.id)
        ops_a = ops[ops["ativo_id"] == aid] if not ops.empty else pd.DataFrame()
        ev_a = eventos[eventos["ativo_id"] == aid] if not eventos.empty else pd.DataFrame()

        # Linha do tempo ordenada: eventos corporativos antes de operações na mesma data (prioridade 0 vs 1)
        timeline: list[tuple[pd.Timestamp, int, int, str, Any]] = []
        for idx, row in ev_a.iterrows():
            timeline.append((row["data"], 0, int(row["id"]), "EVENTO", row))
        for idx, row in ops_a.iterrows():
            prio = 1 if row["tipo"] == "COMPRA" else 2
            timeline.append((row["data"], prio, int(row["id"]), "OP", row))
        timeline.sort(key=lambda x: (x[0], x[1], x[2]))

        qtd = 0.0
        custo_atual = 0.0
        total_comprado = 0.0
        total_vendido = 0.0
        taxas_totais = 0.0
        lucro_realizado = 0.0

        for _, _, _, kind, row in timeline:
            if kind == "EVENTO":
                tipo_ev = row["tipo"]
                if tipo_ev == "GRUPAMENTO" and row["fator"] > 0:
                    qtd = qtd / float(row["fator"])
                elif tipo_ev == "DESDOBRAMENTO" and row["fator"] > 0:
                    qtd = qtd * float(row["fator"])
                elif tipo_ev == "BONIFICACAO":
                    qtd_add = float(row["quantidade_adicional"])
                    custo_add = qtd_add * float(row["custo_unitario"])
                    qtd += qtd_add
                    custo_atual += custo_add
            else:
                tipo_op = row["tipo"]
                q = float(row["quantidade"])
                p = float(row["preco_unitario"])
                tx = float(row["taxa"])
                taxas_totais += tx
                if tipo_op == "COMPRA":
                    custo_op = q * p + tx
                    qtd += q
                    custo_atual += custo_op
                    total_comprado += q * p
                elif tipo_op == "VENDA":
                    pm = (custo_atual / qtd) if qtd > 1e-9 else 0.0
                    q_efetiva = min(q, qtd) if qtd > 0 else q
                    custo_baixado = pm * q_efetiva
                    receita_liq = q * p - tx
                    lucro_realizado += receita_liq - custo_baixado
                    qtd = max(0.0, qtd - q)
                    custo_atual = max(0.0, custo_atual - custo_baixado)
                    if qtd <= 1e-8:
                        qtd = 0.0
                        custo_atual = 0.0
                    total_vendido += q * p

        pm_final = (custo_atual / qtd) if qtd > 1e-8 else 0.0
        info_preco = latest.get(ativo.yahoo_ticker)
        cotacao = float(info_preco["close"]) if info_preco else 0.0
        data_cot = info_preco["data"] if info_preco else None

        valor_atual = qtd * cotacao
        lucro_nao_realizado = (valor_atual - custo_atual) if qtd > 1e-8 else 0.0
        prov_total = float(prov_map.get(aid, 0.0))
        lucro_total = lucro_realizado + lucro_nao_realizado + prov_total

        rent_preco = ((cotacao / pm_final) - 1.0) if (qtd > 1e-8 and pm_final > 0 and cotacao > 0) else 0.0
        base_investida = total_comprado + taxas_totais
        rent_total = (lucro_total / base_investida) if base_investida > 0 else 0.0

        if qtd > 1e-8:
            status = "ABERTA"
        elif total_comprado > 0:
            status = "ENCERRADA"
        else:
            status = "WATCHLIST"

        posicoes.append(
            PosicaoAtivo(
                ativo_id=aid,
                ticker=ativo.ticker,
                yahoo_ticker=ativo.yahoo_ticker,
                nome=ativo.nome,
                setor=ativo.setor,
                besst=bool(ativo.besst),
                meta_pct=float(ativo.meta_pct),
                quantidade=round(qtd, 6),
                preco_medio=pm_final,
                custo_atual=custo_atual,
                total_comprado=total_comprado,
                total_vendido=total_vendido,
                taxas_totais=taxas_totais,
                lucro_realizado=lucro_realizado,
                cotacao_atual=cotacao,
                data_cotacao=data_cot,
                valor_atual=valor_atual,
                lucro_nao_realizado=lucro_nao_realizado,
                proventos_recebidos=prov_total,
                lucro_total=lucro_total,
                rentabilidade_preco=rent_preco,
                rentabilidade_total=rent_total,
                status=status,
            ).__dict__
        )

    df = pd.DataFrame(posicoes)
    total_val = df["valor_atual"].sum()
    df["peso_carteira"] = (df["valor_atual"] / total_val) if total_val > 0 else 0.0
    return df.sort_values(["valor_atual", "ticker"], ascending=[False, True]).reset_index(drop=True)
