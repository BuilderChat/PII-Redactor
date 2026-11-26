import pytest

from src.pii_engine import PIIEngine
from src.pii_vault import PIIVault


FIRST_PROMPT = "What's your first name?"
LAST_PROMPT = "What's your last name?"
PHONE_PROMPT = "Would you like to add a phone number?"


@pytest.fixture
def vault():
    vault = PIIVault()
    vault.register("fn", "Avery")
    vault.register("ln", "Doyon")
    return vault


@pytest.mark.parametrize(("prompt", "reply", "expected", "new_binding"), [
    (LAST_PROMPT, "\nThank you! <fn_1> Quenby", "\nThank you! <fn_1> <ln_2>", ("<ln_2>", "Quenby")),
    (LAST_PROMPT, "Thanks, Avery Quenby.", "Thanks, <fn_1> <ln_2>.", ("<ln_2>", "Quenby")),
    (FIRST_PROMPT, "Maya and last name is <ln_1>", "<fn_2> and last name is <ln_1>", ("<fn_2>", "Maya")),
    (FIRST_PROMPT, "Maya and my last name is Doyon.", "<fn_2> and my last name is <ln_1>.", ("<fn_2>", "Maya")),
    (PHONE_PROMPT, "Sorry its <ln_1> Quenby", "Sorry its <ln_1> <ln_2>", ("<ln_2>", "Quenby")),
    (PHONE_PROMPT, "Sorry, it’s Doyon Quenby!", "Sorry, it’s <ln_1> <ln_2>!", ("<ln_2>", "Quenby")),
    (LAST_PROMPT, "Sorry it is <ln_1> Quenby", "Sorry it is <ln_1> <ln_2>", ("<ln_2>", "Quenby")),
])
def test_bound_name_reply_adds_the_missing_component(vault, prompt, reply, expected, new_binding):
    engine = PIIEngine()
    result = engine.redact(reply, vault, previous_assistant_message=prompt)

    assert result.redacted_text == expected
    assert vault.items() == {"<fn_1>": "Avery", "<ln_1>": "Doyon", new_binding[0]: new_binding[1]}
    expanded_reply = reply.replace("<fn_1>", "Avery").replace("<ln_1>", "Doyon")
    assert engine.rehydrate(result.redacted_text, vault).clean_text == expanded_reply


def test_name_reply_uses_the_referenced_binding_even_if_it_is_older(vault):
    vault.register("ln", "Rowe")
    result = PIIEngine().redact("Sorry its <ln_1> Quenby", vault, previous_assistant_message=PHONE_PROMPT)

    assert result.redacted_text == "Sorry its <ln_1> <ln_3>"
    assert vault.get("<ln_1>") == "Doyon"
    assert vault.get("<ln_2>") == "Rowe"
    assert vault.get("<ln_3>") == "Quenby"


@pytest.mark.parametrize(("prompt", "reply"), [
    (LAST_PROMPT, "Thank you! <fn_9> Quenby"),
    (LAST_PROMPT, "Thank you! <ln_1> Quenby"),
    (LAST_PROMPT, "Thank you! <fn_1> Quenby for the plans"),
    (LAST_PROMPT, "Thank you! <fn_1> Weston"),
    (LAST_PROMPT, "Thank you! <fn_1> Cypress II"),
    (FIRST_PROMPT, "Maya and last name is <ln_9>"),
    (FIRST_PROMPT, "No and last name is <ln_1>"),
    (PHONE_PROMPT, "Maya and last name is <ln_1>"),
    (PHONE_PROMPT, "Sorry its <ln_9> Quenby"),
    (PHONE_PROMPT, "Sorry its <ln_1> Weston"),
    (PHONE_PROMPT, "Sorry its <ln_1> cypres ii"),
    (PHONE_PROMPT, "Sorry, not yet"),
    ("Which floor plan?", "Sorry its <ln_1> Quenby"),
])
def test_bound_name_reply_requires_context_and_preserves_non_names(vault, prompt, reply):
    result = PIIEngine().redact(
        reply, vault, previous_assistant_message=prompt, non_name_allowlist=["Weston", "Cypress II"],
    )

    assert result.redacted_text == reply
    assert result.replacements == {}
    assert vault.items() == {"<fn_1>": "Avery", "<ln_1>": "Doyon"}


@pytest.mark.parametrize(("pending_fields", "reply", "expected"), [
    ([], "Quenby", "Quenby"),
    (["last_name"], "Quenby", "<ln_1>"),
    (["last_name"], "No", "No"),
    (["last_name"], "Weston", "Weston"),
    (["last_name"], "cypres ii", "cypres ii"),
])
def test_delayed_surname_requires_pending_state(pending_fields, reply, expected):
    result = PIIEngine().redact(
        "\n" + reply, PIIVault(), previous_assistant_message=PHONE_PROMPT,
        pending_name_fields=pending_fields, non_name_allowlist=["Weston", "Cypress II"],
    )

    assert result.redacted_text == "\n" + expected
