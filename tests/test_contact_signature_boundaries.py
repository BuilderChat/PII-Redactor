import pytest

from src.pii_engine import PIIEngine
from src.pii_vault import PIIVault


PHONE_PROMPT = "Can I have your phone number?"
CONTACT_PROMPT = "What’s the best way to reach you, email or phone?"
PHONE = "202-555-0143"
EMAIL = "help@example.com"
ADDRESS = "123 Mockingbird Way, Example City, TX"


@pytest.mark.parametrize(
    ("prompt", "raw", "expected"),
    [
        (PHONE_PROMPT, f"{PHONE}...Avery Quenby", "<ph_1>...<fn_1> <ln_1>"),
        (PHONE_PROMPT, f"{PHONE}…José Quenby.", "<ph_1>…<fn_1> <ln_1>."),
        (CONTACT_PROMPT, f"{PHONE} or Text message (Avery Quenby", "<ph_1> or Text message (<fn_1> <ln_1>"),
        (CONTACT_PROMPT, f"{PHONE} or text instead (Avery Quenby).", "<ph_1> or text instead (<fn_1> <ln_1>)."),
        (CONTACT_PROMPT, f"phone- Avery Quenby- {PHONE}", "phone- <fn_1> <ln_1>- <ph_1>"),
        (
            None,
            f"I want help with my windows. Avery Quenby, {ADDRESS}. {PHONE}. Please call me later.",
            f"I want help with my windows. <fn_1> <ln_1>, {ADDRESS}. <ph_1>. Please call me later.",
        ),
        (
            None,
            f"Could you send the layout? Best, Avery Quenby Independent Consultant {EMAIL} after 3 pm.",
            "Could you send the layout? Best, <fn_1> <ln_1> Independent Consultant <em_1> after 3 pm.",
        ),
        (
            None,
            "Avery Quenby with Example Design Group. Do you have the plans for this model?",
            "<fn_1> <ln_1> with Example Design Group. Do you have the plans for this model?",
        ),
    ],
)
def test_contact_signature_masks_exactly_the_visitor_name_and_contact(prompt, raw, expected):
    result = PIIEngine().redact(raw, PIIVault(), previous_assistant_message=prompt)
    assert result.redacted_text == expected
    assert "<fn_1>" in result.replacements
    assert result.replacements["<ln_1>"] == "Quenby"


@pytest.mark.parametrize(
    ("prompt", "raw", "expected"),
    [
        (None, f"{PHONE}...Jordan Lake", "<ph_1>...Jordan Lake"),
        (PHONE_PROMPT, f"{PHONE}...Jordan Lake", "<ph_1>...Jordan Lake"),
        (PHONE_PROMPT, f"{PHONE}...Oak Bluff", "<ph_1>...Oak Bluff"),
        (CONTACT_PROMPT, f"{PHONE} or text (messaging)", "<ph_1> or text (messaging)"),
        (CONTACT_PROMPT, f"phone- Oak Bluff- {PHONE}", "phone- Oak Bluff- <ph_1>"),
        (
            None,
            f"You can call the sales center. Example Realty, {ADDRESS}. {PHONE}. Hours start at ten.",
            f"You can call the sales center. Example Realty, {ADDRESS}. <ph_1>. Hours start at ten.",
        ),
        (
            None,
            f"I received the brochure. Best, Oak Bluff Sales Team {EMAIL} will respond today.",
            "I received the brochure. Best, Oak Bluff Sales Team <em_1> will respond today.",
        ),
        (
            None,
            "Jordan Lake with Example Design Group. Do you have the plans for this model?",
            "Jordan Lake with Example Design Group. Do you have the plans for this model?",
        ),
        (
            None,
            "Avery Quenby with example design group. Do you have the plans for this model?",
            "Avery Quenby with example design group. Do you have the plans for this model?",
        ),
    ],
)
def test_contact_shaped_company_community_and_property_utterances_stay_visible(prompt, raw, expected):
    result = PIIEngine().redact(
        raw,
        PIIVault(),
        previous_assistant_message=prompt,
        non_name_allowlist=["Oak Bluff"],
    )
    assert result.redacted_text == expected


@pytest.mark.parametrize(
    ("prompt", "raw", "channel", "raw_contact", "expected"),
    [
        (PHONE_PROMPT, "<ph_1>...Avery Quenby", "ph", PHONE, "<ph_1>...<fn_1> <ln_1>"),
        (CONTACT_PROMPT, "phone- Avery Quenby- <ph_1>", "ph", PHONE, "phone- <fn_1> <ln_1>- <ph_1>"),
        (
            None,
            "Could you send the layout? Best, Avery Quenby Independent Consultant <em_1>",
            "em", EMAIL,
            "Could you send the layout? Best, <fn_1> <ln_1> Independent Consultant <em_1>",
        ),
    ],
)
def test_contact_placeholder_needs_an_existing_binding(prompt, raw, channel, raw_contact, expected):
    engine = PIIEngine()
    unbound = engine.redact(raw, PIIVault(), previous_assistant_message=prompt)
    assert unbound.redacted_text == raw
    vault = PIIVault()
    vault.register(channel, raw_contact)
    bound = engine.redact(raw, vault, previous_assistant_message=prompt)
    assert bound.redacted_text == expected
    assert bound.replacements == {"<fn_1>": "Avery", "<ln_1>": "Quenby"}
