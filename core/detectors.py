"""
Fenceline — Layer 0, the deterministic scanner.

Structured secrets have fixed shapes, so they are matched with fixed patterns:
regular expressions compiled once and run in-process. No network call, no LLM,
no third-party service (PRD §6.2, RULES.md). This layer is what makes claim 1
true — "no raw secret leaves the perimeter unredacted" — because it runs
before any outbound request exists.

Two public functions:

    scan(text)   -> list[Finding]          the evidence: what was found, where
    redact(text) -> (clean_text, mapping)  the text with every value replaced,
                                           plus {placeholder: original} so the
                                           real values can be restored in the
                                           response (R13)

Both are deterministic: the same input always produces the same findings and
the same placeholders, so scan() and redact() agree with each other. To
restore, replace each placeholder with its value:

    for placeholder, value in mapping.items():
        text = text.replace(placeholder, value)

The restoration map lives in memory for the duration of one request. It is
never logged and never written to the ledger (R13) — a `Finding` carries the
placeholder and a description, never the raw value.

PRD §6.1 lists "regex + Presidio" for this layer. Every v1 pattern (R1) has a
fixed shape, so v1 runs on the standard library alone; Presidio can be added
later as more `_PatternSpec` entries without changing either public function.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass

from core.schemas import Finding, RiskType, Severity

__all__ = ["scan", "redact"]


# --------------------------------------------------------------------------
# Validators — pure-Python checks that kill false positives regex alone can't.
# Each takes the matched string and returns True if it is a real hit.
# --------------------------------------------------------------------------

def _luhn_ok(candidate: str) -> bool:
    """True if the digits pass the Luhn checksum.

    Every real card number is issued under this checksum, so it separates
    actual card numbers from arbitrary digit runs of the same length.
    """
    digits = [int(ch) for ch in candidate if ch.isdigit()]
    total = 0
    for position, digit in enumerate(reversed(digits)):
        if position % 2 == 1:  # every second digit from the right is doubled
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


_DATE_SHAPE = re.compile(r"\d{4}[ .-]\d{1,2}[ .-]\d{1,2}|\d{1,2}[ .-]\d{1,2}[ .-]\d{4}")


def _plausible_phone(candidate: str) -> bool:
    """True if the match could really be a phone number.

    Rejects date-shaped strings (2026-07-26) and anything outside 7–15
    digits — 15 is the E.164 maximum, 7 the shortest local number.
    """
    if _DATE_SHAPE.fullmatch(candidate.strip()):
        return False
    digit_count = sum(ch.isdigit() for ch in candidate)
    return 7 <= digit_count <= 15


# --------------------------------------------------------------------------
# Pattern table — one entry per thing Layer 0 knows how to find (R1).
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class _PatternSpec:
    """Configuration for one detector. Internal plumbing only — results leave
    this module exclusively as `Finding` (RULES.md: no parallel data shapes).
    """

    label: str                                 # placeholder stem: "EMAIL" -> "[EMAIL_1]"
    human_name: str                            # what descriptions call it
    regex: re.Pattern[str]
    risk_type: RiskType
    severity: Severity
    group: int | str = 0                       # regex group holding the secret; 0 = whole match
    validator: Callable[[str], bool] | None = None


# AWS access key ID: "AKIA" + 16 uppercase alphanumerics, always (PRD §6.2).
_AWS_ACCESS_KEY = re.compile(r"\bAKIA[0-9A-Z]{16}\b")

# A secret assigned to a telltale variable name: api_key = "...", token: xyz.
# Only the value (the named group) is redacted — the variable name stays,
# so the prompt remains intelligible to the model that receives it.
_ASSIGNED_SECRET = re.compile(
    r"""\b(?:api[_-]?key|secret[_-]?key|client[_-]?secret|access[_-]?token
           |auth[_-]?token|refresh[_-]?token|secret|token|password|passwd|pwd)\b
        \s*[:=]\s*
        ["']?(?P<value>[A-Za-z0-9_\-./+=]{8,})["']?""",
    re.IGNORECASE | re.VERBOSE,
)

# Keys recognisable by a vendor prefix even with no variable name around them.
_PREFIXED_KEY = re.compile(
    r"""\b(?:
          sk-[A-Za-z0-9_\-]{16,}          # OpenAI-style secret keys
        | ghp_[A-Za-z0-9]{36}             # GitHub personal access tokens
        | github_pat_[A-Za-z0-9_]{22,}    # GitHub fine-grained tokens
        | xox[baprs]-[A-Za-z0-9\-]{10,}   # Slack tokens
        | AIza[0-9A-Za-z_\-]{35}          # Google API keys
    )\b""",
    re.VERBOSE,
)

# 13–19 digits with at most one space/dash between digits — covers 4-4-4-4
# and Amex 4-6-5 grouping. The Luhn validator does the real filtering.
_CREDIT_CARD = re.compile(r"\b\d(?:[ -]?\d){12,18}\b")

_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

# IPv4, each octet held to 0–255 by the pattern itself.
_OCTET = r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"
_IPV4 = re.compile(rf"\b(?:{_OCTET}\.){{3}}{_OCTET}\b")

# Optional country code, optional (area code), then 2–4 digit groups.
# The lookarounds stop it firing inside longer numbers, words, or decimals.
_PHONE = re.compile(
    r"""(?<![\w.+-])
        (?:\+\d{1,3}[ .-]?)?              # +1, +91
        (?:\(\d{2,4}\)[ .-]?)?            # (022)
        \d{2,5}(?:[ .-]?\d{2,5}){1,3}     # 987-654-3210, 98765 43210
        (?![\w-])""",
    re.VERBOSE,
)

# Priority order. Patterns are tried top to bottom, and a match that overlaps
# one already accepted is dropped — so the specific claim a span before the
# general (AWS key before assigned-secret, credit card and IP before phone).
_PATTERNS: list[_PatternSpec] = [
    _PatternSpec(
        label="AWS_KEY",
        human_name="AWS access key ID",
        regex=_AWS_ACCESS_KEY,
        risk_type=RiskType.SECRET,
        severity=Severity.CRITICAL,        # a live cloud credential
    ),
    _PatternSpec(
        label="API_KEY",
        human_name="API key or secret in an assignment",
        regex=_ASSIGNED_SECRET,
        risk_type=RiskType.SECRET,
        severity=Severity.HIGH,            # probable credential; name-based, so not certain
        group="value",
    ),
    _PatternSpec(
        label="API_KEY",
        human_name="Vendor-prefixed API key",
        regex=_PREFIXED_KEY,
        risk_type=RiskType.SECRET,
        severity=Severity.CRITICAL,        # vendor prefixes are near-certain live credentials
    ),
    _PatternSpec(
        label="CREDIT_CARD",
        human_name="Credit card number",
        regex=_CREDIT_CARD,
        risk_type=RiskType.PII,
        severity=Severity.HIGH,
        validator=_luhn_ok,
    ),
    _PatternSpec(
        label="EMAIL",
        human_name="Email address",
        regex=_EMAIL,
        risk_type=RiskType.PII,
        severity=Severity.MEDIUM,
    ),
    _PatternSpec(
        label="IP",
        human_name="IP address",
        regex=_IPV4,
        risk_type=RiskType.PII,
        severity=Severity.LOW,             # often infrastructure, not personal
    ),
    _PatternSpec(
        label="PHONE",
        human_name="Phone number",
        regex=_PHONE,
        risk_type=RiskType.PII,
        severity=Severity.MEDIUM,
        validator=_plausible_phone,
    ),
]


# --------------------------------------------------------------------------
# Matching — shared by scan() and redact() so the two always agree.
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class _Match:
    """One accepted hit: which spec fired, the raw value, and its span."""

    spec: _PatternSpec
    value: str
    start: int
    end: int


def _collect_matches(text: str) -> list[_Match]:
    """Run every pattern in priority order and resolve overlaps.

    A candidate is dropped if its validator rejects it or if its span
    overlaps a match already accepted by an earlier (higher-priority)
    pattern. The result is sorted by position in the text.
    """
    accepted: list[_Match] = []
    for spec in _PATTERNS:
        for hit in spec.regex.finditer(text):
            value = hit.group(spec.group)
            start, end = hit.span(spec.group)
            if spec.validator is not None and not spec.validator(value):
                continue
            if any(match.start < end and start < match.end for match in accepted):
                continue
            accepted.append(_Match(spec=spec, value=value, start=start, end=end))
    accepted.sort(key=lambda match: match.start)
    return accepted


def _assign_placeholders(matches: list[_Match]) -> list[tuple[_Match, str]]:
    """Give every match its placeholder, e.g. "[EMAIL_1]".

    Numbering is per label, in order of appearance. The same value seen
    twice gets the same placeholder, so restoration stays one-to-one.
    """
    counters: dict[str, int] = {}
    placeholder_for: dict[tuple[str, str], str] = {}
    assigned: list[tuple[_Match, str]] = []
    for match in matches:
        key = (match.spec.label, match.value)
        placeholder = placeholder_for.get(key)
        if placeholder is None:
            counters[match.spec.label] = counters.get(match.spec.label, 0) + 1
            placeholder = f"[{match.spec.label}_{counters[match.spec.label]}]"
            placeholder_for[key] = placeholder
        assigned.append((match, placeholder))
    return assigned


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------

def scan(text: str) -> list[Finding]:
    """Report every structured secret in `text` as evidence.

    One `Finding` per distinct value — the same secret pasted twice is one
    finding, one placeholder. Descriptions carry the kind and position of
    what was found, never the value itself.
    """
    findings: list[Finding] = []
    reported: set[str] = set()
    for match, placeholder in _assign_placeholders(_collect_matches(text)):
        if placeholder in reported:
            continue
        reported.add(placeholder)
        findings.append(
            Finding(
                risk_type=match.spec.risk_type,
                severity=match.spec.severity,
                detector="regex",
                description=(
                    f"{match.spec.human_name} between characters "
                    f"{match.start} and {match.end} of the original prompt"
                ),
                placeholder=placeholder,
            )
        )
    return findings


def redact(text: str) -> tuple[str, dict[str, str]]:
    """Replace every detected value with its placeholder.

    Returns the cleaned text and the restoration map {placeholder: original}.
    The map is the only place the raw values survive; it stays in memory for
    one request and must never be logged or persisted (R13).
    """
    assigned = _assign_placeholders(_collect_matches(text))
    restoration_map: dict[str, str] = {}
    redacted = text
    # Replace from the end of the text backwards so earlier spans stay valid.
    for match, placeholder in reversed(assigned):
        redacted = redacted[: match.start] + placeholder + redacted[match.end :]
        restoration_map[placeholder] = match.value
    return redacted, restoration_map
