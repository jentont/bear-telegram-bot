FROM python:3.11-slim-bookworm AS backend
WORKDIR /opt/rose
ENV PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend backend
COPY frontend/src/assets/gifts/ backend/assets/payout-gifts/
COPY frontend/src/assets/Manrope.ttf backend/assets/Manrope.ttf
COPY migrations migrations
COPY alembic.ini .
CMD ["uvicorn", "backend.server:app", "--host", "0.0.0.0", "--port", "8000"]

FROM node:22-alpine AS frontend
WORKDIR /src
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM backend AS bothost
RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-15 redis-server tini \
    && rm -rf /var/lib/apt/lists/*
COPY --from=frontend /src/dist ./frontend-dist/
COPY scripts/bothost.py ./scripts/
EXPOSE 3000
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-m", "scripts.bothost"]
