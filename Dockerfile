FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp DB_PATH=/data/carteira.db DATA_DIR=/data LONELY_WALLET_ENABLE_QUOTE_WORKER=1 YFINANCE_DOWNLOAD_THREADS=5 QUOTE_FALLBACK_MAX_WORKERS=4
ARG APP_VERSION=7.0.43
LABEL org.opencontainers.image.version="${APP_VERSION}"
COPY requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt \
    && groupadd --gid 10001 app \
    && useradd --uid 10001 --gid app --home-dir /nonexistent --shell /usr/sbin/nologin app
COPY app ./app
COPY scripts ./scripts
COPY VERSION README.md ./
ARG CHARTJS_DOWNLOAD_ATTEMPTS=2
# Build-time vendoring: try npm plus integrity-pinned mirrors; never install an unverified bundle.
RUN CHARTJS_DOWNLOAD_ATTEMPTS=${CHARTJS_DOWNLOAD_ATTEMPTS} python /srv/scripts/vendor_chartjs.py \
    && mkdir -p /data/backups \
    && chmod 755 /srv/scripts/entrypoint.py
EXPOSE 8080
ENTRYPOINT ["python", "/srv/scripts/entrypoint.py"]
CMD ["gunicorn", "-b", "0.0.0.0:8080", "-w", "1", "--threads", "4", "--timeout", "1200", "app.main:app"]
