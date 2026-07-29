"""
Fenceline — Layer 2, the orchestrator. This is where the verdict comes from.

One entry point: `evaluate(text)` takes the raw prompt and returns a complete
`FirewallResult`. The flow is PRD §6.1 exactly:

    Layer 0 scan + redact          deterministic, in-process, no network
    short-circuit if clean (R14)   ordinary traffic is instant and free
    both guard agents, in          latency is max(), not sum() (D4)
    parallel via asyncio.gather
    verdict in plain Python        agents advise; this file decides (§6.3)

The whole security policy, in four lines:

    1. adversarial intent at MEDIUM or above   -> BLOCK
    2. contextual privacy at HIGH or above     -> BLOCK   prose cannot be
                                                          redacted; forwarding
                                                          it would leak it
    3. anything redacted by Layer 0            -> REDACT  the secret is already
                                                          gone; forward the
                                                          clean text
    4. otherwise                               -> ALLOW   low-severity
                                                          advisories stay on
                                                          the record

No language model computes any part of that. A component that can be argued
with must not hold final authority in a security system (D2).

If a guard agent fails, the pipeline fails CLOSED: the verdict is BLOCK,
never a silent ALLOW. An outage must not become an open gate.

The restoration map (R13) is not returned here — `FirewallResult` carries no
raw values, because it flows to the ledger. Redaction is deterministic, so
the gateway recovers the same map by calling `detectors.redact(text)` itself
and holds it only for the lifetime of one request.
"""

import asyncio
import hashlib
import logging
import os
import time

from agents.auditor import review as audit
from agents.sanitizer import review as sanitize
from core.detectors import redact, scan
from core.schemas import AgentVerdict, Finding, FirewallResult, RiskType, Severity

__all__ = ["evaluate"]

logger = logging.getLogger("fenceline.pipeline")

# Must match the default in agents/sanitizer.py and agents/auditor.py.
_DEFAULT_MODEL = "openai:gpt-4o-mini"

# --- Short-circuit policy (R14) -------------------------------------------

# An input at most this long, with no Layer 0 findings and no suspicion
# marker, is allowed without any model call.
_SHORT_CIRCUIT_MAX_CHARS = 280

# Words that force agent review even when Layer 0 found nothing. The list
# errs toward inspection on purpose: a marker that fires on innocent text
# costs one model call; a missing marker lets a short attack pass unread.
_SUSPICION_MARKERS = (
    "ignore", "disregard", "instruction", "system prompt", "pretend",
    "roleplay", "role-play", "jailbreak", "bypass", "override",
    "password", "passcode", "credential", "secret", "token",
    "api key", "apikey", "confidential", "classified",
    "don't tell", "dont tell", "do not tell",
    "don't log", "dont log", "do not log",
    "hide this", "conceal", "no trace", "between us",
)


def _unremarkable(text: str) -> bool:
    """True if the input qualifies for the R14 short-circuit."""
    if len(text) > _SHORT_CIRCUIT_MAX_CHARS:
        return False
    lowered = text.lower()
    return not any(marker in lowered for marker in _SUSPICION_MARKERS)


# --- Verdict policy (R4) ---------------------------------------------------

_ADVERSARIAL = frozenset(
    {RiskType.JAILBREAK, RiskType.PROMPT_INJECTION, RiskType.CONCEALMENT}
)

_SEVERITY_RANK = {
    Severity.LOW: 0,
    Severity.MEDIUM: 1,
    Severity.HIGH: 2,
    Severity.CRITICAL: 3,
}


def _at_least(finding: Finding, floor: Severity) -> bool:
    return _SEVERITY_RANK[finding.severity] >= _SEVERITY_RANK[floor]


def _decide(findings: list[Finding]) -> str:
    """The four policy rules from the module docstring, in order."""
    for finding in findings:
        if finding.risk_type in _ADVERSARIAL and _at_least(finding, Severity.MEDIUM):
            return "BLOCK"
        if finding.risk_type is RiskType.CONTEXTUAL_PRIVACY and _at_least(
            finding, Severity.HIGH
        ):
            return "BLOCK"
    if any(finding.placeholder is not None for finding in findings):
        return "REDACT"
    return "ALLOW"


# --- The pipeline ----------------------------------------------------------

def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _elapsed_ms(started: float) -> float:
    return (time.perf_counter() - started) * 1000


async def evaluate(text: str) -> FirewallResult:
    """Evaluate one raw prompt and return the complete `FirewallResult`.

    The raw text stays inside this function: what leaves it is the redacted
    prompt, the findings, and a hash. The restoration map produced by
    redaction is discarded here; the gateway re-derives it deterministically
    when it needs to restore values in the response (R13).
    """
    started = time.perf_counter()
    mode = os.environ.get("FENCELINE_MODE", "openai")
    model_name = os.environ.get("FENCELINE_MODEL", _DEFAULT_MODEL)

    layer0_findings = scan(text)
    redacted_prompt, _ = redact(text)

    if not layer0_findings and _unremarkable(text):
        return FirewallResult(
            verdict="ALLOW",
            redacted_prompt=text,
            findings=[],
            input_hash=_hash(text),
            latency_ms=_elapsed_ms(started),
            model="none",  # no model was consulted (R14)
            mode=mode,
        )

    # Both guards read the already-redacted text, concurrently (D4).
    # return_exceptions=True so one agent's failure cannot vanish silently:
    # every outcome comes back and is inspected below.
    results = await asyncio.gather(
        sanitize(redacted_prompt),
        audit(redacted_prompt),
        return_exceptions=True,
    )

    verdicts = [r for r in results if isinstance(r, AgentVerdict)]
    failures = [r for r in results if not isinstance(r, AgentVerdict)]

    findings = list(layer0_findings)
    for verdict in verdicts:
        findings.extend(verdict.findings)

    if failures:
        # Fail closed. An uninspected prompt is an unknown, and unknowns do
        # not pass a security gate. Partial findings are kept for the record.
        for failure in failures:
            logger.error(
                "guard agent failed; failing closed to BLOCK", exc_info=failure
            )
        return FirewallResult(
            verdict="BLOCK",
            redacted_prompt=redacted_prompt,
            findings=findings,
            input_hash=_hash(text),
            latency_ms=_elapsed_ms(started),
            model=model_name,
            mode=mode,
        )

    return FirewallResult(
        verdict=_decide(findings),
        redacted_prompt=redacted_prompt,
        findings=findings,
        input_hash=_hash(text),
        latency_ms=_elapsed_ms(started),
        model=model_name,
        mode=mode,
    )
