FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Capa de dependencias separada para aprovechar la caché.
COPY pyproject.toml README.md ./
COPY app/__init__.py app/__init__.py
RUN pip install .

COPY . .
RUN pip install --no-deps . && useradd --create-home appuser
USER appuser

EXPOSE 8000
# Migraciones, admin inicial opcional y servidor en $PORT (8000 por defecto).
CMD ["sh", "scripts/start.sh"]
