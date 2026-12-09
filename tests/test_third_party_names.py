import pytest

from src.pii_engine import PIIEngine
from src.pii_vault import PIIVault
from src.schemas import AuditReplacementEvidence, replacement_entity
from src.transcript_replay import TranscriptTurn, replay_transcript


def test_explicit_client_name_keeps_the_third_party_role():
    engine = PIIEngine()
    result = engine.redact("My client is Avery Quenby.", PIIVault(),
                           previous_assistant_message="What's your first name?")
    assert result.redacted_text == "My client is <pn_1> <pn_2>."
    assert result.replacements == {"<pn_1>": "Avery", "<pn_2>": "Quenby"}
    assert engine.redact("My client is Maple Realty.", PIIVault()).redacted_text == "My client is Maple Realty."


def test_appraiser_clients_use_separate_tokens_even_when_visitor_shares_a_name():
    engine = PIIEngine()
    vault = PIIVault()
    vault.register("fn", "Avery")
    text = "I am the appraiser for Avery and Lena Quenby. The plan is Cypress II."
    result = engine.redact(text, vault)

    assert result.redacted_text == "I am the appraiser for <pn_1> and <pn_2> <pn_3>. The plan is Cypress II."
    assert result.replacements == {"<pn_1>": "Avery", "<pn_2>": "Lena", "<pn_3>": "Quenby"}
    assert vault.latest_token_for_entity("fn") == "<fn_1>"
    assert vault.latest_token_for_entity("ln") is None
    restored = PIIVault.from_snapshot(vault.snapshot())
    assert engine.rehydrate(result.redacted_text, restored).clean_text == text


@pytest.mark.parametrize("label", [
    "Original owner was",
    "The previous owner was",
    "The prior owner was",
    "The former owners were",
    "The last owners were",
    "The old owner was",
    "The old homeowners were",
])
def test_former_owner_surname_variations(label):
    text = f"The home is at 123 Mockingbird Lane. {label} Quenby."
    result = PIIEngine().redact(text, PIIVault())
    assert result.redacted_text == f"The home is at 123 Mockingbird Lane. {label} <pn_1>."
    assert result.replacements == {"<pn_1>": "Quenby"}


def test_coordinated_former_owners_have_one_shared_surname_token():
    result = PIIEngine().redact("The old owners were Avery & Lena Quenby.", PIIVault())
    assert result.redacted_text == "The old owners were <pn_1> & <pn_2> <pn_3>."


@pytest.mark.parametrize("text", [
    "The previous owner was Example Realty.",
    "The old owners were Acme Builders and Example Realty.",
    "The last owner was Brookside.",
    "The original builder was Quenby.",
    "The old owner was Building 12.",
    "The prior owner was LLC.",
    "I am the appraiser for Dallas and Austin Homes.",
])
def test_third_party_context_preserves_business_and_property_values(text):
    result = PIIEngine().redact(text, PIIVault(), non_name_allowlist=["Brookside"])
    assert result.redacted_text == text


def test_replay_keeps_third_party_evidence_typed():
    result = replay_transcript(
        [
            TranscriptTurn("user", "The previous owner was Quenby."),
            TranscriptTurn("assistant", "What is your last name?"),
            TranscriptTurn("user", "Quenby"),
        ],
        engine=PIIEngine(),
    )
    assert [turn.redacted_text for turn in result.user_turns] == [
        "The previous owner was <pn_1>.", "<ln_1>",
    ]
    evidence = AuditReplacementEvidence(
        token="<pn_1>", entity=replacement_entity("<pn_1>"), value="Quenby",
    )
    assert evidence.entity == "pn"


@pytest.mark.parametrize(
    ("previous", "text", "expected"),
    [
        (
            "I can register them for the tour. What's the best way to reach them?",
            "Let's book the appointment. Best way to reach them is email. Avery Quenby, <em_1>",
            "Let's book the appointment. Best way to reach them is email. <pn_1> <pn_2>, <em_1>",
        ),
        ("Thanks! What's their first name?", "Avery and Lena", "<pn_1> and <pn_2>"),
        ("Could you share your buyer’s first name?", "Avery & Lena.", "<pn_1> & <pn_2>."),
        (
            None,
            "I am <fn_1> <ln_1> <ph_1>...buyer avery Quenby",
            "I am <fn_1> <ln_1> <ph_1>...buyer <pn_1> <pn_2>",
        ),
        (
            "Your realtor info is saved. What is your phone number?",
            "Avery Quenby is her name and my number is <ph_1>, but I prefer no calls",
            "<pn_1> <pn_2> is her name and my number is <ph_1>, but I prefer no calls",
        ),
        (
            None,
            "My real estate agent is Avery Quenby.",
            "My real estate agent is <pn_1> <pn_2>.",
        ),
    ],
)
def test_buyer_and_realtor_role_context(previous, text, expected):
    result = PIIEngine().redact(text, PIIVault(), previous_assistant_message=previous)
    assert result.redacted_text == expected
    assert set(result.replacements) == {"<pn_1>", "<pn_2>"}


def test_buyer_reference_and_chatting_realtor_signature_have_distinct_bindings():
    engine = PIIEngine()
    vault = PIIVault()
    text = (
        "My buyer avery Quenby is looking for a home with one floor. "
        "Lena Hargrove 202-555-0143 Example Group Real Estate"
    )
    result = engine.redact(text, vault)

    assert result.redacted_text == (
        "My buyer <pn_1> <pn_2> is looking for a home with one floor. "
        "<fn_1> <ln_1> <ph_1> Example Group Real Estate"
    )
    assert result.replacements == {
        "<pn_1>": "avery", "<pn_2>": "Quenby",
        "<fn_1>": "Lena", "<ln_1>": "Hargrove", "<ph_1>": "202-555-0143",
    }
    assert engine.rehydrate(result.redacted_text, vault).clean_text == text


@pytest.mark.parametrize(
    ("previous", "text"),
    [
        ("What's your first name?", "Avery and Lena"),
        ("What's their first name?", "Dallas and Austin"),
        ("What's their first name?", "Avery and Example Realty"),
        ("Would you like to receive a brochure?", "Best way to reach them is email. Avery Quenby, <em_1>"),
        (None, "My realtor is Example Realty."),
        (None, "I am the buyer. Buyer Avery Quenby."),
        (None, "My buyer Cedar Grove is looking for a home."),
    ],
)
def test_role_detection_requires_context_and_preserves_scoped_places(previous, text):
    result = PIIEngine().redact(
        text, PIIVault(), previous_assistant_message=previous,
        non_name_allowlist=["Cedar Grove", "Dallas", "Austin"],
    )
    assert not any(token.startswith("<pn_") for token in result.replacements)


def test_chatting_buyer_can_still_identify_themselves():
    result = PIIEngine().redact("My name is Avery Quenby. I am the buyer.", PIIVault())
    assert result.redacted_text == "My name is <fn_1> <ln_1>. I am the buyer."


def test_a_third_person_question_cannot_infer_the_visitors_first_name():
    engine = PIIEngine()
    for prompt, expected in (
        ("What's their first name?", "<pn_1>"),
        ("What's their first name? And what's your first name?", "<fn_1>"),
    ):
        result = engine.redact(
            "Avery", PIIVault(), previous_assistant_message=prompt, pending_name_fields=["first_name"],
        )
        assert result.redacted_text == expected
