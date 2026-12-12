# SEER Control in one image: the web app (built here) and the API that serves it.
# Runs anywhere Docker runs: Render (render.yaml), a VPS, or a PC.
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY api/requirements.txt api/requirements.txt
RUN pip install --no-cache-dir -r api/requirements.txt
COPY api/ api/
COPY --from=web /web/dist web/dist
RUN useradd --create-home control && mkdir -p data && chown control data
USER control
EXPOSE 8000
WORKDIR /app/api
CMD ["sh", "-c", "exec python -m control serve --port ${PORT:-8000}"]
