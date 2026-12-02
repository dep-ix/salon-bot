"""Client name and phone: validation, normalization, display (only Russian and Kazakh +7 numbers)."""

from __future__ import annotations

import re

PHONE_ALLOWED = re.compile(r"^[\d\s()+\-.]+$")
COUNTRY_CODE = "7"
NATIONAL_LENGTH = 10  # digits after +7
TRUNK_PREFIX = "8"  # Russian "8 999 …" = "+7 999 …"

NAME_MIN_LENGTH = 2
NAME_MAX_LENGTH = 50
NAME_ALLOWED = re.compile(r"^[^\W\d_]+(?:[ '\-.][^\W\d_]+)*\.?$")  # letters, single separators


def normalize_phone(raw: str) -> str | None:
    """Returns +7XXXXXXXXXX or None if the input is not a +7 number."""
    text = raw.strip()
    if not text or not PHONE_ALLOWED.match(text):
        return None
    if text.count("+") > 1 or ("+" in text and not text.startswith("+")):
        return None
    digits = re.sub(r"\D", "", text)
    has_plus = text.startswith("+")

    if len(digits) == NATIONAL_LENGTH and not has_plus:
        national = digits
    elif len(digits) == NATIONAL_LENGTH + 1 and digits.startswith(COUNTRY_CODE):
        national = digits[1:]
    elif len(digits) == NATIONAL_LENGTH + 1 and digits.startswith(TRUNK_PREFIX) and not has_plus:
        national = digits[1:]
    else:
        return None
    return f"+{COUNTRY_CODE}{national}"


def _national(phone: str) -> str:
    return phone.removeprefix(f"+{COUNTRY_CODE}")


def format_phone(phone: str) -> str:
    """+79990004567 -> «+7 999 000-45-67»."""
    n = _national(phone)
    return f"+{COUNTRY_CODE} {n[:3]} {n[3:6]}-{n[6:8]}-{n[8:]}"


def mask_phone(phone: str) -> str:
    """+79990004567 -> «+7 9** ***-45-67»."""
    n = _national(phone)
    return f"+{COUNTRY_CODE} {n[0]}** ***-{n[6:8]}-{n[8:]}"


def normalize_name(raw: str | None) -> str | None:
    """Collapses spaces; returns None if it is not a plausible name."""
    if raw is None:
        return None
    name = " ".join(raw.split())
    if not NAME_MIN_LENGTH <= len(name) <= NAME_MAX_LENGTH:
        return None
    if not NAME_ALLOWED.match(name):
        return None
    return name
