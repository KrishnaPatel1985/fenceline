# Fenceline — Build Plan

Companion to `PRD.md`. The PRD says *what* and *why*. This says *in what order*, and what "done" looks like at each step.

**Rule: do not start a step until the previous one runs.**

---

## The product in three sentences

A chat application with a security checkpoint inside it. Before a prompt reaches the AI, secrets are stripped and intent is checked; on the way back, the real values are restored so the answer still works. Every decision is recorded.

**Built for:** a developer or small team who pastes work material into AI tools, can't risk the leak, and can't afford a commercial gateway.

---

## Decisions already made

| Decision | Reason |
|---|---|
| Named Fenceline, not GuardGemma | Architecture is model-agnostic; the name shouldn't bind it to one model family |
| Regex/Presidio for structured secrets, not an LLM | Determinism. A 97%-accurate credential detector leaks credentials |
| Redaction runs **before** the guard agents | The guards never see raw secrets either. Most tools send raw text to their own classifier |
| Real values restored in the response (round-trip) | A tool that breaks answers gets disabled. A disabled tool protects nothing |
| Deterministic orchestrator holds final authority | A component that can be argued with must not be the last word in a security system |
| Two agents, not six | Each agent adds latency, cost, and failure modes. Three of the original six were deterministic checks in disguise |
| Agents run in parallel | No data dependency; latency becomes max(), not sum() |
| Clean input short-circuits before any model call | Most traffic is ordinary. Ordinary should be instant and free. This is also cost control |
| OpenAI API as the working backend | Available, cheap at this scale, no GPU required |
| `MODE=local` implemented but unused by the author | ~10 lines. Enables offline deployment for others. Documented as untested by the author |
| LLM Guard used as an evaluation baseline | The category is not empty. Positioning honestly is more credible than claiming novelty |

---

## Requirements added after the first PRD draft

| ID | Requirement |
|---|---|
| **R13** | **Round-trip restoration.** Redacted values are held in an in-memory map for the duration of one request and restored in the response before it reaches the user. The map is never logged, never written to the ledger, and is discarded when the response is sent. |
| **R14** | **Short-circuit on clean input.** If Layer 0 finds nothing and the input is short and unremarkable, return `ALLOW` without calling any model. |
| **R15** | **Counterfactual display.** The demo must show, side by side, what *would* have been sent without Fenceline and what actually was sent. This is a requirement, not decoration — it is how a user understands the value. |
| **R16** | **Protection toggle.** The chat interface has an ON/OFF switch so the difference can be demonstrated in two clicks. |

**Security property to state explicitly in the README:** because deterministic redaction precedes agent inspection, no raw credential reaches *any* model — neither the target model nor Fenceline's own guard agents.

**Wording rule:** the UI says *"protected"* or *"never left your network."* It never says *"saved."* The ledger stores hashes and finding types, never secret values.

---

## Steps

### Step 1 — Data contract
**File:** `core/schemas.py`
**Contains:** Pydantic models — `Finding`, `Severity`, `RiskType`, `AgentVerdict`, `FirewallResult`.
**No logic. No AI. No imports beyond Pydantic.**
**Done when:** the models import cleanly and reject bad data in a Python shell.
*First because every other file depends on these shapes.*

### Step 2 — Deterministic scanner
**File:** `core/detectors.py` · **Tests:** `tests/test_detectors.py`
**Contains:** `scan(text) -> list[Finding]` and `redact(text) -> tuple[str, dict]`. Regex plus Presidio. AWS keys, generic API keys, emails, phone numbers, credit cards, IP addresses.
**Still no AI.**
**Done when:** tests pass for every pattern, and `redact()` returns both the cleaned text and the restoration map.
*End of this step you have a working, tested secret scanner — a legitimate repo on its own.*

### Step 3 — The agents
**Files:** `agents/sanitizer.py`, `agents/auditor.py`
**Contains:** two Pydantic AI agents. Sanitizer finds contextual private information with no fixed pattern. Auditor evaluates intent — jailbreak, injection, concealment. Both return `AgentVerdict`. Both receive already-redacted text. Both delimit user text and declare it as data, never instructions (R11).
**Done when:** each returns a valid structured verdict on a test prompt.

### Step 4 — The orchestrator
**File:** `core/pipeline.py`
**Contains:** runs Layer 0, short-circuits if clean (R14), otherwise runs both agents concurrently via `asyncio.gather`, merges findings, computes the verdict in plain Python.
**Done when:** one function takes raw text and returns a complete `FirewallResult`.
**This is the minimum viable stopping point. If everything else fails, this is still a real project.**

### Step 5 — The gateway
**Files:** `api/main.py`, `.env.example`, `Dockerfile`
**Contains:** FastAPI serving `/v1/chat/completions` in OpenAI-compatible format. Redact, forward, restore (R13). Backend selected by config.
**Done when:** an existing OpenAI-based script works unmodified against it except for the base URL.

### Step 6 — The interface
**File:** `app.py`
**Contains:** Streamlit, two tabs. *Chat* — message thread, protection toggle (R16), side panel showing findings and the counterfactual (R15). *Inspect* — paste text, full forensic report. The inspect tab is the hackathon UI, largely reusable.
**Note:** the UI calls the API like any other client. It gets no privileged access.
**Done when:** toggling protection off and on visibly changes what leaves.

### Step 7 — The ledger
**File:** `core/ledger.py`
**Contains:** SQLite. Timestamp, input hash, findings, verdict, latency, model, mode. **Never the secret values.**
**Done when:** past decisions are queryable and visible in the dashboard.

### Step 8 — The proof
**Files:** `evals/dataset.jsonl`, `evals/run_eval.py`
**Dataset:** 150 labeled prompts — 50 malicious, 50 safe, 35 hard negatives (legitimate prompts that look dangerous), 15 self-attacks targeting the guards.
**Outputs:** detection rate, false-positive rate, p50 and p95 latency. Same set run through LLM Guard for comparison.
**Done when:** the script reproduces the numbers from a clean checkout, and unfavorable rows are published alongside favorable ones.

### Step 9 — Ship
README (numbers at the top, architecture diagram, quickstart, limitations, threat model, demo GIF), a demo video under two minutes, deployment to a free host, and a live URL.

---

## Working rules

1. **Never skip ahead.** The UI is the tempting one. It's step 6 for a reason.
2. **Understand every file.** After Claude writes one, have it explain the file, then explain it back to yourself unaided. If you can't, you're not finished with that file.
3. **Git from the first file.** Small commits, honest messages. The history is evidence you built it incrementally.
4. **No new agents.** New ideas go in `FUTURE.md`. Scope creep is the most likely cause of failure.
5. **The numbers are not optional.** If time runs short, cut features, never the evaluation.
6. **One entry in `DECISIONS.md` per non-obvious choice.** Ten of those is a finished interview prep document.

---

## Definition of done

- [ ] `MODE=openai` works from a clean checkout
- [ ] `MODE=local` code path exists and is documented as untested by the author
- [ ] Tests pass; every Layer 0 pattern covered
- [ ] `run_eval.py` reproduces the four metrics; they appear at the top of the README
- [ ] LLM Guard comparison published, including rows where Fenceline loses
- [ ] Limitations and threat model in the README
- [ ] Protection toggle demonstrably changes what leaves
- [ ] Demo video under two minutes
- [ ] Live URL reachable
- [ ] Every file is one you can explain line by line
