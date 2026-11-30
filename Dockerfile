# CELSIUM social growth agent — one image, three roles (dashboard / scheduler / one-off CLI).
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN useradd --create-home --uid 1000 app
WORKDIR /app

# Optional extras, e.g. --build-arg EXTRAS=embeddings (multilingual duplicate detection, ~250 MB with model)
ARG EXTRAS=""
COPY pyproject.toml ./
COPY celsium_agent ./celsium_agent
RUN pip install --upgrade pip && pip install ".${EXTRAS:+[$EXTRAS]}"

COPY alembic.ini ./
COPY migrations ./migrations
COPY config ./config
COPY prompts ./prompts
COPY evals ./evals

USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz').status==200 else 1)" || exit 1
CMD ["celsium", "dashboard", "--host", "0.0.0.0", "--port", "8000"]
