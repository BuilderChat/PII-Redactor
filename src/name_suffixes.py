"""Distinguish a registered plan label from an apparent name with a suffix."""

PERSON_SUFFIX_PATTERN = r"jr|sr|ii|iii|iv"
PLAN_OR_PERSON_SUFFIXES = frozenset(PERSON_SUFFIX_PATTERN.split("|"))


def _is_minor_typo(value: str, registered: str) -> bool:
    if abs(len(value) - len(registered)) > 1:
        return False
    if len(value) == len(registered):
        differences = [
            index for index, (actual, expected) in enumerate(zip(value, registered)) if actual != expected
        ]
        if len(differences) == 1:
            return True
        if len(differences) != 2:
            return False
        left, right = differences
        return right == left + 1 and value[left:right + 1] == registered[left:right + 1][::-1]

    shorter, longer = sorted((value, registered), key=len)
    mismatch = next(
        (index for index, (actual, expected) in enumerate(zip(shorter, longer)) if actual != expected),
        len(shorter),
    )
    return shorter[mismatch:] == longer[mismatch + 1:]


def is_registered_suffixed_term(normalized: str, non_name_terms: set[str]) -> bool:
    base, separator, suffix = normalized.rpartition(" ")
    if not separator or suffix not in PLAN_OR_PERSON_SUFFIXES:
        return False
    if normalized in non_name_terms:
        return True

    word_count = len(base.split())
    if not 5 <= len(base) <= 64 or word_count > 4:
        return False
    ending = f" {suffix}"
    for registered in non_name_terms:
        if abs(len(normalized) - len(registered)) > 1 or not registered.endswith(ending):
            continue
        registered_base = registered.removesuffix(ending)
        if len(registered_base.split()) == word_count and _is_minor_typo(base, registered_base):
            return True
    return False
