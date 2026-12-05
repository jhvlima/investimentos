FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8501

WORKDIR /app

# Instala apenas dependências de produção
COPY requirements.txt ./
RUN pip install --upgrade pip && pip install -r requirements.txt

# Copia código-fonte e aplicação (dados pessoais são bloqueados pelo .dockerignore)
COPY pyproject.toml ./
COPY src/ ./src/
COPY app/ ./app/
COPY scripts/ ./scripts/
COPY .streamlit/config.toml ./.streamlit/config.toml

RUN pip install --no-deps .

# Garante pasta de dados gravável no container
RUN mkdir -p /app/data

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8501\")}/_stcore/health')" || exit 1

CMD ["sh", "-c", "streamlit run app/Home.py --server.address=0.0.0.0 --server.port=${PORT:-8501} --server.headless=true"]
