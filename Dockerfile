FROM python:3.12-slim

# The container listens on all interfaces, so it starts locked: the control panel API
# answers 503 until ADMIN_API_KEY is set in .env (or ENV=development is chosen on purpose).
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    ENV=production

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 connectica

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=connectica:connectica . .
RUN mkdir -p /app/data/creatives && chown -R connectica:connectica /app/data

USER connectica

EXPOSE 8099

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8099/healthz', timeout=4).status == 200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8099"]
