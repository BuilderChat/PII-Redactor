import pytest

from src.pii_engine import PIIEngine
from src.pii_vault import PIIVault


FIRST_NAME_PROMPT = "Just to confirm, what's your first name?"
LAST_NAME_PROMPT = "And what's your last name?"


@pytest.mark.parametrize(
    ("prompt", "text", "redacted", "values"),
    [
        (FIRST_NAME_PROMPT, "Avery, thanks for your help", "<fn_1>, thanks for your help", {"<fn_1>": "Avery"}),
        (FIRST_NAME_PROMPT, "Avery, thanks.", "<fn_1>, thanks.", {"<fn_1>": "Avery"}),
        (FIRST_NAME_PROMPT, "Avery thanks", "<fn_1> thanks", {"<fn_1>": "Avery"}),
        (FIRST_NAME_PROMPT, "thank you, avery.", "thank you, <fn_1>.", {"<fn_1>": "avery"}),
        (FIRST_NAME_PROMPT, "Avery, please.", "<fn_1>, please.", {"<fn_1>": "Avery"}),
        (FIRST_NAME_PROMPT, "Avery works for me.", "<fn_1> works for me.", {"<fn_1>": "Avery"}),
        (FIRST_NAME_PROMPT, "Please put Avery down.", "Please put <fn_1> down.", {"<fn_1>": "Avery"}),
        (LAST_NAME_PROMPT, "Quenby, please.", "<ln_1>, please.", {"<ln_1>": "Quenby"}),
        (FIRST_NAME_PROMPT, "Thanks, Avery.", "Thanks, <fn_1>.", {"<fn_1>": "Avery"}),
        (FIRST_NAME_PROMPT, "\nThank you! José.", "\nThank you! <fn_1>.", {"<fn_1>": "José"}),
        (FIRST_NAME_PROMPT, "José. Thank you!", "<fn_1>. Thank you!", {"<fn_1>": "José"}),
        (FIRST_NAME_PROMPT, "José. Thank you for your time.", "<fn_1>. Thank you for your time.",
         {"<fn_1>": "José"}),
        (LAST_NAME_PROMPT, "Thank you. It’s Quenby.", "Thank you. It’s <ln_1>.", {"<ln_1>": "Quenby"}),
        (LAST_NAME_PROMPT, "Thanks! It is Quenby", "Thanks! It is <ln_1>", {"<ln_1>": "Quenby"}),
        (FIRST_NAME_PROMPT, "\navery  quenby request for all available lots",
         "\n<fn_1>  <ln_1> request for all available lots", {"<fn_1>": "avery", "<ln_1>": "quenby"}),
        (FIRST_NAME_PROMPT, "maretelle quinlaven request for all nearby vacant lots available",
         "<fn_1> <ln_1> request for all nearby vacant lots available",
         {"<fn_1>": "maretelle", "<ln_1>": "quinlaven"}),
    ],
)
def test_name_reply_with_bounded_follow_up(prompt, text, redacted, values):
    result = PIIEngine().redact(text, PIIVault(), previous_assistant_message=prompt)
    assert result.redacted_text == redacted
    assert result.replacements == values


@pytest.mark.parametrize(
    ("prompt", "text"),
    [
        (FIRST_NAME_PROMPT, "Great, thanks for your help"),
        (FIRST_NAME_PROMPT, "Great, thanks."),
        (FIRST_NAME_PROMPT, "No, thanks."),
        (FIRST_NAME_PROMPT, "Thanks, team."),
        (FIRST_NAME_PROMPT, "Thanks, Austin."),
        (FIRST_NAME_PROMPT, "Austin, thanks."),
        (FIRST_NAME_PROMPT, "Austin works for me."),
        (FIRST_NAME_PROMPT, "Please put that down."),
        (LAST_NAME_PROMPT, "Tomorrow, please."),
        (LAST_NAME_PROMPT, "Later."),
        (LAST_NAME_PROMPT, "Thanks. Tomorrow, please."),
        ("Can I get your first and last name?", "Austin."),
        ("Can I get your first and last name?", "Cedar Grove"),
        (FIRST_NAME_PROMPT, "Austin, thanks for your help"),
        (FIRST_NAME_PROMPT, "Cedar Grove request for all available lots"),
        (FIRST_NAME_PROMPT, "sales office request for all available lots"),
        (LAST_NAME_PROMPT, "Thank you. It’s fine."),
        (LAST_NAME_PROMPT, "Thank you. It’s Cedar Grove."),
        (LAST_NAME_PROMPT, "Thank you. It’s Austin."),
        ("Which type of inventory are you looking for?", "avery quenby request for all available lots"),
        ("Which community are you looking in?", "Avery, thanks for your help"),
        ("Which community are you looking in?", "Thanks, Avery."),
        ("Which community are you looking in?", "Avery, thanks."),
    ],
)
def test_ordinary_replies_and_scoped_property_names_stay_visible(prompt, text):
    result = PIIEngine().redact(
        text,
        PIIVault(),
        previous_assistant_message=prompt,
        non_name_allowlist=["Austin", "Cedar Grove"],
    )
    assert result.redacted_text == text
    assert result.replacements == {}


def test_unaccepted_spaced_email_does_not_supply_name_context():
    result = PIIEngine().redact(
        "Avery. avery.quenby@ example.com",
        PIIVault(),
        previous_assistant_message=FIRST_NAME_PROMPT,
    )
    assert result.redacted_text == "Avery. avery.quenby@ example.com"
