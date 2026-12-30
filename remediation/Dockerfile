FROM python:3.12-slim-bookworm AS build
RUN --mount=type=bind,source=remediation/requirements.txt,target=/build/requirements.txt \
    --mount=type=secret,id=ca_bundle,target=/etc/ssl/certs/ca-certificates.crt pip install --no-cache-dir --prefix=/install -r /build/requirements.txt

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp ANSIBLE_HOME=/tmp/.ansible
RUN groupadd -g 10003 controller && useradd -u 10003 -g controller -M -s /usr/sbin/nologin controller \
    && install -d -o controller -g controller /var/lib/control
COPY remediation/*.py remediation/*.yml remediation/inventory.ini /srv/remediation/
COPY dashboard/ /srv/dashboard/
WORKDIR /srv
COPY --from=build /install /usr/local
USER 10003:10003
EXPOSE 8000
CMD ["uvicorn","remediation.api:app","--host","0.0.0.0","--port","8000","--workers","1","--no-access-log"]
