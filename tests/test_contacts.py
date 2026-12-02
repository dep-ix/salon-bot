from __future__ import annotations

import pytest

from bot.utils.contacts import format_phone, mask_phone, normalize_name, normalize_phone


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("8 777 123 45 67", "+77771234567"),
        ("+7 (777) 123-45-67", "+77771234567"),
        ("777 123 45 67", "+77771234567"),
        ("89991234567", "+79991234567"),
        ("+79991234567", "+79991234567"),
        ("79991234567", "+79991234567"),  # what Telegram sends in a shared contact
        ("8(999)123-45-67", "+79991234567"),
        ("  +7 999 123 45 67  ", "+79991234567"),
        ("+7.999.123.45.67", "+79991234567"),
    ],
)
def test_normalize_valid(raw: str, expected: str) -> None:
    assert normalize_phone(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "abc",
        "12345",
        "+1 555 123 4567",  # not +7
        "+8 999 123 45 67",
        "8-9OO-123-45-67",  # letters O instead of zeros
        "999123456789",
        "+7 999 123 45 6",
        "7+9991234567",
        "++79991234567",
        "+7 999 123 45 67 доб. 1",
    ],
)
def test_normalize_invalid(raw: str) -> None:
    assert normalize_phone(raw) is None


def test_mask_phone_matches_spec_example() -> None:
    assert mask_phone("+79991234567") == "+7 9** ***-45-67"


def test_format_phone() -> None:
    assert format_phone("+79991234567") == "+7 999 123-45-67"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Анна", "Анна"),
        ("  анна   мария ", "анна мария"),
        ("Anna-Maria", "Anna-Maria"),
        ("Анна Петровна", "Анна Петровна"),
    ],
)
def test_normalize_name_valid(raw: str, expected: str) -> None:
    assert normalize_name(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "А", "Анна2", "😀 Анна", "Ann--a", "x" * 51])
def test_normalize_name_invalid(raw: str | None) -> None:
    assert normalize_name(raw) is None
