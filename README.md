# Portfolio Studio — Carteira de Investimentos em Python

Sistema local em Python para consolidar, auditar e visualizar uma carteira de investimentos multi-classe (**Ações B3**, **Ações EUA**, **Renda Fixa** e **Cripto**), substituindo fórmulas frágeis de planilhas por um banco **SQLite** testável, cotações automáticas (**Yahoo Finance** + **API SGS do Banco Central**) e visualizações interativas (**Streamlit + Plotly** e **Jupyter Notebooks**).

## Estrutura do Projeto

```text
investimentos/
├── .streamlit/
│   ├── config.toml                  # Identidade visual e config headless de produção
│   └── secrets.toml.example         # Modelo de segredos (APP_PASSWORD / TURSO_*)
├── app/                             # Dashboard interativo (Streamlit + Plotly)
│   ├── Home.py                      # Visão Geral Consolidada (TWR, XIRR, benchmarks)
│   ├── components/
│   │   ├── auth.py                  # Proteção opcional por senha (APP_PASSWORD)
│   │   └── theme.py                 # Ícones SVG, cards KPI e gradiente sutil de tabelas
│   └── pages/
│       ├── 1_Custodia_Multi_Classe.py
│       ├── 2_Proventos_e_Barsi.py
│       ├── 3_Risco_e_Encerrados.py
│       ├── 4_Lancamentos_e_Importacao.py
│       ├── 5_Aportes_e_Corretoras.py
│       └── 6_Controle_Financeiro.py
├── scripts/
│   └── gerar_dados_demo.py          # Gera banco fictício para demonstração
├── src/carteira/
│   ├── db/                          # Schema SQLite, repositório e sync Turso Cloud
│   ├── ingest/                      # Migração de planilha e importador B3 idempotente
│   ├── market/                      # Coleta Yahoo Finance + API SGS (CDI/SELIC/IPCA)
│   ├── engine/                      # Motor contábil, Renda Fixa, Barsi, TWR/XIRR e risco
│   └── cli.py                       # CLI `carteira`
├── Dockerfile                       # Imagem pronta para Cloud Run / Render / Docker
├── .dockerignore                    # Garante que data/*.db e segredos nunca entrem na imagem
├── requirements.txt                 # Dependências de produção (Streamlit Cloud / Docker)
├── tests/                           # Testes unitários e AppTest do Streamlit
├── data/                            # [IGNORADO PELO GIT] Banco SQLite e arquivos pessoais
└── notebooks/                       # [IGNORADO PELO GIT] Notebooks exploratórios locais
```

## Privacidade e Vitrine Demo

- **Zero dados pessoais no Git**: o `.gitignore` bloqueia `data/`, `notebooks/`, `*.ipynb`, `*.db`, `*.xlsx`, `*.xls`, `*.pdf`, `.env*` e `.streamlit/secrets.toml`. Todas as análises do notebook já estão integradas no dashboard Streamlit.
- **Vitrine Demo Pública + Cofre Privado**: quando `APP_PASSWORD` está configurada em produção, visitantes sem login navegam livremente por todas as telas usando um banco fictício (`data/demo.db`, somente leitura), enquanto o login na barra lateral libera exclusivamente o banco privado (`CARTEIRA_DB_PATH`).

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
# 1. Migrar planilhas Excel (idempotente)
carteira migrate data/imports/sua_planilha.xlsx
carteira migrate-controle data/imports/Controle_Financeiro.xlsx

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

## Deploy

> **Persistência compartilhada (Desktop + Celular)**: o projeto suporta sincronização automática com o **Turso Cloud** (SQLite gerenciado gratuito via API HTTP v2). No **Modo Privado**, o Streamlit puxa o banco da nuvem ao logar e envia cada novo lançamento automaticamente; visitantes no **Modo Demo** continuam isolados em `data/demo.db`.

### 1. Conectar Turso Cloud (PC + Celular sincronizados)

1. Crie uma conta gratuita em **https://turso.tech** e crie um banco (ex.: `carteira`).
2. Copie a **Database URL** (`libsql://...`) e gere um **Auth Token**.
3. Crie um arquivo `.env` na raiz do projeto (já ignorado pelo `.gitignore`) com:
   ```env
   TURSO_DATABASE_URL=libsql://seu-banco.turso.io
   TURSO_AUTH_TOKEN=seu-token-aqui
   ```
4. Envie seus dados locais atuais para o Turso uma única vez:
   ```bash
   carteira turso-push
   ```
5. No **Streamlit Community Cloud** (**App settings → Secrets**), cole:
   ```toml
   APP_PASSWORD = "sua-senha-forte"
   TURSO_DATABASE_URL = "libsql://seu-banco.turso.io"
   TURSO_AUTH_TOKEN = "seu-token-aqui"
   ```
   A partir daí, novos lançamentos no celular atualizam o Turso e você pode puxá-los no PC com `carteira turso-pull` (ou enviá-los do PC com `carteira turso-push`).

### 2. Streamlit Community Cloud (gratuito)

1. Conecte o repositório `jhvlima/investimentos` (branch `main`).
2. Defina **Main file path** como `app/Home.py` e Python `3.12` (o `requirements.txt` na raiz é detectado automaticamente).
3. Configure **App settings → Secrets** com `APP_PASSWORD` e suas credenciais `TURSO_*` acima.

### 3. Google Cloud Run / Docker

```bash
# Build e teste local do container
docker build -t carteira-studio .
docker run --rm -p 8501:8501 -e CARTEIRA_APP_PASSWORD="sua-senha-forte" carteira-studio

# Deploy direto no Google Cloud Run
gcloud run deploy carteira-studio \
  --source . \
  --region southamerica-east1 \
  --max-instances 1 \
  --set-env-vars CARTEIRA_APP_PASSWORD="sua-senha-forte"
```
