"""Local name evidence for candidates supported by conversation structure."""

import json
import logging
import unicodedata
from functools import lru_cache
from pathlib import Path

LOGGER = logging.getLogger(__name__)
DATA_FILE = Path(__file__).resolve().parents[1] / "name_gazetteer.json"


def _normalize(value: str) -> str:
    return "".join(
        char for char in unicodedata.normalize("NFD", value.casefold())
        if not unicodedata.combining(char)
    )


@lru_cache(maxsize=1)
def _load_name_sets() -> tuple[frozenset[str], frozenset[str]]:
    try:
        data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
        first, last = data["first_names"], data["last_names"]
        if not all(
            isinstance(group, list) and all(isinstance(value, str) for value in group)
            for group in (first, last)
        ):
            raise ValueError("Expected two arrays of names")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        LOGGER.warning("redactor_name_gazetteer_unavailable error_type=%s", type(exc).__name__)
        return frozenset(), frozenset()
    return frozenset(map(_normalize, first)), frozenset(map(_normalize, last))


def corroborates_name_pair(first: str, last: str) -> bool:
    first_names, last_names = _load_name_sets()
    return _normalize(first) in first_names or _normalize(last) in last_names


def is_known_given_name(value: str) -> bool:
    first_names, _ = _load_name_sets()
    return _normalize(value) in first_names
