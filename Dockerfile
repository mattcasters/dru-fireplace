FROM python:3.12-slim-bookworm

WORKDIR /opt/dru
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LISTEN_HOST=0.0.0.0 \
    LISTEN_PORT=8090

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

RUN useradd --system --uid 10001 --home /opt/dru dru \
    && chown -R dru:dru /opt/dru
USER dru

EXPOSE 8090
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8090/api/health', timeout=3)"

CMD ["sh", "-c", "exec uvicorn app.main:app --host ${LISTEN_HOST} --port ${LISTEN_PORT}"]
