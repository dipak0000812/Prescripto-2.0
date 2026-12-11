FROM node:22-alpine AS frontend-build

WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY backend /app/backend
COPY data /app/data
COPY --from=frontend-build /build/frontend/dist /app/frontend/dist

WORKDIR /app/backend
ARG INSTALL_TELEPHONY=false
RUN pip install --upgrade pip && \
    if [ "$INSTALL_TELEPHONY" = "true" ]; then \
        pip install ".[telephony]"; \
    else \
        pip install .; \
    fi

EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
