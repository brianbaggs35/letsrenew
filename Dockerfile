FROM node:24-alpine AS frontend
WORKDIR /build
COPY frontend/package*.json ./
RUN npm install --global --ignore-scripts npm@12.2.1 && npm ci --ignore-scripts
COPY frontend/ ./
RUN npm run build

FROM python:3.14.8-slim
ARG APT_REFRESH=none
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/data \
    PYTHONUSERBASE=/data/python
WORKDIR /app
# The base image's OS packages are upgraded so the image carries the latest security fixes;
# APT_REFRESH changes daily in CI so a cached layer can't hide a newly published fix.
# hadolint ignore=DL3005,DL3008
RUN echo "$APT_REFRESH" > /dev/null \
    && apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt ./
# Every package, pip itself included, is locked by version and hash in requirements.txt (see
# backend/requirements.in) and only installed as a prebuilt wheel, so installing runs no setup
# scripts. pip is in the lock because its vendored packages (certifi, msgpack) get security fixes.
RUN pip install --require-hashes --only-binary :all: -r requirements.txt
COPY backend/app.py ./app.py
COPY --from=frontend /build/dist ./static
RUN mkdir -p /data && chown -R 10001:10001 /data
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; request = urllib.request.Request('http://127.0.0.1:8000/api/health', headers={'Authorization': 'Bearer ' + os.environ['APP_PASSWORD']}); urllib.request.urlopen(request, timeout=3)"]
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
