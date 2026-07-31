"""
Fenceline — the gateway. An OpenAI-compatible HTTP checkpoint (R7).

An application adopts Fenceline by changing one line — its base URL — to
point here (D5). Each request then:

    1. runs the newest user message through the pipeline (Layer 0 + guards)
    2. BLOCK  -> HTTP 403; nothing is forwarded anywhere
    3. else   -> forwards the conversation to the configured backend with
                 the redacted text in place of the original message
    4. restores the real values into the reply before returning it (R13)

The response carries one extra field, "fenceline", holding the serialized
`FirewallResult` — verdict, findings, redacted prompt, input hash, latency.
By construction it contains no raw values (see core/schemas.py); OpenAI
SDKs ignore fields they don't recognize. This field is what the dashboard
will read later — the UI gets no privileged access.

Successful responses also carry "fenceline_unrestored_content": the first
assistant message exactly as the backend returned it, before request-local
placeholder restoration. The Streamlit client keeps that safe version in
conversation memory so restored values are not sent back on later turns.

Backends (R8) — all speak the OpenAI wire format, chosen by FENCELINE_MODE:

    openai      https://api.openai.com/v1      needs OPENAI_API_KEY
    openrouter  https://openrouter.ai/api/v1   needs OPENROUTER_API_KEY
    local       http://localhost:11434/v1      Ollama; no key
                (override with OLLAMA_BASE_URL)

The client's "model" field passes through untouched: the application picks
its own model. FENCELINE_MODEL configures only the guard agents.

Honest v1 limitations: only the newest user message is evaluated — earlier
turns are forwarded exactly as the client sent them. Message content must
be text. No streaming (PRD §5.2).

R13: the restoration map is a local variable inside one request handler.
It is never logged, never persisted, and never serialized into a response
field. It dies with the request.
"""

import asyncio
import os
import sqlite3
from contextlib import asynccontextmanager
from typing import Any

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from core.detectors import redact
from core.ledger import initialize as initialize_ledger
from core.ledger import read_entries, record
from core.pipeline import evaluate

# Startup configuration: .env fills in whatever the process environment
# doesn't already define. Secrets live there, never in source (RULES.md).
load_dotenv()

# Hard ceiling on evaluated input, to bound cost per request (R12).
_MAX_INPUT_CHARS = int(os.environ.get("FENCELINE_MAX_INPUT_CHARS", "24000"))

_CORS_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "FENCELINE_CORS_ORIGINS", "http://localhost:5173"
    ).split(",")
    if origin.strip()
]
if "*" in _CORS_ORIGINS:
    raise ValueError("FENCELINE_CORS_ORIGINS must list explicit origins")

_RATE_LIMIT = os.environ.get("FENCELINE_RATE_LIMIT", "10/minute").strip()
if not _RATE_LIMIT:
    raise ValueError("FENCELINE_RATE_LIMIT must not be empty")

_DAILY_CAP = int(os.environ.get("FENCELINE_DAILY_CAP", "500"))
if _DAILY_CAP < 1:
    raise ValueError("FENCELINE_DAILY_CAP must be a positive integer")

_DAILY_LIMIT = f"{_DAILY_CAP}/day"
_PER_IP_LIMIT_MESSAGE = (
    f"Rate limit exceeded for this client ({_RATE_LIMIT}). Please retry later."
)
_DAILY_LIMIT_MESSAGE = (
    "This Fenceline demo has reached its daily usage limit of "
    f"{_DAILY_CAP} requests. Please try again after the daily limit resets."
)

_BACKEND_TIMEOUT = httpx.Timeout(120.0, connect=10.0)
limiter = Limiter(key_func=get_remote_address)


@asynccontextmanager
async def _lifespan(app: FastAPI):
    await asyncio.to_thread(initialize_ledger)
    app.state.http = httpx.AsyncClient(timeout=_BACKEND_TIMEOUT)
    yield
    await app.state.http.aclose()


app = FastAPI(title="Fenceline", lifespan=_lifespan)
app.state.limiter = limiter
app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)


class ChatMessage(BaseModel):
    """One message in OpenAI wire format. Extra fields ride along."""

    model_config = ConfigDict(extra="allow")

    role: str
    content: Any = None


class ChatRequest(BaseModel):
    """An OpenAI-compatible /v1/chat/completions body. Unknown fields —
    temperature, max_tokens, and friends — are kept and forwarded."""

    model_config = ConfigDict(extra="allow")

    model: str
    messages: list[ChatMessage]
    stream: bool = False


def _error(status: int, message: str, error_type: str, extra: dict | None = None) -> JSONResponse:
    """An OpenAI-shaped error body, so existing clients fail intelligibly."""
    body: dict[str, Any] = {"error": {"message": message, "type": error_type}}
    if extra:
        body.update(extra)
    return JSONResponse(status_code=status, content=body)


def _rate_limit_error(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """Keep SlowAPI rejections compatible with the OpenAI error envelope."""
    error_type = (
        "demo_usage_limit"
        if exc.detail == _DAILY_LIMIT_MESSAGE
        else "rate_limit_exceeded"
    )
    return _error(429, str(exc.detail), error_type)


app.add_exception_handler(RateLimitExceeded, _rate_limit_error)


def _backend() -> tuple[str, str | None]:
    """Resolve (base_url, api_key_env_name) for the configured mode (R8)."""
    mode = os.environ.get("FENCELINE_MODE", "openai")
    if mode == "openai":
        return "https://api.openai.com/v1", "OPENAI_API_KEY"
    if mode == "openrouter":
        return "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"
    if mode == "local":
        return os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1"), None
    raise ValueError(f"unknown FENCELINE_MODE: {mode!r}")


def _restore(text: str, restoration_map: dict[str, str]) -> str:
    """Put the real values back into the model's reply (R13)."""
    for placeholder, value in restoration_map.items():
        text = text.replace(placeholder, value)
    return text


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "mode": os.environ.get("FENCELINE_MODE", "openai")}


@app.get("/v1/ledger")
async def ledger(limit: int = 100) -> dict[str, list[dict[str, Any]]]:
    entries = await asyncio.to_thread(read_entries, min(max(limit, 1), 1000))
    return {"data": entries}


@app.post("/v1/chat/completions")
@limiter.limit(
    _DAILY_LIMIT,
    key_func=lambda: "fenceline-demo-global",
    error_message=_DAILY_LIMIT_MESSAGE,
)
@limiter.limit(_RATE_LIMIT, error_message=_PER_IP_LIMIT_MESSAGE)
async def chat_completions(body: ChatRequest, request: Request):
    if body.stream:
        return _error(400, "Streaming is not supported in Fenceline v1.",
                      "invalid_request_error")

    # The newest user message is what gets evaluated.
    user_index = next(
        (i for i in range(len(body.messages) - 1, -1, -1)
         if body.messages[i].role == "user"),
        None,
    )
    if user_index is None:
        return _error(400, "No user message to evaluate.", "invalid_request_error")
    user_text = body.messages[user_index].content
    if not isinstance(user_text, str):
        return _error(400, "Fenceline v1 evaluates text content only.",
                      "invalid_request_error")
    if len(user_text) > _MAX_INPUT_CHARS:
        return _error(413,
                      f"Input exceeds the {_MAX_INPUT_CHARS}-character ceiling (R12).",
                      "invalid_request_error")

    try:
        base_url, key_env = _backend()
    except ValueError as exc:
        return _error(500, str(exc), "configuration_error")
    api_key = os.environ.get(key_env) if key_env else None
    if key_env and not api_key:
        return _error(500, f"{key_env} is not configured.", "configuration_error")

    result = await evaluate(user_text)
    evidence = result.model_dump(mode="json")  # no raw values, by construction
    try:
        await asyncio.to_thread(record, result)
    except sqlite3.Error:
        return _error(
            500,
            "Fenceline could not record this decision; nothing was forwarded.",
            "ledger_error",
            extra={"fenceline": evidence},
        )

    if result.verdict == "BLOCK":
        # Nothing is forwarded. The prompt never left this process.
        return _error(
            403,
            "Fenceline blocked this request; it never left your network.",
            "fenceline_blocked",
            extra={"fenceline": evidence},
        )

    # Re-derive the restoration map. Redaction is deterministic, so these
    # placeholders are exactly the ones inside result.redacted_prompt.
    # This map must never be logged, persisted, or returned (R13).
    _, restoration_map = redact(user_text)

    outbound = body.model_dump(exclude_unset=True)
    outbound["messages"] = [m.model_dump(exclude_unset=True) for m in body.messages]
    outbound["messages"][user_index]["content"] = result.redacted_prompt
    outbound["stream"] = False

    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    http: httpx.AsyncClient = request.app.state.http
    try:
        response = await http.post(
            f"{base_url}/chat/completions", json=outbound, headers=headers
        )
    except httpx.HTTPError as exc:
        return _error(502, f"Backend request failed: {exc.__class__.__name__}",
                      "backend_error", extra={"fenceline": evidence})

    if response.status_code != 200:
        try:
            upstream_body = response.json()
        except ValueError:
            upstream_body = {"error": {"message": response.text,
                                       "type": "backend_error"}}
        return JSONResponse(status_code=response.status_code, content=upstream_body)

    data = response.json()
    unrestored_content: str | None = None
    for choice in data.get("choices", []):
        content = choice.get("message", {}).get("content")
        if isinstance(content, str):
            if unrestored_content is None:
                unrestored_content = content
            choice["message"]["content"] = _restore(content, restoration_map)

    data["fenceline"] = evidence
    if unrestored_content is not None:
        data["fenceline_unrestored_content"] = unrestored_content
    return data


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("FENCELINE_PORT", "8000")))
