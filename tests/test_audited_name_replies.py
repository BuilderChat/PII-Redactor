import pytest

from src.pii_engine import PIIEngine
from src.pii_vault import PIIVault
from src.transcript_replay import TranscriptTurn, replay_transcript


@pytest.mark.parametrize("prior_binding", [False, True])
def test_contact_method_choice_keeps_channel_words_out_of_name_bindings(prior_binding):
    engine, vault = PIIEngine(), PIIVault()
    if prior_binding:
        vault.register("fn", "Por")
        vault.register("ln", "WhatsApp")
    initial_bindings = vault.items()
    for text, prompt in (
        ("\nPor WhatsApp", "Quer que a equipe envie mais fotos por e-mail ou texto?"),
        ("\nVamos então por emqil", "Prefere que eles sigam só pelo e-mail <em_1>?"),
    ):
        result = engine.redact(text, vault, previous_assistant_message=prompt)
        assert result.redacted_text == text
        assert not result.replacements
    assert vault.items() == initial_bindings


@pytest.mark.parametrize("separator", [" -- ", " — ", ", ", ". "])
def test_full_name_then_repeated_preferred_name_keeps_middle_role(separator):
    engine, vault = PIIEngine(), PIIVault()
    text = f"Avery Morgan Whitcombe{separator}I go by Morgan"
    result = engine.redact(text, vault, previous_assistant_message="What's your first name?")

    assert result.redacted_text == f"<fn_1> <mn1_1> <ln_1>{separator}I go by <mn1_1>"
    assert result.replacements == {"<fn_1>": "Avery", "<mn1_1>": "Morgan", "<ln_1>": "Whitcombe"}
    assert engine.rehydrate(result.redacted_text, vault).clean_text == text


def test_middle_and_preferred_name_followup_reuses_the_middle_binding():
    result = replay_transcript([
        TranscriptTurn("assistant", "What's your first name for the team?"),
        TranscriptTurn("user", "Avery Morgan Whitcombe -- I go by Morgan"),
        TranscriptTurn("assistant", "I have your last name. Which first name should the team use?"),
        TranscriptTurn("user", "<fn_1> is my first name. Morgan is my middle name. Call me Morgan"),
    ], engine=PIIEngine())

    assert result.user_turns[0].redacted_text == "<fn_1> <mn1_1> <ln_1> -- I go by <mn1_1>"
    assert result.user_turns[1].redacted_text == "<fn_1> is my first name. <mn1_1> is my middle name. Call me <mn1_1>"
    assert result.token_to_value == {"<fn_1>": "Avery", "<mn1_1>": "Morgan", "<ln_1>": "Whitcombe"}


@pytest.mark.parametrize(("text", "expected"), [
    ("My middle name is Morgan. Call me Sam.", "My middle name is <mn1_1>. Call me <fn_1>."),
    ("Morgan is my middle name. Call me tomorrow.", "<mn1_1> is my middle name. Call me tomorrow."),
    ("Call me tomorrow.", "Call me tomorrow."),
    ("My middle name is Weston. Call me Weston.", "My middle name is Weston. Call me Weston."),
])
def test_explicit_middle_name_keeps_callback_prose_and_scoped_terms_visible(text, expected):
    result = PIIEngine().redact(text, PIIVault(), non_name_allowlist=["Weston"])
    assert result.redacted_text == expected


def test_contact_method_choice_does_not_suppress_a_real_name_or_phone():
    engine = PIIEngine()
    prompt = "Should the team follow up by email or text?"
    name = engine.redact("My name is Avery Morgan.", PIIVault(), previous_assistant_message=prompt)
    phone = engine.redact("Por WhatsApp: 587-555-0142", PIIVault(), previous_assistant_message=prompt)

    assert name.redacted_text == "My name is <fn_1> <ln_1>."
    assert phone.redacted_text == "Por WhatsApp: <ph_1>"


@pytest.mark.parametrize("separator", [" or ", " and ", " & ", " + ", "/", " / "])
def test_name_choices_in_a_contact_reply_preserve_the_separator(separator):
    text = f"Avery{separator}Maya Whitcombe"
    result = PIIEngine().redact(text, PIIVault(), previous_assistant_message="What's your first name?")
    assert result.redacted_text == f"<fn_1>{separator}<fn_2> <ln_1>"
    assert result.replacements == {"<fn_1>": "Avery", "<fn_2>": "Maya", "<ln_1>": "Whitcombe"}


@pytest.mark.parametrize(("text", "expected"), [
    ("Maya", "<fn_1>"),
    ("Maya.", "<fn_1>."),
    ("Please use Maya.", "Please use <fn_1>."),
    ("Either one", "Either one"),
    ("No thanks", "No thanks"),
    ("Weston", "Weston"),
    ("Cypress II", "Cypress II"),
])
def test_first_name_choice_overrides_old_surname_without_rewriting_it(text, expected):
    vault = PIIVault()
    vault.register("ln", "Maya")
    engine = PIIEngine()
    result = engine.redact(
        text, vault,
        previous_assistant_message="Which name should the team use: Avery or Maya? I'll note Whitcombe as your last name.",
        non_name_allowlist=["Weston", "Cypress II"],
    )
    assert result.redacted_text == expected
    assert engine.rehydrate("<ln_1>", vault).clean_text == "Maya"


def test_bare_choice_has_no_assumed_surname_and_requires_name_context():
    engine = PIIEngine()
    assert engine.redact("Avery/Maya", PIIVault()).redacted_text == "Avery/Maya"
    assert engine.redact(
        "Avery/Maya", PIIVault(), previous_assistant_message="What's your first name?",
    ).redacted_text == "<fn_1>/<fn_2>"


def test_shared_surname_choice_accepts_a_less_common_given_name():
    engine, vault = PIIEngine(), PIIVault()
    prompt = "What's your first name?"
    original = "Avery or Zzavriel Whitcombe"
    assert engine.redact(original, vault, previous_assistant_message=prompt).redacted_text == "<fn_1> or <fn_2> <ln_1>"
    assert engine.redact("Please use Zzavriel.", vault, previous_assistant_message=prompt).redacted_text == "Please use <fn_2>."
    assert engine.redact("Avery or Zzavriel", PIIVault(), previous_assistant_message=prompt).redacted_text == "Avery or Zzavriel"


def test_actual_surname_request_can_follow_a_first_name_clarification():
    prompt = "Which first name should I use for you? What's your last name?"
    assert PIIEngine()._assistant_name_request_type(prompt) == "full"


def test_project_naming_question_is_not_a_first_name_clarification():
    result = PIIEngine().redact(
        "Maya", PIIVault(), previous_assistant_message="Which name should the team use for the development?",
    )
    assert result.redacted_text == "Maya"


def test_polite_name_choice_question_keeps_the_first_name_role():
    result = PIIEngine().redact(
        "Maya", PIIVault(),
        previous_assistant_message="Which name would you like me to use? I'll note Whitcombe as your last name.",
    )
    assert result.redacted_text == "<fn_1>"


@pytest.mark.parametrize(("text", "expected", "bindings"), [
    ("Hi, I’m Barbara! I’m looking for work.", "Hi, I’m <fn_1>! I’m looking for work.", {"<fn_1>": "Barbara"}),
    ("I'm Avery.", "I'm <fn_1>.", {"<fn_1>": "Avery"}),
    ("I’m Avery Morgan\nCan you help?", "I’m <fn_1> <ln_1>\nCan you help?", {"<fn_1>": "Avery", "<ln_1>": "Morgan"}),
    ("Hi..i am Avery Morgan", "Hi..i am <fn_1> <ln_1>", {"<fn_1>": "Avery", "<ln_1>": "Morgan"}),
    ("Hi..i am avery morgan", "Hi..i am <fn_1> <ln_1>", {"<fn_1>": "avery", "<ln_1>": "morgan"}),
    ("Hi..my name is avery morgan", "Hi..my name is <fn_1> <ln_1>", {"<fn_1>": "avery", "<ln_1>": "morgan"}),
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
    "Hi there that is my email address..i am looking to buy",
    "Well dont worry ... i will phone in...this is wasting my time",
    "Well dont worry …this is Wasting My Time",
    "Hey, it's Cypress II here!",
    "Hey, it’s Weston here!",
    "Hey, it’s Avery here to see a new plan.",
])
def test_opening_self_identification_preserves_prose_and_scoped_terms(text):
    result = PIIEngine().redact(text, PIIVault(), non_name_allowlist=["Weston", "Cypress II"])

    assert result.redacted_text == text
    assert result.replacements == {}


@pytest.mark.parametrize("text", [
    "Hi there..i am looking to buy",
    "...this is wasting my time",
])
def test_name_question_does_not_turn_a_change_of_subject_into_a_name(text):
    vault = PIIVault()
    result = PIIEngine().redact(
        text, vault, previous_assistant_message="What's your full name?",
        pending_name_fields=["first_name", "last_name"],
    )

    assert result.redacted_text == text
    assert vault.items() == {}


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
