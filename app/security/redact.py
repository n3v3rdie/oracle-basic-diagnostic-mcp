from __future__ import annotations

import re
from typing import Any


_PASSWORD_PATTERNS = [
    re.compile(r"(password\s*=\s*)([^\s]+)", re.IGNORECASE),
    re.compile(r"(pwd\s*=\s*)([^\s]+)", re.IGNORECASE),
    re.compile(r"(/\s*)([^@\s/]+)(@)", re.IGNORECASE),  # user/password@dsn
]


def redact_secrets(text: str, password: str | None = None) -> str:
    if not text:
        return text
    redacted = text
    if password:
        redacted = redacted.replace(password, "***")
    for pattern in _PASSWORD_PATTERNS:
        redacted = pattern.sub(r"\1***\3" if pattern.groups == 3 else r"\1***", redacted)
    return redacted


def redact_oracle_error(exc: BaseException, password: str | None = None) -> str:
    return redact_secrets(str(exc), password=password)


def safe_connection_label(connection_string: str) -> str:
    """Return a log-safe label for a connection string."""
    value = connection_string.strip()
    if "@" in value:
        value = value.split("@", 1)[-1]
    return redact_secrets(value)[:200]
