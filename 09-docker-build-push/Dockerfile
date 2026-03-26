# Stage 1: build dependencies
FROM python:3.11-slim AS builder
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# Stage 2: runtime image (smaller — no build tools)
FROM python:3.11-slim
WORKDIR /app

# Security: run as non-root
RUN adduser --disabled-password --gecos '' appuser
USER appuser

# Copy installed packages from builder
COPY --from=builder /install /usr/local
COPY app.py .

EXPOSE 8081
CMD ["python", "app.py"]
