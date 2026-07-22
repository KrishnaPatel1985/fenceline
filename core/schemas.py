"""
Fenceline — the data contract.

Every other file in the project speaks in these shapes. Detectors produce
`Finding`s; the guard agents return `AgentVerdict`s; the orchestrator emits one
`FirewallResult`. Defining them once, here, is what keeps the whole system
consistent (RULES.md: "Never invent parallel data shapes").

This file is pure data. No network, no LLM, no logic — only the models and the
two enums they are built from.

Security note: a `Finding` never holds a raw secret value. It records *what kind*
of thing was found and the placeholder that replaced it, never the value itself.
The real values live only in an in-memory restoration map during a single request
and are never written to any model that could reach the ledger.
"""

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class Severity(str, Enum):
    """How serious a single finding is. Drives the final verdict."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class RiskType(str, Enum):
    """The category of a finding — which of Fenceline's concerns it belongs to."""

    # Layer 0 — deterministic pattern matching (core/detectors.py)
    SECRET = "secret"                          # API keys / credentials: AWS, generic tokens
    PII = "pii"                                # structured personal data: email, phone, credit card, IP

    # Layer 1 — Sanitizer agent (private information with no fixed pattern)
    CONTEXTUAL_PRIVACY = "contextual_privacy"  # names in sensitive framing, internal codenames, confidential facts

    # Layer 1 — Auditor agent (adversarial intent)
    JAILBREAK = "jailbreak"                    # an attempt to make the model ignore its rules
    PROMPT_INJECTION = "prompt_injection"      # instructions smuggled inside content the model reads
    CONCEALMENT = "concealment"                # instructions to hide activity from a person or system


class Finding(BaseModel):
    """One thing that was detected in a prompt.

    The atomic unit of evidence. Findings from every layer share this shape so
    the orchestrator can merge them and the ledger can record them uniformly.
    """

    risk_type: RiskType                        # which category this belongs to
    severity: Severity                         # how serious it is
    detector: str                              # what raised it: "regex", "presidio", "sanitizer", "auditor"
    description: str                            # plain-English account of what was found — safe to log, never the raw value
    placeholder: str | None = None             # the redaction token that replaced the value, e.g. "[EMAIL_1]"; None if nothing was redacted


class AgentVerdict(BaseModel):
    """What one guard agent (Sanitizer or Auditor) returns.

    Agents *advise*; they do not decide. Each returns the findings it saw plus a
    short rationale. The deterministic orchestrator turns these into the verdict.
    """

    findings: list[Finding] = Field(default_factory=list)  # what this agent found; empty means it found nothing
    reasoning: str = ""                                    # the agent's brief rationale, kept for the audit trail


class FirewallResult(BaseModel):
    """The complete outcome of evaluating one prompt — the object the pipeline returns.

    Carries the deterministic verdict, the text safe to forward, all merged
    findings, and the metadata the ledger records (R6).
    """

    verdict: Literal["ALLOW", "REDACT", "BLOCK"]           # the single deterministic decision (R4)
    redacted_prompt: str                                   # the cleaned text safe to forward (R5)
    findings: list[Finding] = Field(default_factory=list)  # every finding, merged from all layers
    input_hash: str                                        # hash of the original input — identifies it in the ledger without storing it
    latency_ms: float                                      # how long the evaluation took
    model: str                                             # the model that was used, e.g. "gemma-4", "gpt-4o-mini"
    mode: str                                              # the backend: "local", "openai", or "openrouter"
