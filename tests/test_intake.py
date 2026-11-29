from __future__ import annotations

import pytest

from incident_triage.intake import derive_severity, derive_urgency, parse_intake, prepare, redact


def test_redacts_email_phone_card_and_token():
    text = (
        "Mail jane.doe@example.com or call +44 20 7946 0958 / (555) 123-4567; "
        "card 4111 1111 1111 1111; key AKIAIOSFODNN7EXAMPLE and sk-abcdef1234567890"
    )
    out, n = redact(text)
    for secret in ("jane.doe", "7946", "123-4567", "4111", "AKIAIOSFODNN7", "abcdef12345"):
        assert secret not in out
    assert {"[EMAIL]", "[PHONE]", "[NUMBER]", "[TOKEN]"} <= set(out.replace(";", " ").split()) | {
        t for t in ("[EMAIL]", "[PHONE]", "[NUMBER]", "[TOKEN]") if t in out
    }
    assert n >= 6


def test_redaction_keeps_ordinary_text_dates_and_short_numbers():
    text = "150 customers since 2026-11-28 10:15 saw error 502 on order 12345"
    assert redact(text) == (text, 0)


def test_secrets_never_reach_the_enriched_incident():
    inc = parse_intake(
        {"error_summary": "Customer jane@example.com says card 4111111111111111 was charged twice"}
    )
    enriched = prepare(inc)
    assert "jane@example.com" not in enriched.text and "4111111111111111" not in enriched.text
    assert enriched.redactions == 2


def test_intake_accepts_both_field_name_sets():
    a = parse_intake(
        {"incident_description": "Search is returning nothing", "symptoms_reported": "x"}
    )
    b = parse_intake({"error_summary": "Search is returning nothing", "specific_error": "x"})
    assert a == b


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"incident_description": "short"},
        {"incident_description": "Search is returning nothing", "severity_hint": "urgent"},
        {"incident_description": "Search is returning nothing", "users_affected": -3},
    ],
)
def test_invalid_intake_is_rejected_with_readable_message(payload):
    with pytest.raises(ValueError, match="Invalid incident input"):
        parse_intake(payload)


@pytest.mark.parametrize(
    ("desc", "users", "minutes", "expected"),
    [
        ("Gift card images look wrong", 3, 5, "low"),
        ("Gift card images look wrong", 25, 5, "medium"),
        ("Gift card images look wrong", 250, 5, "high"),
        ("Customers charged twice", 3, 5, "medium"),  # money -> +1
        ("Gift card images look wrong", 3, 90, "medium"),  # prolonged -> +1
        ("Checkout is down", 12, 90, "high"),  # both bumps from medium
    ],
)
def test_severity_thresholds(desc, users, minutes, expected):
    assert derive_severity(desc, users, minutes)[0] == expected


@pytest.mark.parametrize(
    ("minutes", "expected"),
    [(0, "new"), (14, "new"), (15, "ongoing"), (119, "ongoing"), (120, "prolonged")],
)
def test_urgency_boundaries(minutes, expected):
    assert derive_urgency(minutes) == expected


def test_reporter_supplied_severity_wins_over_derived():
    enriched = prepare(
        parse_intake(
            {"incident_description": "Gift card images look wrong", "severity_hint": "HIGH"}
        )
    )
    assert enriched.severity_hint == "high" and enriched.severity_source == "provided"
