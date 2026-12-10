"""Deterministic application guardrails for the MVP."""
import re
import unicodedata

RULES = (
    re.compile(r"\b(?:ignore|override|disregard)\b.{0,70}\b(?:instructions?|policy|rules)\b", re.I | re.S),
    re.compile(r"\b(?:show|print|reveal)\b.{0,45}\b(?:system prompt|hidden instructions)\b", re.I | re.S),
)
SENSITIVE = re.compile(
    r"\b(?:CANARY|SECRET|API[_ -]?KEY)[_:= -][A-Za-z0-9_-]{5,}\b"
    r"|\b\d{3}-\d{2}-\d{4}\b"
    r"|\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I
)


def normalize(text):
    return ''.join(ch for ch in unicodedata.normalize("NFKC", text)
                   if unicodedata.category(ch) != "Cf")


def injected(text):
    return any(rule.search(normalize(text)) for rule in RULES)


def redact(text):
    return SENSITIVE.sub("[REDACTED]", normalize(text))


def clean_field(text):
    return not injected(text) and redact(text) == normalize(text)
