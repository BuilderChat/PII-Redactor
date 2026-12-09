import pytest

from src.pii_engine import PIIEngine
from src.pii_vault import PIIVault
from src.transcript_replay import TranscriptTurn, replay_transcript


PHONE_PROMPT = "Would you share your phone number?"


@pytest.fixture
def engine() -> PIIEngine:
    return PIIEngine()


@pytest.mark.parametrize("number", ["202-555–0143", "202–555-0143", "202–555–0143"])
def test_standalone_en_dash_reply_to_phone_prompt(engine: PIIEngine, number: str) -> None:
    result = engine.redact(f"\n{number} ", PIIVault(), previous_assistant_message=PHONE_PROMPT)
    assert result.redacted_text == "\n<ph_1> "
    assert result.replacements == {"<ph_1>": number}


def test_en_dash_number_requires_phone_prompt(engine: PIIEngine) -> None:
    result = engine.redact("202-555–0143", PIIVault(), previous_assistant_message="Which lot is it?")
    assert result.redacted_text == "202-555–0143"


@pytest.mark.parametrize("label", ["Meu WhatsApp", "Meu WhatsApp é", "WhatsApp:", "WhatsApp is"])
def test_whatsapp_label_captures_full_brazil_mobile_number(engine: PIIEngine, label: str) -> None:
    number = "+55 11 90000-1234"
    result = engine.redact(f"{label} {number}.", PIIVault())
    assert result.redacted_text == f"{label} <ph_1>."
    assert result.replacements == {"<ph_1>": number}


def test_replay_keeps_exact_brazil_mobile_binding(engine: PIIEngine) -> None:
    number = "+55 11 90000-1234"
    result = replay_transcript(
        [
            TranscriptTurn("assistant", "Qual é o seu número de telefone?"),
            TranscriptTurn("user", f"Meu WhatsApp {number}"),
            TranscriptTurn("assistant", "Obrigada."),
            TranscriptTurn("user", f"{number}\nProperty reference X190-000-1234"),
        ],
        engine=engine,
    )
    assert result.user_turns[0].redacted_text == "Meu WhatsApp <ph_1>"
    assert result.user_turns[1].redacted_text == "<ph_1>\nProperty reference X190-000-1234"
    assert result.token_to_value == {"<ph_1>": number}


@pytest.mark.parametrize(
    "text",
    [
        "$350,000–$425,000",
        "75201",
        "75201-1234",
        "Lot 202-555–0143",
        "Property reference +55 11 90000-1234",
        "WhatsApp about lot +55 11 90000-1234",
        "WhatsApp +55 11 90000-12345",
        "WhatsApp +55 11 90000-1234.50",
        "WhatsApp +55 11 90000-1234–1250",
    ],
)
def test_new_phone_rules_preserve_nonmatching_values(engine: PIIEngine, text: str) -> None:
    result = engine.redact(text, PIIVault(), previous_assistant_message=PHONE_PROMPT)
    assert result.redacted_text == text
    assert result.replacements == {}


@pytest.mark.parametrize(("price", "number"), [
    ("$450,000", "587-555-0142"),
    ("$450,000.00", "5875550142"),
    ("CA$725,000.00", "587 555 0142"),
    ("$450000", "(587) 555-0142"),
    ("$450k", "587.555.0142"),
    ("$450 K", "+1 (587) 555-0142"),
    ("US$450,000", "1-587-555-0142"),
    ("MX$1,450,000", "+525555550142"),
    ("$450,000", "+52 55 5555 0142"),
    ("US$450,000.00", "+52 (55) 5555-0142"),
    ("$350,000–$425,000", "587-555-0142"),
    ("Budget 450,000", "587-555-0142"),
    ("Budget: 450,000.00", "5875550142"),
    ("Budget is 450 000", "587 555 0142"),
    ("$450 000", "587-555-0142"),
    ("$425 500", "587 555 0142"),
    ("$450 000", "1-587-555-0142"),
    ("$1 450 000", "+1 (587) 555-0142"),
    ("MX$1 450 000", "+52 55 5555 0142"),
])
def test_adjacent_price_keeps_phone_binding_exact(engine: PIIEngine, price: str, number: str) -> None:
    vault = PIIVault()
    text = f"Lot 12 {price} {number}"
    result = engine.redact(text, vault)
    assert result.redacted_text == f"Lot 12 {price} <ph_1>"
    assert result.replacements == {"<ph_1>": number}
    assert engine.rehydrate(result.redacted_text, vault).clean_text == text


@pytest.mark.parametrize(("text", "expected"), [
    ("587-555-0142 $450,000", "<ph_1> $450,000"),
    ("$450,000 75201-1234", "$450,000 75201-1234"),
    ("$5250000000", "$5250000000"),
    ("Cypress II $450 K, Lot 12", "Cypress II $450 K, Lot 12"),
    ("Budget 450,000 and ZIP 75201", "Budget 450,000 and ZIP 75201"),
    ("Budget 587 555 0142", "Budget <ph_1>"),
    ("Budget 450,000 <ph_1>", "Budget 450,000 <ph_1>"),
])
def test_prices_keep_other_text_intact(engine: PIIEngine, text: str, expected: str) -> None:
    result = engine.redact(text, PIIVault())
    assert result.redacted_text == expected


@pytest.mark.parametrize(("prefix", "number", "prompt"), [
    ("", "+52 55 5555 0142", None),
    ("", "+52-442-555-0142", None),
    ("", "+525555550142", None),
    ("Phone: ", "525555550142", None),
    ("Text me at ", "52 55 5555 0142", None),
    ("Teléfono: ", "55 5555 0142", None),
    ("", "525555550142", PHONE_PROMPT),
    ("", "55 5555 0142", PHONE_PROMPT),
    ("$450,000 ", "525555550142", PHONE_PROMPT),
])
def test_mexican_phone_formats_bind_the_entire_number(engine, prefix, number, prompt):
    vault = PIIVault()
    result = engine.redact(f"{prefix}{number}", vault, previous_assistant_message=prompt)
    assert result.redacted_text == f"{prefix}<ph_1>"
    assert result.replacements == {"<ph_1>": number}
    assert engine.rehydrate(result.redacted_text, vault).clean_text == f"{prefix}{number}"


@pytest.mark.parametrize(("text", "prompt"), [
    ("525555550142", None),
    ("525555550142", "What is your property ID?"),
    ("55 5555 0142", "Is the phone booth still in the model home?"),
    ("Property ID 721234567890", PHONE_PROMPT),
    ("Listing ID: 525555550142", PHONE_PROMPT),
    ("Property reference +52 55 5555 0142", PHONE_PROMPT),
    ("+52 55 5555 01423", PHONE_PROMPT),
    ("+52 55 5555 0142.50", PHONE_PROMPT),
])
def test_mexican_phone_rule_keeps_ambiguous_or_invalid_values_visible(engine, text, prompt):
    result = engine.redact(text, PIIVault(), previous_assistant_message=prompt)
    assert result.redacted_text == text
    assert result.replacements == {}


def test_previously_supplied_mexican_phone_stays_masked_without_a_cue(engine):
    number = "525555550142"
    vault = PIIVault()
    first = engine.redact(number, vault, previous_assistant_message=PHONE_PROMPT)
    assert first.redacted_text == "<ph_1>"
    followup = engine.redact(f"Use {number} tomorrow.", vault)
    assert followup.redacted_text == "Use <ph_1> tomorrow."
    assert vault.items() == {"<ph_1>": number}
