"""Redact secrets before they reach logs, prompts or artifacts (docs 16.3, 21.1)."""

from __future__ import annotations

import re
from typing import Any

SENSITIVE_KEYS = (
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "authorization",
    "access_key",
    "credential",
    "session",
    "private_key",
)

# (pattern, keep the captured prefix) - prefixes such as "Bearer " stay readable.
_PATTERNS = [
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]+"), True),
    (re.compile(r"(?i)gh[pousr]_[A-Za-z0-9]{16,}"), False),
    (re.compile(r"(?i)sk-[A-Za-z0-9]{16,}"), False),
    (re.compile(r"(?i)xox[baprs]-[A-Za-z0-9-]{10,}"), False),
]

REDACTED = "***redacted***"


def redact_text(text: str) -> str:
    result = text
    for pattern, keep_prefix in _PATTERNS:
        if keep_prefix:
            result = pattern.sub(lambda match: f"{match.group(1)}{REDACTED}", result)
        else:
            result = pattern.sub(REDACTED, result)
    return result


def redact_mapping(values: dict[str, Any]) -> dict[str, Any]:
    redacted: dict[str, Any] = {}
    for key, value in values.items():
        if any(marker in key.lower() for marker in SENSITIVE_KEYS):
            redacted[key] = REDACTED
        elif isinstance(value, dict):
            redacted[key] = redact_mapping(value)
        elif isinstance(value, str):
            redacted[key] = redact_text(value)
        else:
            redacted[key] = value
    return redacted
