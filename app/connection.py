from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import oracledb

from app.config import Settings, get_settings
from app.security.redact import redact_oracle_error


class OracleConnectionError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _ensure_client(settings: Settings) -> None:
    if settings.thick_mode:
        oracledb.init_oracle_client()


@contextmanager
def oracle_connection(
    connection_string: str,
    username: str,
    password: str,
    settings: Settings | None = None,
) -> Iterator[oracledb.Connection]:
    settings = settings or get_settings()
    _ensure_client(settings)
    timeout_ms = settings.query_timeout_sec * 1000
    conn: oracledb.Connection | None = None
    try:
        conn = oracledb.connect(
            user=username,
            password=password,
            dsn=connection_string,
        )
        conn.call_timeout = timeout_ms
        yield conn
    except oracledb.Error as exc:
        message = redact_oracle_error(exc, password=password)
        text = str(exc).lower()
        if "timeout" in text or "timed out" in text:
            raise OracleConnectionError("CONNECTION_TIMEOUT", message) from exc
        raise OracleConnectionError("DATABASE_UNAVAILABLE", message) from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def classify_query_error(exc: BaseException, password: str | None = None) -> tuple[str, str]:
    message = redact_oracle_error(exc, password=password)
    text = str(exc).lower()
    if "timeout" in text or "timed out" in text or "dpi-1067" in text:
        return "QUERY_TIMEOUT", message
    if "ora-00942" in text or "ora-01031" in text:
        return "INSUFFICIENT_PRIVILEGES", message
    if "ora-00904" in text or "ora-02021" in text:
        return "UNSUPPORTED_CAPABILITY", message
    return "QUERY_FAILED", message
