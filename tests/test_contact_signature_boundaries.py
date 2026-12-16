import pytest

from src.pii_engine import PIIEngine
from src.pii_vault import PIIVault


PHONE_PROMPT = "Can I have your phone number?"
CONTACT_PROMPT = "What’s the best way to reach you, email or phone?"
PHONE = "202-555-0143"
EMAIL = "help@example.com"
ADDRESS = "123 Mockingbird Way, Example City, TX"
FOLLOWUP_OFFER = "Would you like the team to confirm the timeline by text or email?"
FIRST_NAME_PROMPT = "Thanks, I've got your contact details. What's your first name?"
FIRST_NAME_AND_EMAIL_PROMPT = "If so, I'll just need your first name and an email or phone number."


@pytest.mark.parametrize("connector", [" and my email is ", ", my email address is "])
def test_first_name_prompt_masks_surname_before_labelled_email(connector):
    engine, vault = PIIEngine(), PIIVault()
    text = f"Avery Morgan{connector}{EMAIL}"
    result = engine.redact(text, vault, previous_assistant_message=FIRST_NAME_AND_EMAIL_PROMPT)
    assert result.redacted_text == f"<fn_1> <ln_1>{connector}<em_1>"
    assert result.replacements == {"<fn_1>": "Avery", "<ln_1>": "Morgan", "<em_1>": EMAIL}
    assert engine.rehydrate(result.redacted_text, vault).clean_text == text


def test_first_name_reply_reuses_existing_name_and_email_bindings():
    engine, vault = PIIEngine(), PIIVault()
    text = "<fn_1> Morgan and my email is <em_1>"
    vault.register("fn", "Avery")
    assert engine.redact(text, vault, previous_assistant_message=FIRST_NAME_AND_EMAIL_PROMPT).redacted_text == text

    vault.register("em", EMAIL)
    result = engine.redact(text, vault, previous_assistant_message=FIRST_NAME_AND_EMAIL_PROMPT)
    assert result.redacted_text == "<fn_1> <ln_1> and my email is <em_1>"
    assert result.replacements == {"<ln_1>": "Morgan"}


@pytest.mark.parametrize(("prompt", "head", "expected"), [
    (FIRST_NAME_AND_EMAIL_PROMPT, "Avery", "<fn_1>"),
    (FIRST_NAME_AND_EMAIL_PROMPT, "Grand Prairie", "Grand Prairie"),
    (FIRST_NAME_AND_EMAIL_PROMPT, "Avery Estates", "<fn_1> Estates"),
    ("Which home are you looking at?", "Avery Morgan", "Avery Morgan"),
])
def test_first_name_reply_with_labelled_email_preserves_non_surnames(prompt, head, expected):
    result = PIIEngine().redact(
        f"{head} and my email is {EMAIL}", PIIVault(), previous_assistant_message=prompt,
        non_name_allowlist=["Grand", "Grand Prairie"],
    )
    assert result.redacted_text == f"{expected} and my email is <em_1>"


@pytest.mark.parametrize(("entity", "old_contact", "contact", "prefix", "separator"), [
    ("ph", "202-555-0141", PHONE, "Sorry ", " - "),
    ("em", "old@example.com", EMAIL, "Sorry, my email is ", " — "),
    ("em", "old@example.com", EMAIL, "Correction: please use ", ", "),
])
def test_contact_correction_captures_the_requested_first_name(entity, old_contact, contact, prefix, separator):
    engine, vault = PIIEngine(), PIIVault()
    earlier = engine.redact(old_contact, vault)
    text = f"{prefix}{contact}{separator}Sue"
    result = engine.redact(text, vault, previous_assistant_message=FIRST_NAME_PROMPT)

    assert earlier.redacted_text == f"<{entity}_1>"
    assert result.redacted_text == f"{prefix}<{entity}_2>{separator}<fn_1>"
    assert result.replacements == {f"<{entity}_2>": contact, "<fn_1>": "Sue"}
    assert vault.get(f"<{entity}_1>") == old_contact
    assert engine.rehydrate(result.redacted_text, vault).clean_text == text


@pytest.mark.parametrize(("entity", "contact"), [("ph", PHONE), ("em", EMAIL)])
def test_contact_correction_requires_an_existing_binding_for_placeholder_evidence(entity, contact):
    engine, vault = PIIEngine(), PIIVault()
    text = f"Sorry <{entity}_1> - Sue"
    unbound = engine.redact(text, vault, previous_assistant_message=FIRST_NAME_PROMPT)
    assert unbound.redacted_text == text
    assert unbound.replacements == {}

    vault.register(entity, contact)
    bound = engine.redact(text, vault, previous_assistant_message=FIRST_NAME_PROMPT)
    assert bound.redacted_text == f"Sorry <{entity}_1> - <fn_1>"
    assert bound.replacements == {"<fn_1>": "Sue"}


@pytest.mark.parametrize(("prompt", "contact", "tail", "expected"), [
    (FIRST_NAME_PROMPT, PHONE, "Tomorrow", "Sorry <ph_1> - Tomorrow"),
    (FIRST_NAME_PROMPT, EMAIL, "Austin", "Sorry <em_1> - Austin"),
    (FIRST_NAME_PROMPT, EMAIL, "Sue is my agent", "Sorry <em_1> - Sue is my agent"),
    ("What's your last name?", EMAIL, "Sue", "Sorry <em_1> - Sue"),
    ("Which home are you looking at?", PHONE, "Sue", "Sorry <ph_1> - Sue"),
    ("Which home are you looking at?", EMAIL, "Sue", "Sorry <em_1> - Sue"),
])
def test_contact_correction_preserves_other_trailing_text(prompt, contact, tail, expected):
    result = PIIEngine().redact(f"Sorry {contact} - {tail}", PIIVault(), previous_assistant_message=prompt,
                                non_name_allowlist=["Austin"])
    assert result.redacted_text == expected


@pytest.mark.parametrize(("text", "expected"), [
    (f"please Avery Quenby {PHONE}", "please <fn_1> <ln_1> <ph_1>"),
    (f"Yes, please. Avery Quenby: {PHONE}", "Yes, please. <fn_1> <ln_1>: <ph_1>"),
    (f"Thanks, Avery Quenby: {PHONE}", "Thanks, <fn_1> <ln_1>: <ph_1>"),
    (f"Thanks, avery quenby {PHONE}", "Thanks, <fn_1> <ln_1> <ph_1>"),
    (f"Please Avery Quenby and my number is {PHONE}", "Please <fn_1> <ln_1> and my number is <ph_1>"),
    (f"Please Grand Prairie and my number is {PHONE}", "Please Grand Prairie and my number is <ph_1>"),
    (f"Please avery estates {PHONE}", "Please avery estates <ph_1>"),
    (f"Thank you! Avery Quenby: {PHONE}", "Thank you! <fn_1> <ln_1>: <ph_1>"),
    (f"Please\nAvery Quenby\n{PHONE}", "Please\n<fn_1> <ln_1>\n<ph_1>"),
    (f"{PHONE} — Avery Quenby", "<ph_1> — <fn_1> <ln_1>"),
    (f"please Avery Quenby {EMAIL}", "please <fn_1> <ln_1> <em_1>"),
    (f"please Avery Quenby, {PHONE}, {EMAIL}", "please <fn_1> <ln_1>, <ph_1>, <em_1>"),
    (f"{EMAIL}, Avery Quenby, {PHONE}", "<em_1>, <fn_1> <ln_1>, <ph_1>"),
    (f"Name: Avery Quenby; Phone: {PHONE}; Email: {EMAIL}", "Name: <fn_1> <ln_1>; Phone: <ph_1>; Email: <em_1>"),
    (f"Please Cypress II {PHONE}", "Please Cypress II <ph_1>"),
    (f"Please Avery Estates {PHONE}", "Please Avery Estates <ph_1>"),
    (f"Please Grand Prairie {PHONE}", "Please Grand Prairie <ph_1>"),
    (f"Please Maple Realty {PHONE}", "Please Maple Realty <ph_1>"),
])
def test_compact_contact_details_after_followup_offer(text, expected):
    engine, vault = PIIEngine(), PIIVault()
    result = engine.redact(text, vault, previous_assistant_message=FOLLOWUP_OFFER,
                           non_name_allowlist=["Cypress II", "Grand Prairie"])
    assert result.redacted_text == expected
    assert engine.rehydrate(result.redacted_text, vault).clean_text == text


@pytest.mark.parametrize(("text", "expected", "expected_without_binding"), [
    ("please Avery Quenby <ph_1>", "please <fn_1> <ln_1> <ph_1>", "please <fn_1> <ln_1> <ph_1>"),
    ("thanks, avery quenby <ph_1>", "thanks, <fn_1> <ln_1> <ph_1>", "thanks, <fn_1> <ln_1> <ph_1>"),
    ("<ph_1> — Avery Quenby", "<ph_1> — <fn_1> <ln_1>", "<ph_1> — Avery Quenby"),
    ("Avery Quenby <ph_1>", "<fn_1> <ln_1> <ph_1>", "Avery Quenby <ph_1>"),
])
def test_compact_contact_offer_handles_missing_phone_binding(text, expected, expected_without_binding):
    engine = PIIEngine()
    expected_names = {"<fn_1>": "avery", "<ln_1>": "quenby"} if "avery" in text else {
        "<fn_1>": "Avery", "<ln_1>": "Quenby",
    }
    empty_vault = PIIVault()
    unbound = engine.redact(text, empty_vault, previous_assistant_message=FOLLOWUP_OFFER)
    assert unbound.redacted_text == expected_without_binding
    assert not empty_vault.has_token("<ph_1>")
    assert unbound.replacements == (
        expected_names if "<fn_1>" in expected_without_binding else {}
    )

    vault = PIIVault()
    vault.register("ph", PHONE)
    result = engine.redact(text, vault, previous_assistant_message=FOLLOWUP_OFFER)
    assert result.redacted_text == expected
    assert result.replacements == expected_names


@pytest.mark.parametrize(("prompt", "text"), [
    (None, "please Avery Quenby <ph_1>"),
    ("Which community are you looking in?", "please Avery Quenby <ph_1>"),
    (FOLLOWUP_OFFER, "please Avery Quenby <em_1>"),
    (FOLLOWUP_OFFER, "please Avery Quenby <ph_1>, <em_1>"),
    (FOLLOWUP_OFFER, "please Avery Estates <ph_1>"),
    (FOLLOWUP_OFFER, "please Maple Realty <ph_1>"),
    (FOLLOWUP_OFFER, "please Grand Prairie <ph_1>"),
    (FOLLOWUP_OFFER, "please Jordan Lake <ph_1>"),
])
def test_missing_phone_binding_preserves_non_name_replies(prompt, text):
    result = PIIEngine().redact(
        text, PIIVault(), previous_assistant_message=prompt, non_name_allowlist=["Grand Prairie", "Jordan Lake"],
    )
    assert result.redacted_text == text
    assert result.replacements == {}


def test_compact_polite_reply_keeps_a_scoped_non_name_and_requires_a_contact_offer():
    text = f"please Avery Quenby {PHONE}"
    expected = "please Avery Quenby <ph_1>"
    assert PIIEngine().redact(text, PIIVault()).redacted_text == expected
    assert PIIEngine().redact(text, PIIVault(), previous_assistant_message=FOLLOWUP_OFFER,
                            non_name_allowlist=["Avery Quenby"]).redacted_text == expected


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
