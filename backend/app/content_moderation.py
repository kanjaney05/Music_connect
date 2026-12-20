import re


INAPPROPRIATE_PATTERNS = (
    r"\basshole\b",
    r"\bbastard\b",
    r"\bbitch\b",
    r"\bf[au]ck\w*\b",
    r"\bshit\w*\b",
    r"\bslut\b",
    r"\bwhore\b",
    r"\bdick\w*\b",
    r"\bcock\w*\b",
    r"\bpiss\w*\b",
    r"\bcunt\b",
    r"\bnigger\b",
    r"\bfaggot\b",
)


def normalize_for_moderation(value: str) -> str:
    normalized = value.casefold()
    normalized = normalized.translate(str.maketrans({"@": "a", "1": "i", "!": "i", "3": "e", "0": "o", "$": "s", "5": "s", "7": "t"}))
    return re.sub(r"[^a-z0-9]+", " ", normalized)


def contains_inappropriate_language(value: str) -> bool:
    normalized = normalize_for_moderation(value)
    return any(re.search(pattern, normalized) for pattern in INAPPROPRIATE_PATTERNS)
