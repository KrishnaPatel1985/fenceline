# Fenceline — the gateway, packaged.
#
# Build:  docker build -t fenceline .
# Run:    docker run --env-file .env -p 8000:8000 fenceline
#
# Configuration comes from the environment at run time; no secret is ever
# baked into the image (RULES.md).

FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

RUN pip install --no-cache-dir \
    fastapi \
    "uvicorn[standard]" \
    httpx \
    python-dotenv \
    pydantic-ai==2.20.0

COPY core/ core/
COPY agents/ agents/
COPY api/ api/

# The gateway does not need root for anything.
RUN useradd --create-home fenceline
USER fenceline

EXPOSE 8000

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
