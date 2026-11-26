import pytest

from src.pii_engine import PIIEngine
from src.pii_vault import PIIVault
from src.transcript_replay import TranscriptTurn, replay_transcript


EMAIL_PROMPT = "What's the best email to send the floor plan to?"
NAME_FOLLOW_UP = "Thanks! I've got your email. What's your first name?"


@pytest.mark.parametrize(
    ("prompt", "text", "expected", "replacements"),
    [
        (EMAIL_PROMPT, "\navery.quenby@ exmaple.com", "\n<em_1>", {"<em_1>": "avery.quenby@exmaple.com"}),
        (NAME_FOLLOW_UP, "\nAvery. avery.quenby@ example.com", "\n<fn_1>. <em_1>",
         {"<fn_1>": "Avery", "<em_1>": "avery.quenby@example.com"}),
        (EMAIL_PROMPT, "My email address: avery+plans@\tmail.example.com.", "My email address: <em_1>.",
         {"<em_1>": "avery+plans@mail.example.com"}),
    ],
)
def test_contact_reply_masks_the_whole_spaced_address(prompt, text, expected, replacements):
    result = PIIEngine().redact(text, PIIVault(), previous_assistant_message=prompt)

    assert result.redacted_text == expected
    assert result.replacements == replacements


@pytest.mark.parametrize(
    ("prompt", "text"),
    [
        (None, "avery.quenby@ example.com"),
        ("Which community are you looking at?", "avery.quenby@ example.com"),
        (EMAIL_PROMPT, "Meet @ example.com"),
        (EMAIL_PROMPT, "We meet@ example.com for the tour"),
        (EMAIL_PROMPT, "avery.quenby@\nexample.com"),
        (EMAIL_PROMPT, "avery.quenby@ example..com"),
    ],
)
def test_domain_gap_does_not_redact_unprompted_or_unbounded_text(prompt, text):
    result = PIIEngine().redact(text, PIIVault(), previous_assistant_message=prompt)

    assert result.redacted_text == text
    assert result.replacements == {}


def test_replay_keeps_typo_and_correction_distinct_and_reuses_compact_email():
    result = replay_transcript(
        [
            TranscriptTurn("assistant", EMAIL_PROMPT),
            TranscriptTurn("user", "avery.quenby@ exmaple.com"),
            TranscriptTurn("assistant", NAME_FOLLOW_UP),
            TranscriptTurn("user", "Avery. avery.quenby@ example.com"),
            TranscriptTurn("user", "avery.quenby@example.com"),
        ],
        engine=PIIEngine(),
    )

    assert [turn.redacted_text for turn in result.user_turns] == ["<em_1>", "<fn_1>. <em_2>", "<em_2>"]
    assert result.token_to_value == {
        "<em_1>": "avery.quenby@exmaple.com", "<fn_1>": "Avery", "<em_2>": "avery.quenby@example.com",
    }
