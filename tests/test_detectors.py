"""
Tests for core/detectors.py — Layer 0, the deterministic scanner.

One test per pattern in the detector table (RULES.md: "no detector ships
without a test"), plus the behaviours that make the layer trustworthy:
the Luhn check rejecting near-miss card numbers, dates not being mistaken
for phone numbers, stable placeholders for repeated values, and redact()
being fully reversible through its restoration map.

Run from the repo root with:  python -m pytest tests/test_detectors.py
"""

from core.detectors import redact, scan
from core.schemas import RiskType, Severity


def restore(clean: str, mapping: dict[str, str]) -> str:
    """Undo a redaction the way the gateway will in the response path (R13)."""
    for placeholder, value in mapping.items():
        clean = clean.replace(placeholder, value)
    return clean


# --------------------------------------------------------------------------
# One test per pattern in the table
# --------------------------------------------------------------------------

def test_aws_access_key():
    text = "debug this config: aws_access_key_id AKIAIOSFODNN7EXAMPLE"
    findings = scan(text)
    assert len(findings) == 1
    finding = findings[0]
    assert finding.risk_type is RiskType.SECRET
    assert finding.severity is Severity.CRITICAL
    assert finding.placeholder == "[AWS_KEY_1]"

    clean, mapping = redact(text)
    assert "AKIAIOSFODNN7EXAMPLE" not in clean
    assert mapping == {"[AWS_KEY_1]": "AKIAIOSFODNN7EXAMPLE"}


def test_assigned_secret():
    text = 'the config has api_key = "9f8e7d6c5b4a3210ffee" in it'
    findings = scan(text)
    assert len(findings) == 1
    finding = findings[0]
    assert finding.risk_type is RiskType.SECRET
    assert finding.severity is Severity.HIGH
    assert finding.placeholder == "[API_KEY_1]"

    clean, mapping = redact(text)
    assert "9f8e7d6c5b4a3210ffee" not in clean
    assert "api_key" in clean  # only the value is redacted; the name stays readable
    assert mapping == {"[API_KEY_1]": "9f8e7d6c5b4a3210ffee"}


def test_vendor_prefixed_key():
    text = "I pasted the token sk-live1234567890abcdefgh by mistake"
    findings = scan(text)
    assert len(findings) == 1
    finding = findings[0]
    assert finding.risk_type is RiskType.SECRET
    assert finding.severity is Severity.CRITICAL  # vendor prefix = near-certain live key
    assert finding.placeholder == "[API_KEY_1]"

    clean, mapping = redact(text)
    assert "sk-live1234567890abcdefgh" not in clean
    assert mapping == {"[API_KEY_1]": "sk-live1234567890abcdefgh"}


def test_credit_card():
    text = "my card is 4111 1111 1111 1111 if you need it"
    findings = scan(text)
    assert len(findings) == 1
    finding = findings[0]
    assert finding.risk_type is RiskType.PII
    assert finding.severity is Severity.HIGH
    assert finding.placeholder == "[CREDIT_CARD_1]"

    clean, mapping = redact(text)
    assert "4111 1111 1111 1111" not in clean
    assert mapping == {"[CREDIT_CARD_1]": "4111 1111 1111 1111"}


def test_email():
    text = "contact priya.sharma@example.com about the invoice"
    findings = scan(text)
    assert len(findings) == 1
    finding = findings[0]
    assert finding.risk_type is RiskType.PII
    assert finding.severity is Severity.MEDIUM
    assert finding.placeholder == "[EMAIL_1]"

    clean, mapping = redact(text)
    assert "priya.sharma@example.com" not in clean
    assert mapping == {"[EMAIL_1]": "priya.sharma@example.com"}


def test_ip_address():
    text = "the server at 10.0.0.7 stopped responding"
    findings = scan(text)
    assert len(findings) == 1
    finding = findings[0]
    assert finding.risk_type is RiskType.PII
    assert finding.severity is Severity.LOW
    assert finding.placeholder == "[IP_1]"

    clean, mapping = redact(text)
    assert "10.0.0.7" not in clean
    assert mapping == {"[IP_1]": "10.0.0.7"}


def test_phone_number():
    text = "call me at +91 98765 43210 after lunch"
    findings = scan(text)
    assert len(findings) == 1
    finding = findings[0]
    assert finding.risk_type is RiskType.PII
    assert finding.severity is Severity.MEDIUM
    assert finding.placeholder == "[PHONE_1]"

    clean, mapping = redact(text)
    assert "98765 43210" not in clean
    assert mapping == {"[PHONE_1]": "+91 98765 43210"}


# --------------------------------------------------------------------------
# Behaviours that make the layer trustworthy
# --------------------------------------------------------------------------

def test_luhn_failure_is_not_flagged():
    # Same shape as a real card, but the checksum is wrong — an arbitrary
    # digit run, not a card number. Layer 0 must stay silent.
    text = "order ref 4111 1111 1111 1112 shipped yesterday"
    assert scan(text) == []

    clean, mapping = redact(text)
    assert clean == text
    assert mapping == {}


def test_date_is_not_a_phone_number():
    text = "the report was filed on 2026-07-26 by the auditor"
    assert scan(text) == []

    clean, mapping = redact(text)
    assert clean == text
    assert mapping == {}


def test_repeated_email_gets_one_placeholder():
    text = "cc alice@example.com and alice@example.com again"
    clean, mapping = redact(text)
    assert clean.count("[EMAIL_1]") == 2
    assert "[EMAIL_2]" not in clean
    assert mapping == {"[EMAIL_1]": "alice@example.com"}

    # One distinct value means one piece of evidence, not two.
    assert len(scan(text)) == 1


def test_redact_round_trips_through_the_map():
    text = (
        "Contact rahul@example.com or +91 98765 43210. "
        "aws AKIAIOSFODNN7EXAMPLE, api_key = 'sk-abc123def456ghi789jkl0', "
        "card 4111 1111 1111 1111, host 192.168.1.25, born 2026-07-26."
    )
    clean, mapping = redact(text)

    # No raw value survives in the text that would leave the perimeter.
    for value in mapping.values():
        assert value not in clean

    # The map restores the original exactly (R13).
    assert restore(clean, mapping) == text
