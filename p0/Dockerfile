# syntax=docker/dockerfile:1
ARG PYTHON_IMAGE=python:3.11-slim-trixie@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34
FROM ${PYTHON_IMAGE} AS runtime-base
ARG INSTALL_MEDIA=false
RUN apt-get update && apt-get upgrade -y && \
    if [ "$INSTALL_MEDIA" = "true" ]; then \
        apt-get install -y --no-install-recommends ffmpeg tesseract-ocr tesseract-ocr-eng; \
    fi && rm -rf /var/lib/apt/lists/*

FROM runtime-base AS dependencies
WORKDIR /build
COPY requirements.txt requirements-model.txt requirements-audio.txt requirements-signing.txt ./
ARG INSTALL_MODEL=false
ARG INSTALL_MEDIA=false
ARG INSTALL_SIGNING=false
ENV PATH="/opt/kavach/bin:$PATH"
RUN --mount=type=secret,id=pip_ca \
    set -eu; \
    if [ -f /run/secrets/pip_ca ]; then export PIP_CERT=/run/secrets/pip_ca; fi; \
    python -m venv /opt/kavach; \
    python -m pip install --no-cache-dir --upgrade pip==26.3 setuptools==84.2.1; \
    python -m pip install --no-cache-dir -r requirements.txt; \
    if [ "$INSTALL_MODEL" = "true" ]; then \
        python -m pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu 'torch>=2.6,<3'; \
        python -m pip install --no-cache-dir -r requirements-model.txt; \
    fi; \
    if [ "$INSTALL_MEDIA" = "true" ]; then python -m pip install --no-cache-dir -r requirements-audio.txt; fi; \
    if [ "$INSTALL_SIGNING" = "true" ]; then python -m pip install --no-cache-dir -r requirements-signing.txt; fi; \
    python -m pip check; \
    python -m pip uninstall -y pip

FROM runtime-base AS runtime
WORKDIR /app
RUN set -eu; \
    /usr/local/bin/python -m pip uninstall -y setuptools wheel pip; \
    rm -rf /usr/local/lib/python3.11/ensurepip; \
    useradd --uid 10001 --create-home appuser; \
    install -d -o 10001 /data
COPY --from=dependencies /opt/kavach /opt/kavach
COPY --chmod=u=rwX,go=rX . .
ENV PATH="/opt/kavach/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 KAVACH_DATABASE_URL=sqlite:////data/kavach.db
USER 10001
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
