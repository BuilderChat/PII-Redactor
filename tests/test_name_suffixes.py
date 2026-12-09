import pytest

from src.name_suffixes import is_registered_suffixed_term
from src.pii_engine import PIIEngine
from src.pii_vault import PIIVault


@pytest.mark.parametrize('prompt', [
    'Which floor plan are you interested in?',
    "What's your first name?",
    "What's your full name?",
])
@pytest.mark.parametrize('label', ['Cypress II', 'cypres ii', 'Cyprses II'])
def test_scoped_floor_plan_survives_different_prompts(label, prompt):
    result = PIIEngine().redact(
        label, PIIVault(), previous_assistant_message=prompt, non_name_allowlist=['Cypress II'],
    )

    assert result.redacted_text == label
    assert result.replacements == {}


@pytest.mark.parametrize('label', ['cypres iii', 'cyprs ii', 'the cypres ii'])
def test_near_match_requires_same_suffix_and_one_typo(label):
    assert not is_registered_suffixed_term(label, {'cypress ii'})


@pytest.mark.parametrize(('reply', 'expected', 'surname'), [
    ('Avery Quenby Jr.', '<fn_1> <ln_1>.', 'Quenby Jr'),
    ('Avery Quenby, Jr.', '<fn_1> <ln_1>.', 'Quenby, Jr'),
    ('Avery Morgan Quenby Jr.', '<fn_1> <mn1_1> <ln_1>.', 'Quenby Jr'),
])
def test_prompted_name_keeps_suffix_with_surname(reply, expected, surname):
    engine, vault = PIIEngine(), PIIVault()
    result = engine.redact(reply, vault, previous_assistant_message="What's your full name?")
    assert result.redacted_text == expected
    assert result.replacements['<ln_1>'] == surname
    assert engine.rehydrate(result.redacted_text, vault).clean_text == reply


@pytest.mark.parametrize('suffix', ['jr', 'Sr.', 'II', 'IV'])
def test_two_person_surname_suffix_is_stored_and_rehydrated(suffix):
    engine, vault = PIIEngine(), PIIVault()
    text = f'Avery Quenby {suffix} & Erika Canela III.'
    result = engine.redact(text, vault, previous_assistant_message="What's your first name?")

    assert result.redacted_text == '<fn_1> <ln_1> & <fn_2> <ln_2>.'
    assert result.replacements['<ln_1>'] == f'Quenby {suffix}'
    assert result.replacements['<ln_2>'] == 'Canela III'
    assert engine.rehydrate(result.redacted_text, vault).clean_text == text


@pytest.mark.parametrize(('text', 'expected'), [
    ('Cypres II & Hampton III', 'Cypres II & Hampton III'),
    ('Cypres II & Avery Quenby Jr', 'Cypres II & <fn_1> <ln_1>'),
    ('Avery Quenby Jr & Cypres II', '<fn_1> <ln_1> & Cypres II'),
])
def test_coordinated_reply_preserves_plans_and_masks_corroborated_names(text, expected):
    result = PIIEngine().redact(
        text, PIIVault(), previous_assistant_message="What's your first name?",
        non_name_allowlist=['Cypress II', 'Hampton III'],
    )

    assert result.redacted_text == expected
