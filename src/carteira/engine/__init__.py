"""Motor contábil, precificação e análise de risco da carteira."""

from .barsi import calcular_barsi
from .cripto import calcular_custodia_cripto
from .custodia import calcular_custodia_b3
from .financeiro import analisar_controle_financeiro
from .internacional import calcular_custodia_internacional
from .performance import calcular_xirr, consolidar_carteira, construir_serie_patrimonial
from .proventos import analisar_proventos
from .renda_fixa import aliquota_iof, aliquota_ir_renda_fixa, calcular_renda_fixa
from .risco import analisar_posicoes_encerradas, calcular_metricas_risco, calendario_retornos_mensais

__all__ = [
    "calcular_custodia_b3",
    "analisar_controle_financeiro",
    "calcular_custodia_internacional",
    "calcular_renda_fixa",
    "aliquota_ir_renda_fixa",
    "aliquota_iof",
    "calcular_custodia_cripto",
    "analisar_proventos",
    "calcular_barsi",
    "calcular_xirr",
    "consolidar_carteira",
    "construir_serie_patrimonial",
    "calcular_metricas_risco",
    "calendario_retornos_mensais",
    "analisar_posicoes_encerradas",
]
