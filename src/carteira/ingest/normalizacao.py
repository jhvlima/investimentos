"""Funções de limpeza e normalização de tickers, datas, números e categorias."""

from __future__ import annotations

from datetime import date, datetime
import numbers
import re
import unicodedata
from typing import Any

import pandas as pd

# Aliases históricos de tickers da B3 (ex.: Via Varejo -> Casas Bahia)
TICKER_ALIASES: dict[str, str] = {
    "VVAR3": "BHIA3",
    "VIIA3": "BHIA3",
    "ITSA2": "ITSA4",
}

CORRECOES_NOME: dict[str, str] = {
    "pretrobras": "Petrobras",
    "petrobras": "Petrobras",
    "via varejo": "Casas Bahia",
    "casas bahia": "Casas Bahia",
    "itausa": "Itaúsa",
    "bb seguridade": "BB Seguridade",
    "banco do brasil": "Banco do Brasil",
    "sanepar": "Sanepar",
    "taesa": "Taesa",
    "vale": "Vale",
    "engie": "Engie Brasil",
    "isa energia": "ISA Energia",
    "take-two": "Take-Two Interactive",
    "schwab": "Schwab US Dividend Equity ETF",
    "bitcoin": "Bitcoin",
}

CORRECOES_SETOR: dict[str, str] = {
    "consumo nao ciclico": "Varejo / Consumo",
    "petroleo": "Petróleo e Gás",
    "utilidade publica": "Utilidade Pública",
    "materiais basicos": "Materiais Básicos",
    "financeiro": "Financeiro",
    "seguridade": "Seguros",
    "banco": "Bancos",
    "energia": "Energia Elétrica",
    "transmissao de energia": "Energia Elétrica",
    "tecnologia": "Tecnologia / Games",
    "etf": "ETF Internacional",
    "cripto": "Criptoativos",
}


def normalizar_texto(valor: Any) -> str:
    """Remove acentos, espaços laterais e converte para minúsculas."""
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return ""
    limpo = " ".join(str(valor).strip().split())
    return "".join(
        c for c in unicodedata.normalize("NFKD", limpo.casefold()) if not unicodedata.combining(c)
    )


def normalizar_ticker(raw: Any) -> str:
    """Extrai e normaliza o ticker a partir de campos como 'PETR4 - PETROBRAS'."""
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return ""
    texto = str(raw).strip().upper()
    if " - " in texto:
        texto = texto.split(" - ", 1)[0].strip()
    elif "-" in texto and " " in texto:
        texto = texto.split("-", 1)[0].strip()
    texto = texto.split()[0] if texto else ""
    return TICKER_ALIASES.get(texto, texto)


def normalizar_nome_empresa(raw: Any, fallback: str = "") -> str:
    chave = normalizar_texto(raw)
    if chave in CORRECOES_NOME:
        return CORRECOES_NOME[chave]
    limpo = " ".join(str(raw or "").strip().split())
    return limpo or fallback


def normalizar_setor(raw: Any, fallback: str = "Outros") -> str:
    chave = normalizar_texto(raw)
    if chave in CORRECOES_SETOR:
        return CORRECOES_SETOR[chave]
    limpo = " ".join(str(raw or "").strip().split())
    return limpo or fallback


def normalizar_numero(valor: Any, default: float | None = None) -> float | None:
    """Converte strings monetárias BR/US ('R$ 1.234,56', '-', None) para float."""
    if valor is None:
        return default
    if isinstance(valor, bool):
        return default
    if isinstance(valor, numbers.Number):
        if pd.isna(valor):
            return default
        return float(valor)
    texto = str(valor).replace("R$", "").replace("US$", "").replace("$", "").replace("\u00a0", "").strip()
    if texto in {"", "-", "--", "nan", "None", "#DIV/0!", "#N/A", "#VALUE!"}:
        return default
    if "," in texto and "." in texto:
        if texto.rfind(",") > texto.rfind("."):
            texto = texto.replace(".", "").replace(",", ".")
        else:
            texto = texto.replace(",", "")
    elif "," in texto:
        texto = texto.replace(",", ".")
    try:
        return float(texto)
    except ValueError:
        return default


def normalizar_data(valor: Any) -> str | None:
    """Converte datas Excel/datetime/string BR ou ISO para 'YYYY-MM-DD'."""
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return None
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    if isinstance(valor, date):
        return valor.isoformat()
    texto = str(valor).strip()
    if not texto or texto in {"-", "NaT", "None"}:
        return None
    # Detecta formato DD/MM/YYYY explicitamente
    if re.fullmatch(r"\d{2}/\d{2}/\d{4}", texto):
        dt = pd.to_datetime(texto, format="%d/%m/%Y", errors="coerce")
    else:
        dt = pd.to_datetime(texto, dayfirst=True, errors="coerce")
    if pd.isna(dt):
        return None
    return dt.date().isoformat()


def classificar_tipo_provento(movimentacao: Any) -> str | None:
    """Mapeia o campo Movimentação da B3 para tipos padronizados de provento."""
    txt = normalizar_texto(movimentacao)
    if not txt:
        return None
    if "dividendo" in txt:
        return "DIVIDENDO"
    if "juros sobre capital proprio" in txt or txt == "jscp" or txt == "jcp":
        return "JCP"
    if "rendimento" in txt:
        return "RENDIMENTO"
    if "leilao de fracao" in txt:
        return "LEILAO_FRACAO"
    return None


def parse_indexador_rf(texto_indexador: Any) -> tuple[str, float]:
    """Extrai (tipo_indexador, taxa_contratada) de strings como 'CDB 102% CDI' ou 'LTN 13,38% a.a'."""
    raw = str(texto_indexador or "").strip()
    norm = normalizar_texto(raw)

    # Prefixado / LTN / a.a.
    if "ltn" in norm or "prefix" in norm or "a.a" in norm:
        m = re.search(r"(\d+(?:[.,]\d+)?)\s*%", raw)
        taxa = float(m.group(1).replace(",", ".")) / 100.0 if m else 0.0
        return "PREFIXADO", taxa

    # IPCA+
    if "ipca" in norm:
        m = re.search(r"(\d+(?:[.,]\d+)?)\s*%", raw)
        taxa = float(m.group(1).replace(",", ".")) / 100.0 if m else 0.0
        return "IPCA", taxa

    # Pós-fixado % CDI (ex.: 'CDB 100% CDI' -> 1.00, 'CDB 80% CDI' -> 0.80)
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*%", raw)
    pct_cdi = float(m.group(1).replace(",", ".")) / 100.0 if m else 1.0
    return "CDI", pct_cdi
