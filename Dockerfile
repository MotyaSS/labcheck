FROM python:3.14-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements-dev.txt pyproject.toml ./
RUN python -m pip install -c requirements-dev.txt "setuptools==84.2.1" "wheel==0.48.0" \
    "fastapi" "uvicorn" "pydantic" "sqlalchemy[asyncio]" "alembic" "psycopg[binary]"
COPY src/ src/
RUN python -m pip install --no-deps --no-build-isolation .
COPY alembic.ini ./
COPY migrations/ migrations/
COPY data/ data/
COPY config/ config/

FROM base AS checks
RUN python -m pip install -c requirements-dev.txt pytest pytest-asyncio httpx
COPY scripts/ scripts/
COPY tests/ tests/
COPY results/ results/
USER 10001:10001
CMD ["python","-m","pytest","-p","no:cacheprovider","-q"]

FROM base AS api
USER 10001:10001
EXPOSE 8000
CMD ["sh","-ec","alembic upgrade head && exec python -m uvicorn labcheck.backend.api:from_env --factory --workers 1 --host 0.0.0.0 --port 8000 --no-access-log"]
