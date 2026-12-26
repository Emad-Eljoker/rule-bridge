# RULE BRIDGE 4.1 — Hugging Face Spaces & Cloud Production Container
# Single-Port FastAPI + Web PWA + Live Gemini AI + Neon PostgreSQL (or SQLite)
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=7860 \
    HOME=/home/user \
    RULEBRIDGE_AUTO_SEED=1 \
    RULEBRIDGE_AI_LOCKED=1 \
    RULEBRIDGE_AI_PROVIDER=auto \
    GEMINI_MODEL=gemini-3.5-flash-lite \
    GEMINI_USE_GOOGLE_SEARCH=false

# Hugging Face Spaces runs containers as non-root UID 1000
RUN useradd -m -u 1000 user

WORKDIR /app

COPY --chown=user:user requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY --chown=user:user api ./api
COPY --chown=user:user ui ./ui

RUN mkdir -p /app/data && chown -R user:user /app

USER user

EXPOSE 7860

CMD ["sh", "-c", "uvicorn api.app:app --host 0.0.0.0 --port ${PORT:-7860}"]
