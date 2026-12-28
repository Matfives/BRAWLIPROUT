"""Lecture stricte des champs des objets API et des archives JSON."""


def as_dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def text_or(value, fallback: str) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else fallback


def integer_or_none(value) -> int | None:
    return value if type(value) is int else None
