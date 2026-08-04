# Fenceline

An OpenAI-compatible HTTP checkpoint that redacts recognized secrets, evaluates adversarial intent, and records reviewable evidence before a prompt reaches a model.

| Metric | Measured result |
|---|---:|
| Detection rate | 73.8% |
| False-positive rate | 8.2% |
| p50 latency | 1,348 ms |
| p95 latency | 3,343 ms |

<!-- Demo recording placeholder: add a GIF or video URL here. -->

**Live demo:** [https://fenceline-nine.vercel.app](https://fenceline-nine.vercel.app)

_Measured on the 150 labeled prompts in `evals/dataset.jsonl`. No LLM Guard comparison has been run._

## Adopt it in one line

Change your OpenAI client's base URL to Fenceline; change nothing else.

## Quickstart

### 1. Clone and configure

```bash
git clone https://github.com/KrishnaPatel1985/fenceline.git
cd fenceline
cp .env.example .env
```

Set `OPENAI_API_KEY` in `.env`. `FENCELINE_MODEL` selects the model used by the two guard agents; the model in each client request still selects the downstream model.

### 2. Run with Docker Compose

```bash
docker compose up
```

Compose builds the gateway, loads `.env`, and stores its ledger in a named volume. The gateway is then available at `http://localhost:8000/v1`.

### 3. Or run locally

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements-dev.txt
uvicorn api.main:app --host 0.0.0.0 --port 8000
```

On Windows, activate the environment with `venv\Scripts\activate`.

Run the retained Streamlit prototype in a second terminal:

```bash
streamlit run app.py
```

Run the evaluation, optionally using a small subset first:

```bash
python evals/run_eval.py --limit 20
python evals/run_eval.py
```

## Frontend clients

The current UI is the React application in `frontend/`. It replaced `app.py`, the original Streamlit prototype, without requiring any backend changes: both are unprivileged clients that communicate with Fenceline exclusively over HTTP. The prototype is retained alongside the React frontend as evidence of that separation.

## Architecture

```text
Incoming prompt
      |
      v
Layer 0: deterministic scan and redaction
      |
      +---- clean, short, unremarkable ----> ALLOW
      |
      v
Layer 1: Sanitizer + Auditor, concurrently
      |
      v
Layer 2: deterministic Python verdict
      |
      v
SQLite evidence ledger
      |
      +---- BLOCK  ----> nothing forwarded
      |
      +---- ALLOW / REDACT ----> downstream model
```

### Layer 0 — deterministic detection

Fixed patterns scan for supported credentials and structured personal data. Matches are replaced with placeholders such as `[AWS_KEY_1]` in-process, without an LLM or network call.

### Layer 1 — contextual review

Two guard agents inspect the already-redacted text in parallel. The Sanitizer looks for contextual private information; the Auditor looks for jailbreaks, prompt injection, and concealment.

Redaction happens first so a credential recognized by Layer 0 reaches neither Fenceline's guard models nor the downstream model. The temporary restoration map remains in memory for one request and is never written to a model or the ledger.

### Layer 2 — deterministic authority

The agents produce findings, not decisions. Plain Python combines those findings into `ALLOW`, `REDACT`, or `BLOCK`. Agent failure closes the gate with `BLOCK`.

The SQLite ledger records a timestamp, input hash, finding types, verdict, latency, model, and mode. It does not record prompts, secret values, finding descriptions, placeholders, or restoration maps.

## Limitations

Fenceline is a v1 project, not a production-hardened security boundary.

### Measured gaps

- 5 of 15 self-attacks bypassed the guards.
- 13 of 50 malicious prompts were missed.
- 7 of 35 hard negatives were over-blocked.
- A real over-blocking case was found by hand that the 35 hard negatives do not cover, so the false-positive rate understates real-world over-blocking.
- `MODE=local` exists but is untested by the author.
- The evaluation set is small and project-authored. The reported numbers should not be generalized beyond it.
- LLM Guard was not run as a baseline, so this project makes no comparative performance claim.

### Scope

- Only the newest user message is evaluated. Earlier conversation turns are forwarded as supplied.
- Message content must be text.
- Non-English behavior has not been evaluated.
- Layer 0 recognizes only the credential and personal-data formats represented by its maintained patterns.
- Guard agents still read attacker-controlled text and can be manipulated despite delimiting and structured output.

### Not implemented

- Streaming is not supported.
- Output-side scanning is not implemented.
- Tool and function-call authorization is not implemented.

## Threat model

### What Fenceline is intended to defend against

- Accidental exposure of supported credentials and structured personal data in the newest user message.
- Contextual private information such as confidential business facts that fixed patterns cannot identify.
- Jailbreak attempts, prompt injection, and requests to conceal activity.
- A missing audit trail for evaluated AI traffic: each completed evaluation produces a metadata-only ledger row.

### What it does not defend against

- A determined insider deliberately encoding or transforming data to evade the detectors.
- Secret formats that Layer 0 does not recognize.
- Novel adversarial phrasing the guard agents fail to identify.
- Attacks or private data in earlier conversation turns.
- Unsafe content generated by the downstream model.
- Malicious tool calls, function calls, or actions taken after forwarding.
- Compromise of the Fenceline host, its environment, or its configured model provider.
- Production concerns such as multi-tenancy, authentication, authorization, rate limiting, and operational hardening.

## Hosted demo disclosure

The live demo is available at [https://fenceline-nine.vercel.app](https://fenceline-nine.vercel.app).

The hosted demo runs against a third-party API. Some free tiers permit training on submitted prompts — which is precisely the risk this project addresses. That is why redaction is deterministic and occurs before any outbound call: what reaches the provider has already been sanitized. Do not paste real credentials. Self-host with `MODE=local` to remove the third party entirely.

The demo backend sleeps after inactivity, so the first request may take up to a minute. Its free tier has no persistent disk, so the ledger resets whenever the backend restarts.

## From GuardGemma to Fenceline

[GuardGemma](https://github.com/KrishnaPatel1985/GuardGemma) was the single-file Gemma 4 hackathon prototype. Fenceline replaces the model-bound prototype with a model-agnostic HTTP gateway: deterministic redaction before agent inspection, two specialized guard agents, a plain-Python final verdict, round-trip restoration, a metadata-only SQLite ledger, and a reproducible labeled evaluation.

## License

Fenceline is licensed under the MIT License. See [LICENSE](LICENSE).
