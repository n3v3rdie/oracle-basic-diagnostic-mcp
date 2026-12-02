from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

import oracledb

from app.connection import classify_query_error
from app.queries import get_query


def _normalize_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat(sep="T", timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def rows_to_dicts(cursor: oracledb.Cursor) -> list[dict[str, Any]]:
    columns = [col[0].lower() for col in cursor.description or []]
    result: list[dict[str, Any]] = []
    for row in cursor:
        item = {columns[i]: _normalize_value(row[i]) for i in range(len(columns))}
        result.append(item)
    return result


class SectionResult:
    def __init__(
        self,
        name: str,
        status: str,
        data: Any = None,
        views: list[str] | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        limitation: str | None = None,
        row_count: int = 0,
    ):
        self.name = name
        self.status = status
        self.data = data if data is not None else {}
        self.views = views or []
        self.error_code = error_code
        self.error_message = error_message
        self.limitation = limitation
        self.row_count = row_count


class OracleRepository:
    def __init__(self, conn: oracledb.Connection, password: str | None = None):
        self.conn = conn
        self.password = password

    def fetch_all(self, query_id: str, binds: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        sql = get_query(query_id)
        with self.conn.cursor() as cursor:
            cursor.execute(sql, binds or {})
            return rows_to_dicts(cursor)

    def fetch_one(self, query_id: str, binds: dict[str, Any] | None = None) -> dict[str, Any] | None:
        rows = self.fetch_all(query_id, binds)
        return rows[0] if rows else None

    def fetch_raw(self, sql: str, binds: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        with self.conn.cursor() as cursor:
            cursor.execute(sql, binds or {})
            return rows_to_dicts(cursor)

    def probe_view(self, view_name: str) -> SectionResult:
        # view_name comes only from server allowlist
        sql = f"SELECT 1 AS ok FROM {view_name} WHERE ROWNUM = 1"
        try:
            rows = self.fetch_raw(sql)
            return SectionResult(
                name=view_name,
                status="ok" if rows else "no_data",
                data={"available": True},
                views=[view_name],
                row_count=len(rows),
            )
        except oracledb.Error as exc:
            code, message = classify_query_error(exc, password=self.password)
            status = "unsupported" if code == "UNSUPPORTED_CAPABILITY" else "error"
            if code == "INSUFFICIENT_PRIVILEGES":
                status = "unsupported"
            return SectionResult(
                name=view_name,
                status=status,
                data={"available": False},
                views=[view_name],
                error_code=code,
                error_message=message,
            )

    def run_section(
        self,
        section: str,
        query_id: str,
        binds: dict[str, Any] | None = None,
        views: list[str] | None = None,
        as_list: bool = True,
    ) -> SectionResult:
        try:
            rows = self.fetch_all(query_id, binds)
            if not rows:
                return SectionResult(
                    name=section,
                    status="no_data",
                    data=[] if as_list else {},
                    views=views,
                    row_count=0,
                    limitation="no rows returned",
                )
            return SectionResult(
                name=section,
                status="ok",
                data=rows if as_list else rows[0],
                views=views,
                row_count=len(rows),
            )
        except oracledb.Error as exc:
            code, message = classify_query_error(exc, password=self.password)
            status = "unsupported" if code in {"UNSUPPORTED_CAPABILITY", "INSUFFICIENT_PRIVILEGES"} else "error"
            return SectionResult(
                name=section,
                status=status,
                data=[] if as_list else {},
                views=views,
                error_code=code,
                error_message=message,
                limitation=message,
            )
