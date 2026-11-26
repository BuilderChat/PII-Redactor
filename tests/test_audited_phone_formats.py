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
