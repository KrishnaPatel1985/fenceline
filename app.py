"""Fenceline's unprivileged Streamlit client."""

import os
from typing import Any

import httpx
import streamlit as st


API_BASE_URL = os.environ.get("FENCELINE_API_URL", "http://localhost:8000").rstrip("/")
DEFAULT_MODEL = os.environ.get("FENCELINE_CLIENT_MODEL", "gpt-4o-mini")
REQUEST_TIMEOUT = httpx.Timeout(120.0, connect=10.0)
SEVERITY_ICONS = {
    "CRITICAL": "🔴",
    "HIGH": "🟠",
    "MEDIUM": "🟡",
    "LOW": "🔵",
}
PLACEHOLDER_KINDS = {
    "[AWS_KEY_": "AWS access key",
    "[API_KEY_": "API key",
    "[EMAIL_": "email address",
    "[PHONE_": "phone number",
    "[CREDIT_CARD_": "credit card number",
    "[IP_": "IP address",
}
RISK_KINDS = {
    "secret": "secret",
    "pii": "personal data",
    "contextual_privacy": "contextual private information",
    "jailbreak": "jailbreak attempt",
    "prompt_injection": "prompt injection",
    "concealment": "concealment attempt",
}


def completion_url(base_url: str) -> str:
    """Accept either a provider base URL or a full chat-completions URL."""
    if base_url.endswith("/chat/completions"):
        return base_url
    if base_url.endswith("/v1"):
        return f"{base_url}/chat/completions"
    return f"{base_url}/v1/chat/completions"


def post_chat(
    base_url: str,
    model: str,
    messages: list[dict[str, str]],
) -> tuple[int, dict[str, Any]]:
    """Send an ordinary OpenAI-compatible HTTP request."""
    try:
        response = httpx.post(
            completion_url(base_url),
            json={"model": model, "messages": messages, "stream": False},
            timeout=REQUEST_TIMEOUT,
        )
    except httpx.HTTPError as exc:
        return 0, {
            "error": {
                "message": f"Could not reach the API: {exc.__class__.__name__}",
                "type": "connection_error",
            }
        }

    try:
        payload = response.json()
    except ValueError:
        payload = {
            "error": {
                "message": response.text or "The API returned a non-JSON response.",
                "type": "invalid_response",
            }
        }
    if not isinstance(payload, dict):
        payload = {
            "error": {
                "message": "The API returned an unexpected response shape.",
                "type": "invalid_response",
            }
        }
    return response.status_code, payload


def error_message(payload: dict[str, Any]) -> str:
    error = payload.get("error", {})
    if isinstance(error, dict):
        return str(error.get("message", "The request failed."))
    return str(error or "The request failed.")


def assistant_text(payload: dict[str, Any]) -> str | None:
    choices = payload.get("choices", [])
    if not isinstance(choices, list) or not choices:
        return None
    first = choices[0]
    if not isinstance(first, dict):
        return None
    message = first.get("message", {})
    if not isinstance(message, dict):
        return None
    content = message.get("content")
    return content if isinstance(content, str) else None


def unrestored_assistant_text(payload: dict[str, Any]) -> str | None:
    content = payload.get("fenceline_unrestored_content")
    return content if isinstance(content, str) else None


def evidence_from(payload: dict[str, Any]) -> dict[str, Any]:
    evidence = payload.get("fenceline", {})
    return evidence if isinstance(evidence, dict) else {}


def findings_from(evidence: dict[str, Any]) -> list[dict[str, Any]]:
    findings = evidence.get("findings", [])
    if not isinstance(findings, list):
        return []
    return [finding for finding in findings if isinstance(finding, dict)]


def finding_label(finding: dict[str, Any]) -> str:
    risk_type = str(finding.get("risk_type", "unknown")).replace("_", " ").title()
    severity = str(finding.get("severity", "unknown")).upper()
    icon = SEVERITY_ICONS.get(severity, "⚪")
    return f"{icon} {severity} · {risk_type}"


def render_finding(finding: dict[str, Any], expanded: bool = False) -> None:
    detector = str(finding.get("detector", "unknown"))
    with st.expander(finding_label(finding), expanded=expanded):
        st.markdown(f"**Detector:** `{detector}`")
        st.write(finding.get("description", "No description provided."))
        placeholder = finding.get("placeholder")
        if placeholder:
            st.markdown(f"**Replacement:** `{placeholder}`")


def render_metrics(evidence: dict[str, Any]) -> None:
    verdict = evidence.get("verdict")
    latency = evidence.get("latency_ms")
    metric_columns = st.columns(4)
    metric_columns[0].metric("Verdict", str(verdict or "Unknown"))
    metric_columns[1].metric("Findings", len(findings_from(evidence)))
    metric_columns[2].metric(
        "Latency", f"{latency:.1f} ms" if isinstance(latency, (int, float)) else "—"
    )
    metric_columns[3].metric("Mode", str(evidence.get("mode", "—")))


def finding_kind(finding: dict[str, Any]) -> str:
    placeholder = finding.get("placeholder")
    if isinstance(placeholder, str):
        for prefix, label in PLACEHOLDER_KINDS.items():
            if placeholder.startswith(prefix):
                return label
    risk_type = str(finding.get("risk_type", "unknown"))
    return RISK_KINDS.get(risk_type, risk_type.replace("_", " "))


def protection_summary(findings: list[dict[str, Any]]) -> str:
    count = len(findings)
    noun = "item" if count == 1 else "items"
    kinds = list(dict.fromkeys(finding_kind(finding) for finding in findings))
    return f"Protected {count} {noun} before sending · {', '.join(kinds)}"


def render_protection_notification(message: dict[str, Any]) -> None:
    protection = message.get("protection")
    if not isinstance(protection, dict):
        return
    evidence = protection.get("evidence")
    if not isinstance(evidence, dict):
        return
    findings = findings_from(evidence)
    if not findings:
        return

    with st.status(
        protection_summary(findings),
        state="complete",
        expanded=False,
    ):
        left, right = st.columns(2)
        left.caption("Would have been sent")
        left.code(
            str(protection.get("original", "")),
            language=None,
            wrap_lines=True,
        )
        right.caption("Actually sent")
        sent = protection.get("sent")
        if isinstance(sent, str):
            right.code(sent, language=None, wrap_lines=True)
        else:
            right.info("Outbound text unavailable.")

        latency = evidence.get("latency_ms")
        metrics = st.columns(3)
        metrics[0].metric("Verdict", str(evidence.get("verdict", "Unknown")))
        metrics[1].metric(
            "Latency",
            f"{latency:.1f} ms"
            if isinstance(latency, (int, float))
            else "—",
        )
        metrics[2].metric("Mode", str(evidence.get("mode", "—")))

        for finding in findings:
            with st.container(border=True):
                st.markdown(f"**{finding_label(finding)}**")
                st.caption(f"Detector: {finding.get('detector', 'unknown')}")
                st.write(finding.get("description", "No description provided."))


def set_latest_evidence(
    original: str,
    evidence: dict[str, Any],
    toggle_on: bool,
    source: str,
) -> None:
    redacted = evidence.get("redacted_prompt")
    latest = {
        "original": original,
        "sent": redacted if isinstance(redacted, str) else None,
        "toggle_on": toggle_on,
        "evidence": evidence,
    }
    st.session_state.latest = latest
    if source == "chat":
        st.session_state.latest_chat = latest


def record_session_request(evidence: dict[str, Any]) -> None:
    latency = evidence.get("latency_ms")
    st.session_state.session_ledger.append(
        {
            "verdict": evidence.get("verdict"),
            "latency_ms": latency if isinstance(latency, (int, float)) else None,
        }
    )


def render_side_panel() -> None:
    st.sidebar.header("Ledger")
    st.sidebar.caption("This session only")
    entries = st.session_state.session_ledger
    blocked = sum(entry["verdict"] == "BLOCK" for entry in entries)
    latencies = [
        entry["latency_ms"]
        for entry in entries
        if isinstance(entry["latency_ms"], (int, float))
    ]
    average_latency = sum(latencies) / len(latencies) if latencies else None
    ledger_columns = st.sidebar.columns(3)
    ledger_columns[0].metric("Requests", len(entries))
    ledger_columns[1].metric("Blocked", blocked)
    ledger_columns[2].metric(
        "Avg latency",
        f"{average_latency:.0f} ms" if average_latency is not None else "—",
    )

    st.sidebar.divider()
    st.sidebar.subheader("Latest findings")
    latest = st.session_state.get("latest")
    if not latest:
        st.sidebar.caption("Send or inspect text to see findings.")
        return

    evidence = latest["evidence"]
    if not latest["toggle_on"]:
        st.sidebar.info("OFF · Safe counterfactual view")

    findings = findings_from(evidence)
    if not findings:
        st.sidebar.caption("No findings.")
    for finding in findings:
        with st.sidebar.expander(finding_label(finding)):
            st.write(finding.get("description", "No description provided."))
            st.caption(f"Detector: {finding.get('detector', 'unknown')}")


def initialize_state() -> None:
    if "display_messages" not in st.session_state:
        st.session_state.display_messages = []
    if "wire_messages" not in st.session_state:
        st.session_state.wire_messages = []
    if "latest" not in st.session_state:
        st.session_state.latest = None
    if "latest_chat" not in st.session_state:
        st.session_state.latest_chat = None
    if "session_ledger" not in st.session_state:
        st.session_state.session_ledger = []


def chat_tab(model: str) -> None:
    protection = st.toggle("Protection", value=True)
    if protection:
        st.caption("ON · Messages pass through Fenceline before they reach the model.")
    else:
        st.caption(
            "OFF · Counterfactual demo: raw text is shown as what would have "
            "left, but Fenceline still protects every request."
        )

    for message in st.session_state.display_messages:
        with st.chat_message(message["role"]):
            if message.get("blocked"):
                st.error(message["content"])
                st.markdown("**Nothing was forwarded.**")
                for finding in message.get("findings", []):
                    render_finding(finding)
            elif message.get("error"):
                st.error(message["content"])
            else:
                render_protection_notification(message)
                st.markdown(message["content"])

    prompt = st.chat_input("Message the model")
    if not prompt:
        return

    st.session_state.display_messages.append({"role": "user", "content": prompt})
    outbound_messages = [
        dict(message) for message in st.session_state.wire_messages
    ]
    outbound_messages.append({"role": "user", "content": prompt})

    with st.spinner("Checking and sending…"):
        status, payload = post_chat(API_BASE_URL, model, outbound_messages)

    evidence = evidence_from(payload)
    record_session_request(evidence)
    set_latest_evidence(prompt, evidence, protection, source="chat")

    if status == 403:
        st.session_state.display_messages[-1]["not_forwarded"] = True
        findings = findings_from(evidence)
        reason = error_message(payload)
        st.session_state.display_messages.append(
            {
                "role": "assistant",
                "content": reason,
                "blocked": True,
                "findings": findings,
            }
        )
    elif status < 200 or status >= 300:
        st.session_state.display_messages[-1]["not_forwarded"] = True
        st.session_state.display_messages.append(
            {
                "role": "assistant",
                "content": error_message(payload),
                "error": True,
            }
        )
    else:
        reply = assistant_text(payload)
        unrestored_reply = unrestored_assistant_text(payload)
        redacted_prompt = evidence.get("redacted_prompt")
        if (
            reply is None
            or unrestored_reply is None
            or not isinstance(redacted_prompt, str)
        ):
            st.session_state.display_messages.append(
                {
                    "role": "assistant",
                    "content": (
                        "The API response did not contain complete safe "
                        "conversation metadata."
                    ),
                    "error": True,
                }
            )
        else:
            st.session_state.display_messages.append(
                {
                    "role": "assistant",
                    "content": reply,
                    "protection": {
                        "original": prompt,
                        "sent": redacted_prompt,
                        "evidence": evidence,
                    },
                }
            )
            st.session_state.wire_messages.extend(
                [
                    {"role": "user", "content": redacted_prompt},
                    {"role": "assistant", "content": unrestored_reply},
                ]
            )
    st.rerun()


def inspect_tab(model: str) -> None:
    st.caption("Submit text through Fenceline and inspect its complete HTTP evidence.")
    text = st.text_area(
        "Text to inspect",
        height=180,
        placeholder="Paste a prompt, document excerpt, or message…",
    )
    if not st.button("Inspect text", type="primary", disabled=not text.strip()):
        return

    with st.spinner("Inspecting…"):
        status, payload = post_chat(
            API_BASE_URL,
            model,
            [{"role": "user", "content": text}],
        )

    evidence = evidence_from(payload)
    record_session_request(evidence)
    set_latest_evidence(text, evidence, True, source="inspect")
    verdict = evidence.get("verdict")

    if status == 403:
        st.error(error_message(payload))
        st.markdown("**Nothing was forwarded.**")
    elif status < 200 or status >= 300:
        st.error(error_message(payload))
    elif verdict == "REDACT":
        st.warning("REDACT · Protected text was forwarded.")
    elif verdict == "ALLOW":
        st.success("ALLOW · Text was forwarded.")
    elif not evidence:
        st.warning("The response did not include Fenceline evidence.")

    if evidence:
        render_metrics(evidence)

        st.subheader("Finding report")
        findings = findings_from(evidence)
        if not findings:
            st.info("No findings.")
        for finding in findings:
            render_finding(finding, expanded=True)

        with st.expander("Evaluation metadata"):
            st.markdown(f"**Input hash:** `{evidence.get('input_hash', '—')}`")
            st.markdown(f"**Model:** `{evidence.get('model', '—')}`")
            st.markdown(f"**Mode:** `{evidence.get('mode', '—')}`")


st.set_page_config(
    page_title="Fenceline",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)
initialize_state()

st.title("Fenceline")
st.caption("An HTTP checkpoint between your application and its model.")
model_name = st.sidebar.text_input("Model", value=DEFAULT_MODEL).strip() or DEFAULT_MODEL

chat, inspect = st.tabs(["Chat", "Inspect"])
with chat:
    chat_tab(model_name)
with inspect:
    inspect_tab(model_name)

render_side_panel()
