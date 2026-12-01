import pytest

from src.pii_engine import PIIEngine
from src.pii_vault import PIIVault


@pytest.mark.parametrize(("text", "expected", "bindings"), [
    ("Hi, I’m Barbara! I’m looking for work.", "Hi, I’m <fn_1>! I’m looking for work.", {"<fn_1>": "Barbara"}),
    ("I'm Avery.", "I'm <fn_1>.", {"<fn_1>": "Avery"}),
    ("I’m Avery Morgan\nCan you help?", "I’m <fn_1> <ln_1>\nCan you help?", {"<fn_1>": "Avery", "<ln_1>": "Morgan"}),
    ("my name is barbara!", "my name is <fn_1>!", {"<fn_1>": "barbara"}),
    ("Hey, it's Avery here. Can you help?", "Hey, it's <fn_1> here. Can you help?", {"<fn_1>": "Avery"}),
    ("Hey, it’s Avery here!", "Hey, it’s <fn_1> here!", {"<fn_1>": "Avery"}),
])
def test_opening_self_identification(text, expected, bindings):
    engine, vault = PIIEngine(), PIIVault()
    result = engine.redact(text, vault)

    assert result.redacted_text == expected
    assert result.replacements == bindings
    assert engine.rehydrate(result.redacted_text, vault).clean_text == text


@pytest.mark.parametrize("text", [
    "Hi, I’m looking for work.",
    "Hello, I’m Interested! Can you help?",
    "Hi, I’m Barbara.com",
    "Hi, I’m New Jersey!",
    "I'm looking to see Avery!",
    "Hey, it's Cypress II here!",
    "Hey, it’s Weston here!",
    "Hey, it’s Avery here to see a new plan.",
])
def test_opening_self_identification_preserves_prose_and_scoped_terms(text):
    result = PIIEngine().redact(text, PIIVault(), non_name_allowlist=["Weston", "Cypress II"])

    assert result.redacted_text == text
    assert result.replacements == {}


@pytest.mark.parametrize(("field", "text", "expected"), [
    ("last", "Doyon thank you", "<ln_1> thank you"),
    (
        "last", "Doyon will they answer by text or email, what are the prices",
        "<ln_1> will they answer by text or email, what are the prices",
    ),
    ("first", "Avery- Realtor with Example Realty", "<fn_1>- Realtor with Example Realty"),
    ("last", "Thank you for the plans", "Thank you for the plans"),
    ("last", "Weston will they answer by email, what are the prices",
     "Weston will they answer by email, what are the prices"),
    ("first", "Weston- Realtor with Example Realty", "Weston- Realtor with Example Realty"),
])
def test_prompted_name_reply_with_audited_continuation(field, text, expected):
    result = PIIEngine().redact(
        text, PIIVault(), previous_assistant_message=f"What is your {field} name?",
        non_name_allowlist=["Weston"],
    )
    assert result.redacted_text == expected


@pytest.mark.parametrize(("text", "expected"), [
    ("Hi, Avery here", "Hi, <fn_1> here"),
    ("Hello, Jean-Luc here!", "Hello, <fn_1> here!"),
    ("Hi, Weston here", "Hi, Weston here"),
    ("Hi, we're here", "Hi, we're here"),
    ("Hi, Avery here to see the new plan", "Hi, Avery here to see the new plan"),
])
def test_compact_self_introduction(text, expected):
    result = PIIEngine().redact(text, PIIVault(), non_name_allowlist=["Weston"])
    assert result.redacted_text == expected


@pytest.mark.parametrize(("previous", "reply", "expected"), [
    ("Thanks, <fn_1> <ln_1>, you're all set. Would you like to add a phone number too?",
     "Hargrove", "<ln_2>"),
    ("Thanks, Avery Doyon! You’re all set on our end. Would you also like to add a phone number?",
     "Hargrove", "<ln_2>"),
    ("Would you like to add a phone number?", "Hargrove", "Hargrove"),
    ("Thanks, Avery Rowe! You're all set. Would you like to add a phone number?",
     "Hargrove", "Hargrove"),
    ("Thanks, Avery Doyon! You're all set. Would you like to see another community?",
     "Hargrove", "Hargrove"),
    ("Thanks, Avery Doyon! You're all set. Would you like to add a phone number?",
     "Weston", "Weston"),
    ("Thanks, Avery Doyon! You're all set. Would you like to add a phone number?",
     "No", "No"),
])
def test_possible_surname_correction_after_confirmed_name(previous, reply, expected):
    vault = PIIVault()
    vault.register("fn", "Avery")
    vault.register("ln", "Doyon")
    result = PIIEngine().redact(
        reply, vault, previous_assistant_message=previous, non_name_allowlist=["Weston"],
    )
    assert result.redacted_text == expected
    assert vault.get("<ln_1>") == "Doyon"
    if expected == "<ln_2>":
        assert vault.get("<ln_2>") == reply


def test_unbound_name_tokens_do_not_establish_a_surname_correction():
    result = PIIEngine().redact(
        "Hargrove", PIIVault(),
        previous_assistant_message=(
            "Thanks, <fn_1> <ln_1>! You're all set. Would you like to add a phone number?"
        ),
    )
    assert result.redacted_text == "Hargrove"
