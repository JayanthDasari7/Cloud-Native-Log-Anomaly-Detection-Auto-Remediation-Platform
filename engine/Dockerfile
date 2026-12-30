FROM python:3.12-slim-bookworm AS build
RUN --mount=type=bind,source=requirements.txt,target=/build/requirements.txt \
    --mount=type=secret,id=ca_bundle,target=/etc/ssl/certs/ca-certificates.crt pip install --no-cache-dir --prefix=/install -r /build/requirements.txt

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY *.py /srv/engine/
WORKDIR /srv
COPY --from=build /install /usr/local
USER 10002:10002
CMD ["python", "-m", "engine.detector"]
