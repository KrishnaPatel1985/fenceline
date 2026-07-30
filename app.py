"""Fenceline's unprivileged Streamlit client."""

import os
from typing import Any

import httpx
import streamlit as st


API_BASE_URL = os.environ.get("FENCELINE_API_URL", "http://localhost:8000").rstrip("/")
UNPROTECTED_API_BASE_URL = os.environ.get(
    "FENCELINE_UNPROTECTED_API_URL", ""
).rstrip("/")
UNPROTECTED_API_KEY = os.environ.get("FENCELINE_UNPROTECTED_API_KEY", "")
DEFAULT_MODEL = os.environ.get("FENCELINE_CLIENT_MODEL", "gpt-4o-mini")
REQUEST_TIMEOUT = httpx.Timeout(120.0, connect=10.0)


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
    api_key: str = "",
) -> tuple[int, dict[str, Any]]:
    """Send an ordinary OpenAI-compatible HTTP request."""
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        response = httpx.post(
            completion_url(base_url),
            json={"model": model, "messages": messages, "stream": False},
            headers=headers,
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


def evidence_from(payload: dict[str, Any]) -> dict[str, Any]:
    evidence = payload.get("fenceline", {})
    return evidence if isinstance(evidence, dict) else {}


def findings_from(evidence: dict[str, Any]) -> list[dict[str, Any]]:
    findings = evidence.get("findings", [])
    if not isinstance(findings, list):
        return []
    return [finding for finding in findings if isinstance(finding, dict)]


def render_finding(finding: dict[str, Any], expanded: bool = False) -> None:
    risk_type = str(finding.get("risk_type", "unknown")).replace("_", " ").title()
    severity = str(finding.get("severity", "unknown")).upper()
    detector = str(finding.get("detector", "unknown"))
    with st.expander(f"{severity} · {risk_type}", expanded=expanded):
        st.markdown(f"**Detector:** `{detector}`")
        st.write(finding.get("description", "No description provided."))
        placeholder = finding.get("placeholder")
        if placeholder:
            st.markdown(f"**Replacement:** `{placeholder}`")


def set_latest_evidence(
    original: str,
    evidence: dict[str, Any],
    protected: bool,
) -> None:
    redacted = evidence.get("redacted_prompt")
    st.session_state.latest = {
        "original": original,
        "sent": redacted if protected and isinstance(redacted, str) else original,
        "protected": protected,
        "evidence": evidence,
    }


def render_side_panel() -> None:
    st.sidebar.header("Protection evidence")
    latest = st.session_state.get("latest")
    if not latest:
        st.sidebar.caption("Send a message to see findings and the outbound text.")
        return

    evidence = latest["evidence"]
    verdict = evidence.get("verdict")
    if latest["protected"] and verdict:
        if verdict == "BLOCK":
            st.sidebar.error("BLOCK · Nothing was forwarded")
        elif verdict == "REDACT":
            st.sidebar.warning("REDACT · Protected")
        else:
            st.sidebar.success("ALLOW · Protected")
    elif latest["protected"]:
        st.sidebar.warning("No Fenceline evidence was returned.")
    else:
        st.sidebar.error("Protection OFF")

    st.sidebar.subheader("Counterfactual")
    left, right = st.sidebar.columns(2)
    with left:
        st.caption("Without protection")
        st.code(latest["original"], language=None, wrap_lines=True)
    with right:
        st.caption("Actually sent")
        if verdict == "BLOCK":
            st.info("Nothing forwarded")
        else:
            st.code(latest["sent"], language=None, wrap_lines=True)

    st.sidebar.subheader("Findings")
    findings = findings_from(evidence)
    if not findings:
        st.sidebar.caption("No findings.")
    for finding in findings:
        risk_type = str(finding.get("risk_type", "unknown")).replace("_", " ").title()
        severity = str(finding.get("severity", "unknown")).upper()
        with st.sidebar.expander(f"{severity} · {risk_type}"):
            st.write(finding.get("description", "No description provided."))
            st.caption(f"Detector: {finding.get('detector', 'unknown')}")


def initialize_state() -> None:
    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "latest" not in st.session_state:
        st.session_state.latest = None


def chat_tab(model: str) -> None:
    protection = st.toggle("Protection", value=True)
    if protection:
        st.caption("ON · Messages pass through Fenceline before they reach the model.")
    else:
        st.caption("OFF · Messages go directly to the configured unprotected endpoint.")
        if not UNPROTECTED_API_BASE_URL:
            st.warning(
                "Set FENCELINE_UNPROTECTED_API_URL to use the chat with protection off."
            )

    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            if message.get("blocked"):
                st.error(message["content"])
                st.markdown("**Nothing was forwarded.**")
                for finding in message.get("findings", []):
                    render_finding(finding)
            elif message.get("error"):
                st.error(message["content"])
            else:
                st.markdown(message["content"])

    prompt = st.chat_input(
        "Message the model",
        disabled=not protection and not UNPROTECTED_API_BASE_URL,
    )
    if not prompt:
        return

    st.session_state.messages.append({"role": "user", "content": prompt})
    outbound_messages = [
        {"role": message["role"], "content": message["content"]}
        for message in st.session_state.messages
        if not message.get("blocked")
        and not message.get("error")
        and not message.get("not_forwarded")
    ]
    target_url = API_BASE_URL if protection else UNPROTECTED_API_BASE_URL
    api_key = "" if protection else UNPROTECTED_API_KEY

    with st.spinner("Checking and sending…" if protection else "Sending…"):
        status, payload = post_chat(target_url, model, outbound_messages, api_key)

    evidence = evidence_from(payload)
    set_latest_evidence(prompt, evidence, protection)

    if status == 403:
        st.session_state.messages[-1]["not_forwarded"] = True
        findings = findings_from(evidence)
        reason = error_message(payload)
        st.session_state.messages.append(
            {
                "role": "assistant",
                "content": reason,
                "blocked": True,
                "findings": findings,
            }
        )
    elif status < 200 or status >= 300:
        st.session_state.messages[-1]["not_forwarded"] = True
        st.session_state.messages.append(
            {
                "role": "assistant",
                "content": error_message(payload),
                "error": True,
            }
        )
    else:
        reply = assistant_text(payload)
        if reply is None:
            st.session_state.messages.append(
                {
                    "role": "assistant",
                    "content": "The API response did not contain an assistant message.",
                    "error": True,
                }
            )
        else:
            st.session_state.messages.append({"role": "assistant", "content": reply})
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
    set_latest_evidence(text, evidence, True)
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
        metric_columns = st.columns(4)
        metric_columns[0].metric("Verdict", str(verdict or "Unknown"))
        metric_columns[1].metric("Findings", len(findings_from(evidence)))
        latency = evidence.get("latency_ms")
        metric_columns[2].metric(
            "Latency", f"{latency:.1f} ms" if isinstance(latency, (int, float)) else "—"
        )
        metric_columns[3].metric("Mode", str(evidence.get("mode", "—")))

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


st.set_page_config(page_title="Fenceline", page_icon="🛡️", layout="wide")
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
