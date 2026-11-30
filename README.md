# Portfolio Studio — Carteira de Investimentos em Python

Sistema local em Python para consolidar, auditar e visualizar uma carteira de investimentos multi-classe (**Ações B3**, **Ações EUA**, **Renda Fixa** e **Cripto**), substituindo fórmulas frágeis de planilhas por um banco **SQLite** testável, cotações automáticas (**Yahoo Finance** + **API SGS do Banco Central**) e visualizações interativas (**Streamlit + Plotly** e **Jupyter Notebooks**).

## Estrutura do Projeto

```text
investimentos/
├── .streamlit/config.toml           # Identidade visual moderna do dashboard
├── app/                             # Dashboard interativo (Streamlit + Plotly)
│   ├── Home.py                      # Visão Geral Consolidada (TWR, XIRR, benchmarks)
│   ├── components/theme.py          # Ícones SVG, cards KPI e gradiente sutil de tabelas
│   └── pages/
│       ├── 1_Custodia_Multi_Classe.py
│       ├── 2_Proventos_e_Barsi.py
│       ├── 3_Risco_e_Encerrados.py
│       ├── 4_Lancamentos_e_Importacao.py
│       └── 5_Aportes_e_Corretoras.py
├── notebooks/
│   └── 01_analise_carteira.ipynb    # Notebook exploratório conectado ao SQLite
├── scripts/
│   └── gerar_dados_demo.py          # Gera banco fictício para demonstração
├── src/carteira/
│   ├── db/                          # Schema SQLite e repositório tipado
│   ├── ingest/                      # Migração de planilha e importador B3 idempotente
│   ├── market/                      # Coleta Yahoo Finance + API SGS (CDI/SELIC/IPCA)
│   ├── engine/                      # Motor contábil, Renda Fixa, Barsi, TWR/XIRR e risco
│   └── cli.py                       # CLI `carteira`
├── tests/                           # Testes unitários e AppTest do Streamlit
└── data/                            # [IGNORADO PELO GIT] Banco SQLite e arquivos pessoais
```

## Privacidade

Nenhum dado financeiro pessoal é versionado no Git. O `.gitignore` bloqueia automaticamente `data/`, `*.db`, `*.xlsx`, `*.xls`, `*.pdf`, `.env*` e arquivos locais de credenciais. Antes de commitar alterações em notebooks, limpe os outputs com:

```bash
.venv/bin/jupyter nbconvert --clear-output --inplace notebooks/01_analise_carteira.ipynb
```

## Instalação

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Como Usar

### Opção 1 — Testar com dados fictícios (Demo)

```bash
python scripts/gerar_dados_demo.py --db data/carteira.db
streamlit run app/Home.py
```

### Opção 2 — Usar com sua própria carteira

```bash
# 1. Migrar planilha Excel (idempotente)
carteira migrate data/imports/sua_planilha.xlsx

# 2. Atualizar cotações (Yahoo Finance) e CDI/SELIC/IPCA (Banco Central)
carteira sync

# 3. Importar novos extratos de movimentação da B3 (.xlsx)
carteira import-b3 data/imports/movimentacao.xlsx

# 4. Resumo consolidado no terminal
carteira resumo

# 5. Abrir o dashboard interativo
streamlit run app/Home.py
```

## Testes

```bash
pytest -v
```
