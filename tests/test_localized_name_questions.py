import pytest

from src.pii_engine import PIIEngine
from src.pii_vault import PIIVault


@pytest.mark.parametrize(
    ("first_question", "last_question", "full_question", "non_answer", "property_question"),
    [
        ("Qual é o seu primeiro nome?", "Qual é seu sobrenome, só para confirmar?",
         "Qual é o seu nome completo?", "Obrigado!", "Qual é o nome da comunidade?"),
        ("Quel est votre prénom ?", "Quel est votre nom de famille ?",
         "Quel est votre nom complet ?", "Merci !", "Quel est le nom du constructeur ?"),
        ("¿Cuál es tu nombre de pila?", "¿Cuál es su apellido?",
         "¿Cuál es su nombre completo?", "Gracias", "¿Cuál es el nombre del modelo?"),
        ("Wie lautet Ihr Vorname?", "Wie lautet Ihr Nachname?",
         "Wie lautet Ihr vollständiger Name?", "Danke!", "Wie lautet der Name des Bauunternehmens?"),
        ("Qual è il tuo nome?", "Qual è il suo cognome?",
         "Qual è il tuo nome completo?", "Grazie!", "Qual è il nome del costruttore?"),
        ("Wat is je voornaam?", "Wat is uw achternaam?",
         "Wat is jouw volledige naam?", "Bedankt!", "Wat is de naam van het bouwbedrijf?"),
    ],
)
def test_explicit_localized_name_questions(
    first_question, last_question, full_question, non_answer, property_question,
):
    engine = PIIEngine()
    for prompt, answer, expected in (
        (first_question, "Élodie", "<fn_1>"),
        (last_question, "Müller-López", "<ln_1>"),
        (full_question, "Élodie Müller-López", "<fn_1> <ln_1>"),
        (last_question, non_answer, non_answer),
        (first_question, "Cedar Grove", "Cedar Grove"),
        (property_question, "Élodie", "Élodie"),
    ):
        result = engine.redact(
            answer, PIIVault(), previous_assistant_message=prompt,
            non_name_allowlist=["Cedar Grove"],
        )
        assert result.redacted_text == expected


def test_portuguese_question_after_an_intro():
    result = PIIEngine().redact(
        "Avery", PIIVault(), previous_assistant_message="Ótimo! Para a visita, qual é o seu primeiro nome?",
    )
    assert result.redacted_text == "<fn_1>"


def test_pending_name_field_supplies_the_type_for_a_standalone_localized_reply():
    result = PIIEngine().redact(
        "Doyon", PIIVault(), previous_assistant_message="Quel est votre prénom ?",
        pending_name_fields=["last_name"],
    )
    assert result.redacted_text == "<ln_1>"
