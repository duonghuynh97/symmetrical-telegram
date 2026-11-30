FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/opt/playwright
WORKDIR /app
COPY requirements.txt .
# libatomic1: required by Playwright's bundled Node driver (missing from the slim image)
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
 && pip install --no-cache-dir -r requirements.txt \
 && python -m playwright install --with-deps chromium \
 && chmod -R a+rX /opt/playwright \
 && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 receptionist && mkdir -p /app/data && chown receptionist:receptionist /app/data
COPY app ./app
COPY config ./config
USER receptionist
EXPOSE 8000
# Process is alive and the database is readable (does not call Galaxy or OpenAI).
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/readyz',timeout=4).status==200 else 1)"
# One worker: booking locks and SQLite state live in this single process.
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--workers","1","--proxy-headers","--forwarded-allow-ips","*"]
