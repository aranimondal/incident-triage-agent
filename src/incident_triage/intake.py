"""Stage 1-3: validate intake, redact sensitive text, derive severity and urgency."""

from __future__ import annotations

import re
from typing import Any

from pydantic import ValidationError

from incident_triage.models import EnrichedIncident, IncidentInput, Severity, Urgency

# --- redaction -------------------------------------------------------------------------
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# Prefixed secrets (sk-..., AKIA..., ghp_..., xox?-...) or any 20+ char mixed letter/digit run.
_TOKEN = re.compile(
    r"\b(?:sk-|AKIA|ghp_|xox[a-z]-)[A-Za-z0-9_-]{8,}\b|\b(?=[A-Za-z0-9_-]*\d)"
    r"(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{20,}\b"
)
# Plain runs of 9+ digits, or card/phone-style groupings (4-4-4[-4], 4-6-5, 3-3-4). Dates such as
# 2026-11-28 and times such as 10:15 do not fit these shapes and are left alone.
_LONG_NUMBER = re.compile(
    r"\b\d{9,}\b|\b\d{4}(?:[ -]\d{4}){2,3}\b|\b\d{4}[ -]\d{6}[ -]\d{5}\b|\b\d{3}[ -]\d{3}[ -]\d{4}\b"
)
# International (+44 20 7946 0958) or bracketed US style ((555) 123-4567). Plain 9+ digit
# runs are already caught by _LONG_NUMBER; 7-digit local numbers are deliberately not masked.
_PHONE = re.compile(r"\+\d[\d ()-]{7,}\d|\(\d{3}\)[ -]?\d{3}[ -]?\d{4}")


def redact(text: str) -> tuple[str, int]:
    """Mask emails, tokens, phone numbers and long numbers. Returns (text, number_of_masks)."""
    count = 0
    for pattern, label in (
        (_EMAIL, "[EMAIL]"),
        (_TOKEN, "[TOKEN]"),
        (_PHONE, "[PHONE]"),
        (_LONG_NUMBER, "[NUMBER]"),
    ):
        text, n = pattern.subn(label, text)
        count += n
    return text, count


# --- enrichment ------------------------------------------------------------------------
_CRITICAL_TERMS = re.compile(
    r"\b(charged|charge|payment|checkout|refund|outage|down|data loss|breach|security)\b", re.I
)
_LEVELS: list[Severity] = ["low", "medium", "high"]


def derive_severity(
    description: str, users_affected: int, minutes_since_start: int
) -> tuple[Severity, str]:
    """Thresholds (documented in docs/design-decisions.md):
    users >= 100 -> high, >= 10 -> medium, else low; +1 level when the report involves money
    or checkout; +1 level when unresolved for >= 60 minutes. Capped at high."""
    level = 2 if users_affected >= 100 else 1 if users_affected >= 10 else 0
    reasons = [f"{users_affected} customers affected"]
    if _CRITICAL_TERMS.search(description) and level < 2:
        level += 1
        reasons.append("involves payments/checkout or an outage")
    if minutes_since_start >= 60 and level < 2:
        level += 1
        reasons.append(f"unresolved for {minutes_since_start} minutes")
    return _LEVELS[level], "; ".join(reasons)


def derive_urgency(minutes_since_start: int) -> Urgency:
    if minutes_since_start < 15:
        return "new"
    if minutes_since_start < 120:
        return "ongoing"
    return "prolonged"


def parse_intake(payload: dict[str, Any]) -> IncidentInput:
    """Validate raw input; raise ValueError with readable messages on failure."""
    try:
        return IncidentInput.model_validate(payload)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()
        )
        raise ValueError(f"Invalid incident input: {problems}") from exc


def prepare(incident: IncidentInput) -> EnrichedIncident:
    """Redact first, so neither the agent, the logs nor the output ever see raw secrets."""
    desc, n1 = redact(incident.incident_description)
    symptoms, n2 = redact(incident.symptoms_reported)
    derived, reason = derive_severity(desc, incident.users_affected, incident.minutes_since_start)
    if incident.severity_hint:
        severity, source = incident.severity_hint, "provided"
        reason = f"{reason}; severity set by reporter"
    else:
        severity, source = derived, "derived"
    return EnrichedIncident(
        incident_description=desc,
        symptoms_reported=symptoms,
        users_affected=incident.users_affected,
        minutes_since_start=incident.minutes_since_start,
        severity_hint=severity,
        severity_source=source,
        severity_reason=reason,
        urgency=derive_urgency(incident.minutes_since_start),
        redactions=n1 + n2,
    )
