# Single container for Hugging Face Spaces (Docker SDK): builds the static Next.js site,
# then FastAPI serves both the API and the site on port 7860.

FROM node:22-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# Empty API URL = same origin as the page
ENV NEXT_PUBLIC_API_URL=""
RUN npm run build

FROM python:3.12-slim
RUN useradd -m -u 1000 user
USER user
ENV PATH="/home/user/.local/bin:$PATH" \
    STATIC_DIR=/app/static \
    PYTHONUNBUFFERED=1
WORKDIR /app
COPY --chown=user backend/requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt
COPY --chown=user backend/ .
COPY --from=frontend --chown=user /frontend/out ./static
EXPOSE 7860
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "7860"]
