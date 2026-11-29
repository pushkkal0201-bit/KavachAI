FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt requirements-model.txt ./
ARG INSTALL_MODEL=false
RUN pip install --no-cache-dir -r requirements.txt && \
    if [ "$INSTALL_MODEL" = "true" ]; then pip install --no-cache-dir -r requirements-model.txt; fi && \
    useradd --create-home appuser
COPY main.py core.py advanced.py intelligence.py ./
USER appuser
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
