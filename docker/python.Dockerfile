# One image per Python service. Each gets its own interpreter and its own requirements:
#   gateway + mystery: Python 3.14     kitchen + quiz: Python 3.13 (their frameworks' supported range)
#
#   docker build -f docker/python.Dockerfile --build-arg SERVICE=kitchen --build-arg PYTHON_VERSION=3.13 .
ARG PYTHON_VERSION=3.14
FROM python:${PYTHON_VERSION}-slim

ARG SERVICE
# gateway lives at the repo root; the games under services/
ARG REQUIREMENTS=services/${SERVICE}/requirements.txt

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app:/app/services \
    SERVICE=${SERVICE}

WORKDIR /app
COPY ${REQUIREMENTS} /tmp/requirements.txt
# Test-only packages are left out of the image.
RUN grep -v -E '^(pytest|fakeredis)' /tmp/requirements.txt > /tmp/run.txt \
    && pip install -r /tmp/run.txt \
    && rm /tmp/requirements.txt /tmp/run.txt

# A normal user that owns only its data folder.
RUN useradd --create-home --uid 10001 arcade && mkdir -p /data && chown arcade:arcade /data

COPY shared ./shared
COPY harness ./harness
COPY gateway ./gateway
COPY services ./services
# Each image keeps only its own service code (the others are removed, not just unused).
RUN if [ "$SERVICE" != "gateway" ]; then rm -rf gateway; fi \
    && for s in mystery kitchen quiz; do if [ "$s" != "$SERVICE" ]; then rm -rf services/$s; fi; done \
    && find . -type d -name tests -prune -exec rm -rf {} + \
    && chown -R root:root /app && chmod -R a+rX /app

USER arcade
EXPOSE 8000
# --no-proxy-headers: the gateway decides itself which X-Forwarded-For to trust (TRUSTED_PROXIES).
CMD ["sh", "-c", "exec python -m uvicorn ${SERVICE}.main:app --host 0.0.0.0 --port 8000 --no-proxy-headers"]
