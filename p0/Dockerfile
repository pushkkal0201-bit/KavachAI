# syntax=docker/dockerfile:1
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt requirements-model.txt ./
ARG INSTALL_MODEL=false
RUN --mount=type=secret,id=pip_ca \
    if [ -f /run/secrets/pip_ca ]; then export PIP_CERT=/run/secrets/pip_ca; fi; \
    pip install --no-cache-dir -r requirements.txt && \
    if [ "$INSTALL_MODEL" = "true" ]; then pip install --no-cache-dir -r requirements-model.txt; fi && \
    useradd --uid 10001 --create-home appuser && install -d -o 10001 /data
COPY --chmod=0644 main.py core.py advanced.py intelligence.py runtime.py config.py storage.py inference.py cache.py jobs.py guardrails.py text_routing.py evaluation.py reviews.py media.py privacy.py policies.py artifacts.py alembic.ini ./
COPY migrations ./migrations
RUN chmod -R a+rX /app/migrations && find /app/migrations -type d -exec chmod 0755 {} +
ENV PYTHONDONTWRITEBYTECODE=1 KAVACH_DATABASE_URL=sqlite:////data/kavach.db
USER 10001
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
