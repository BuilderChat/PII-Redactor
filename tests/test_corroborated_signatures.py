import pytest

from src.allowlist_cache import LocalAllowlistCache
from src.middleware import PIIMiddleware
from src.pii_engine import PIIEngine
from src.pii_vault import PIIVault
from src.types import ScopeContext


PHONE_PROMPT = "May I have a phone number where the team can reach you?"
EMAIL_PROMPT = "What is your email address?"


@pytest.mark.parametrize(
    ("prompt", "text", "expected"),
    [
        (
            PHONE_PROMPT,
            "Please call me back. Avery Quenby 202-555-0143 any time in the morning",
            "Please call me back. <fn_1> <ln_1> <ph_1> any time in the morning",
        ),
        (
            None,
            "Can you send me the plans? -- Avery Quenby, Example Realty Group",
            "Can you send me the plans? -- <fn_1> <ln_1>, Example Realty Group",
        ),
        (
            EMAIL_PROMPT,
            "support@example.com Avery Quenby, we're interested in this plan",
            "<em_1> <fn_1> <ln_1>, we're interested in this plan",
        ),
        (
            None,
            "flibby.quenby@example.com Flibby Quenby, I am interested in this plan",
            "<em_1> <fn_1> <ln_1>, I am interested in this plan",
        ),
        (
            None,
            "My name is Jordan Lake.",
            "My name is <fn_1> <ln_1>.",
        ),
    ],
)
def test_name_redaction_with_corroborating_evidence(prompt, text, expected):
    result = PIIEngine().redact(
        text, PIIVault(), previous_assistant_message=prompt, non_name_allowlist=["Jordan Lake"],
    )
    assert result.redacted_text == expected


@pytest.mark.parametrize(
    ("prompt", "text", "expected"),
    [
        (None, "Avery", "Avery"),
        (
            None,
            "Please call me back. Jordan Lake 202-555-0143 for the office",
            "Please call me back. Jordan Lake <ph_1> for the office",
        ),
        (
            None,
            "sales@example.com Jordan Lake, we are building in that area",
            "<em_1> Jordan Lake, we are building in that area",
        ),
        (
            PHONE_PROMPT,
            "Call me next week. Example Realty 202-555-0143 any time this afternoon",
            "Call me next week. Example Realty <ph_1> any time this afternoon",
        ),
        (
            EMAIL_PROMPT,
            "sales@example.com Jordan Lake, we have two homes available",
            "<em_1> Jordan Lake, we have two homes available",
        ),
    ],
)
def test_gazetteer_does_not_supply_context(prompt, text, expected):
    result = PIIEngine().redact(text, PIIVault(), previous_assistant_message=prompt)
    assert result.redacted_text == expected


@pytest.mark.parametrize(
    ("prompt", "text", "city_output", "name_output"),
    [
        (
            PHONE_PROMPT,
            "Please call me back. Jordan Lake 202-555-0143 for an appointment",
            "Please call me back. Jordan Lake <ph_1> for an appointment",
            "Please call me back. <fn_1> <ln_1> <ph_1> for an appointment",
        ),
        (
            EMAIL_PROMPT,
            "support@example.com Jordan Lake, we are interested in this plan",
            "<em_1> Jordan Lake, we are interested in this plan",
            "<em_1> <fn_1> <ln_1>, we are interested in this plan",
        ),
    ],
)
def test_cached_city_exclusion_is_scoped_to_the_assistant(tmp_path, prompt, text, city_output, name_output):
    cache = LocalAllowlistCache(str(tmp_path))
    cache.refresh(client_id="c1", assistant_id="a1", terms=["Jordan Lake"])
    middleware = PIIMiddleware(allowlist_cache=cache)
    common = dict(thread_id="thread_example", session_id="session", visitor_id="visitor")
    scoped_city = ScopeContext(**common, client_id="c1", assistant_id="a1")
    other_assistant = ScopeContext(**common, client_id="c1", assistant_id="a2")
    other_client = ScopeContext(**common, client_id="c2", assistant_id="a1")

    assert middleware.process_inbound(scoped_city, text, previous_assistant_message=prompt).redacted_text == city_output
    for scope in (other_assistant, other_client):
        assert middleware.process_inbound(scope, text, previous_assistant_message=prompt).redacted_text == name_output


def test_city_word_can_still_be_part_of_a_different_name():
    result = PIIEngine().redact(
        "Please call me back. Jordan Quenby 202-555-0143 for an appointment",
        PIIVault(), previous_assistant_message=PHONE_PROMPT, non_name_allowlist=["Jordan Lake", "Jordan"],
    )
    assert result.redacted_text == "Please call me back. <fn_1> <ln_1> <ph_1> for an appointment"
