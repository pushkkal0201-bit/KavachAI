# syntax=docker/dockerfile:1
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt requirements-model.txt requirements-audio.txt requirements-signing.txt ./
ARG INSTALL_MODEL=false
ARG INSTALL_MEDIA=false
ARG INSTALL_SIGNING=false
RUN apt-get update && apt-get upgrade -y && \
    if [ "$INSTALL_MEDIA" = "true" ]; then \
        apt-get install -y --no-install-recommends ffmpeg tesseract-ocr tesseract-ocr-eng; \
    fi && rm -rf /var/lib/apt/lists/*
RUN --mount=type=secret,id=pip_ca \
    if [ -f /run/secrets/pip_ca ]; then export PIP_CERT=/run/secrets/pip_ca; fi; \
    python -m pip install --no-cache-dir --upgrade 'pip>=26.2.0' setuptools && \
    pip install --no-cache-dir -r requirements.txt && \
    if [ "$INSTALL_MODEL" = "true" ]; then \
        pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu 'torch>=2.6,<3' && \
        pip install --no-cache-dir -r requirements-model.txt; \
    fi && \
    if [ "$INSTALL_MEDIA" = "true" ]; then pip install --no-cache-dir -r requirements-audio.txt; fi && \
    if [ "$INSTALL_SIGNING" = "true" ]; then pip install --no-cache-dir -r requirements-signing.txt; fi && \
    useradd --uid 10001 --create-home appuser && install -d -o 10001 /data
COPY --chmod=u=rwX,go=rX . .
ENV PYTHONDONTWRITEBYTECODE=1 KAVACH_DATABASE_URL=sqlite:////data/kavach.db
USER 10001
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
