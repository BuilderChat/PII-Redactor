"""Recognize explicit visitor-name questions in supported languages."""

import re
import unicodedata


# Each question identifies the visitor's field and must end at question punctuation.
# An optional comma clause covers follow-ups such as "just to confirm".
_QUESTIONS = (
    (r"qual (?:é|e) (?:o )?seu", "primeiro nome", "sobrenome|último nome", "nome completo"),
    (r"quel (?:est|serait) votre", "prénom", "nom de famille", "nom complet"),
    (r"cu[aá]l (?:es|ser[ií]a) (?:tu|su)", "nombre de pila|primer nombre", "apellido", "nombre completo"),
    (
        r"(?:wie lautet (?:ihr|dein)|was ist (?:ihr|dein))",
        "vorname", "nachname|familienname", "vollständiger name",
    ),
    (
        r"qual (?:è|e) il (?:tuo|suo)",
        "nome di battesimo|nome", "cognome", "nome completo",
    ),
    (r"wat is (?:je|jouw|uw)", "voornaam", "achternaam|familienaam", "volledige naam"),
)
_NAME_QUESTIONS = tuple(
    re.compile(
        rf"\b{prefix} (?:(?P<full>{full})|(?P<first>{first})|(?P<last>{last}))"
        r"(?:\s*,[^?.!]{1,80})?\s*\?"
    )
    for prefix, first, last, full in _QUESTIONS
)
_NON_ANSWERS = frozenset({
    "sim", "não", "nao", "obrigado", "obrigada", "prefiro não dizer",
    "oui", "non", "merci", "je préfère ne pas répondre",
    "sí", "si", "no", "gracias", "prefiero no decirlo",
    "ja", "nein", "danke",
    "sì", "grazie", "preferisco non dirlo",
    "nee", "bedankt", "dank je", "liever niet",
})


def _normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def localized_name_request_type(message: str | None) -> str | None:
    if not message:
        return None
    normalized = _normalize(message)
    matches = (match for pattern in _NAME_QUESTIONS for match in pattern.finditer(normalized))
    latest = max(matches, key=lambda match: match.start(), default=None)
    return latest.lastgroup if latest else None


def is_localized_name_non_answer(text: str) -> bool:
    return _normalize(text).rstrip("!.? ") in _NON_ANSWERS
