FROM python:3.12-slim-bookworm AS dependencies
COPY requirements.txt /build/
RUN --mount=type=secret,id=ca_bundle,target=/etc/ssl/certs/ca-certificates.crt python -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir --only-binary=:all: -r /build/requirements.txt

FROM python:3.12-slim-bookworm
ENV PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    DATABASE_URL=sqlite:////var/lib/app/app.db LOG_DIR=/var/log/app
RUN groupadd -g 10001 workload && useradd -u 10001 -g workload -M -s /usr/sbin/nologin workload \
    && install -d -o workload -g workload /var/lib/app /var/log/app
COPY --from=dependencies /opt/venv /opt/venv
WORKDIR /srv
COPY . ./app/
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--workers", "1"]
