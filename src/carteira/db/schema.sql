PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS ativos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL UNIQUE,
    yahoo_ticker TEXT NOT NULL,
    nome TEXT NOT NULL,
    classe TEXT NOT NULL CHECK (classe IN ('ACAO_BR', 'ACAO_EUA', 'CRIPTO')),
    setor TEXT NOT NULL DEFAULT 'Outros',
    moeda TEXT NOT NULL CHECK (moeda IN ('BRL', 'USD')),
    besst INTEGER NOT NULL DEFAULT 0 CHECK (besst IN (0, 1)),
    meta_pct REAL NOT NULL DEFAULT 0.0,
    ativo INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0, 1))
);

CREATE TABLE IF NOT EXISTS operacoes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    data TEXT NOT NULL,
    ativo_id INTEGER NOT NULL REFERENCES ativos(id) ON DELETE RESTRICT,
    tipo TEXT NOT NULL CHECK (tipo IN ('COMPRA', 'VENDA', 'TRANSFERENCIA')),
    quantidade REAL NOT NULL CHECK (quantidade > 0),
    preco_unitario REAL NOT NULL CHECK (preco_unitario >= 0),
    taxa REAL NOT NULL DEFAULT 0.0 CHECK (taxa >= 0),
    taxa_moeda TEXT NOT NULL DEFAULT 'BRL',
    moeda TEXT NOT NULL CHECK (moeda IN ('BRL', 'USD')),
    corretora TEXT NOT NULL DEFAULT '',
    observacao TEXT NOT NULL DEFAULT '',
    fonte TEXT NOT NULL DEFAULT 'manual',
    hash_dedup TEXT UNIQUE
);

CREATE INDEX IF NOT EXISTS idx_operacoes_ativo_data ON operacoes(ativo_id, data);

CREATE TABLE IF NOT EXISTS eventos_corporativos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    data TEXT NOT NULL,
    ativo_id INTEGER NOT NULL REFERENCES ativos(id) ON DELETE RESTRICT,
    tipo TEXT NOT NULL CHECK (tipo IN ('GRUPAMENTO', 'DESDOBRAMENTO', 'BONIFICACAO')),
    fator REAL NOT NULL DEFAULT 1.0 CHECK (fator > 0),
    quantidade_adicional REAL NOT NULL DEFAULT 0.0,
    custo_unitario REAL NOT NULL DEFAULT 0.0,
    observacao TEXT NOT NULL DEFAULT '',
    hash_dedup TEXT UNIQUE
);

CREATE INDEX IF NOT EXISTS idx_eventos_ativo_data ON eventos_corporativos(ativo_id, data);

CREATE TABLE IF NOT EXISTS proventos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    data TEXT NOT NULL,
    ativo_id INTEGER NOT NULL REFERENCES ativos(id) ON DELETE RESTRICT,
    tipo TEXT NOT NULL CHECK (tipo IN ('DIVIDENDO', 'JCP', 'RENDIMENTO', 'LEILAO_FRACAO', 'OUTROS')),
    quantidade REAL NOT NULL DEFAULT 0.0,
    preco_unitario REAL NOT NULL DEFAULT 0.0,
    valor_total REAL NOT NULL CHECK (valor_total >= 0),
    moeda TEXT NOT NULL DEFAULT 'BRL' CHECK (moeda IN ('BRL', 'USD')),
    fonte TEXT NOT NULL DEFAULT 'manual',
    hash_dedup TEXT UNIQUE
);

CREATE INDEX IF NOT EXISTS idx_proventos_ativo_data ON proventos(ativo_id, data);

CREATE TABLE IF NOT EXISTS renda_fixa_titulos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    data_compra TEXT NOT NULL,
    emissor TEXT NOT NULL,
    produto TEXT NOT NULL,
    tipo_indexador TEXT NOT NULL CHECK (tipo_indexador IN ('CDI', 'PREFIXADO', 'IPCA')),
    taxa_contratada REAL NOT NULL,
    quantidade REAL NOT NULL DEFAULT 1.0,
    preco_unitario REAL NOT NULL,
    valor_aplicado REAL NOT NULL CHECK (valor_aplicado > 0),
    data_vencimento TEXT,
    isento_ir INTEGER NOT NULL DEFAULT 0 CHECK (isento_ir IN (0, 1)),
    observacao TEXT NOT NULL DEFAULT '',
    hash_dedup TEXT UNIQUE
);

CREATE TABLE IF NOT EXISTS renda_fixa_resgates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    titulo_id INTEGER NOT NULL REFERENCES renda_fixa_titulos(id) ON DELETE CASCADE,
    data_resgate TEXT NOT NULL,
    valor_bruto REAL NOT NULL CHECK (valor_bruto >= 0),
    taxas REAL NOT NULL DEFAULT 0.0 CHECK (taxas >= 0),
    valor_liquido REAL NOT NULL CHECK (valor_liquido >= 0),
    observacao TEXT NOT NULL DEFAULT '',
    hash_dedup TEXT UNIQUE
);

CREATE TABLE IF NOT EXISTS aportes_caixa (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    data TEXT NOT NULL,
    classe TEXT NOT NULL CHECK (classe IN ('ACAO_BR', 'ACAO_EUA', 'CRIPTO', 'RENDA_FIXA')),
    corretora TEXT NOT NULL DEFAULT '',
    valor_brl REAL NOT NULL,
    valor_usd REAL,
    cambio_vet REAL,
    taxas_brl REAL NOT NULL DEFAULT 0.0,
    observacao TEXT NOT NULL DEFAULT '',
    hash_dedup TEXT UNIQUE
);

CREATE TABLE IF NOT EXISTS precos_mercado (
    yahoo_ticker TEXT NOT NULL,
    data TEXT NOT NULL,
    open REAL,
    high REAL,
    low REAL,
    close REAL,
    adj_close REAL,
    volume REAL,
    dividends REAL NOT NULL DEFAULT 0.0,
    stock_splits REAL NOT NULL DEFAULT 0.0,
    PRIMARY KEY (yahoo_ticker, data)
);

CREATE INDEX IF NOT EXISTS idx_precos_data ON precos_mercado(data);

CREATE TABLE IF NOT EXISTS indices_bcb (
    serie INTEGER NOT NULL,
    data TEXT NOT NULL,
    valor REAL NOT NULL,
    PRIMARY KEY (serie, data)
);

CREATE TABLE IF NOT EXISTS metadados (
    chave TEXT PRIMARY KEY,
    valor TEXT NOT NULL,
    atualizado_em TEXT NOT NULL
);

-- Controle Financeiro Pessoal (Orçamento Planejado, Gastos Reais e Controle Anual)
CREATE TABLE IF NOT EXISTS orcamento_metas (
    ano INTEGER NOT NULL,
    categoria TEXT NOT NULL,
    percentual REAL NOT NULL CHECK (percentual >= 0 AND percentual <= 1),
    PRIMARY KEY (ano, categoria)
);

CREATE TABLE IF NOT EXISTS orcamento_mensal (
    ano INTEGER NOT NULL,
    mes INTEGER NOT NULL CHECK (mes >= 1 AND mes <= 12),
    renda_planejada REAL NOT NULL DEFAULT 0.0,
    renda_real REAL NOT NULL DEFAULT 0.0,
    PRIMARY KEY (ano, mes)
);

CREATE TABLE IF NOT EXISTS gastos_mensais (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ano INTEGER NOT NULL,
    mes INTEGER NOT NULL CHECK (mes >= 1 AND mes <= 12),
    categoria TEXT NOT NULL,
    valor REAL NOT NULL DEFAULT 0.0 CHECK (valor >= 0),
    observacao TEXT NOT NULL DEFAULT '',
    fonte TEXT NOT NULL DEFAULT 'manual',
    UNIQUE (ano, mes, categoria)
);

CREATE TABLE IF NOT EXISTS controle_resumo_mensal (
    ano INTEGER NOT NULL,
    mes INTEGER NOT NULL CHECK (mes >= 1 AND mes <= 12),
    total_recebido REAL NOT NULL DEFAULT 0.0,
    compras TEXT NOT NULL DEFAULT '',
    total_gasto REAL NOT NULL DEFAULT 0.0,
    PRIMARY KEY (ano, mes)
);
