# Web demo image. Deliberately does NOT contain kdb+: kdb+ requires a per-user
# licence and a registered download, so it cannot be baked into a public image.
# The app detects a reachable kdb+ process at runtime and falls back to the
# pandas implementation of q/analytics.q when there is none.
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8000 \
    USAGE_DB=/data/usage.db

WORKDIR /app

COPY requirements-web.txt .
RUN pip install --no-cache-dir -r requirements-web.txt

# Optional: build with --build-arg WITH_PYKX=1 if you have a kdb+ licence and
# want the container able to talk IPC to your q process.
ARG WITH_PYKX=0
RUN if [ "$WITH_PYKX" = "1" ]; then pip install --no-cache-dir "pykx>=2.5.0"; fi

COPY webapp/ ./webapp/
COPY data/ ./data/
COPY q/ ./q/

RUN mkdir -p /data

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request,os;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/healthz')"

CMD ["sh", "-c", "uvicorn webapp.server:app --host 0.0.0.0 --port ${PORT:-8000}"]
