FROM node:24-bookworm-slim AS web
WORKDIR /web
COPY frontend/hive/package*.json ./
RUN npm ci
COPY frontend/hive/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HIVE_BIND=0.0.0.0 PORT=8012 HIVE_DATA_DIR=/data
WORKDIR /demo
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home reviewer && mkdir -p /data && chown reviewer /data
COPY app/ app/
COPY serve_demo.py .
COPY --from=web /web/dist frontend/hive/dist
USER reviewer
CMD ["python","serve_demo.py"]
