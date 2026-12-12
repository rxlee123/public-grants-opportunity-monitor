FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app
RUN pip install --no-cache-dir -q apify==4.3.0 httpx==0.28.1 pytest==8.4.2 jsonschema==4.25.1 && useradd -m worker
WORKDIR /app
RUN chown worker /app
USER worker
COPY .actor .actor
COPY src src
COPY tests tests
CMD ["python", "-m", "src.main"]
