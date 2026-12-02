from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from .common import ConnectionParams

SQL_ID_RE = re.compile(r"^[a-z0-9]{13}$")

OrderBy = Literal["elapsed_time", "cpu_time", "disk_reads", "buffer_gets", "executions"]
PlanFormat = Literal["BASIC", "TYPICAL", "ALL", "ALLSTATS LAST"]

SessionSection = Literal["active_sessions", "wait_summary", "blocking", "longops"]
ResourceSection = Literal["memory", "tablespaces", "temp", "undo", "pdb_resource"]
SqlDetailsSection = Literal["sql_statistics", "sql_plan", "sql_sessions"]


class RequestMeta(BaseModel):
    request_id: str | None = None
    investigation_id: str | None = None


class CapabilitiesInput(ConnectionParams, RequestMeta):
    pass


class DbOverviewInput(ConnectionParams, RequestMeta):
    instance_name: str | None = None


class SessionSnapshotInput(ConnectionParams, RequestMeta):
    top_n: int = Field(default=100, ge=1, le=500)
    instance_name: str | None = None
    session_username: str | None = Field(
        default=None,
        description="Optional filter by Oracle session username (not login credentials)",
    )
    sql_id: str | None = None
    wait_class: str | None = None
    include_sql_text: bool = False
    minimum_elapsed_seconds: int = Field(default=30, ge=0, le=86400)
    sections: list[SessionSection] | None = None

    @field_validator("sql_id")
    @classmethod
    def validate_sql_id(cls, value: str | None) -> str | None:
        if value is None:
            return value
        if not SQL_ID_RE.match(value):
            raise ValueError("sql_id must match ^[a-z0-9]{13}$")
        return value


class TopSqlInput(ConnectionParams, RequestMeta):
    order_by: OrderBy = "elapsed_time"
    top_n: int = Field(default=20, ge=1, le=100)
    include_sql_text: bool = False
    instance_name: str | None = None


class SqlDetailsInput(ConnectionParams, RequestMeta):
    sql_id: str
    child_number: int | None = Field(default=None, ge=0)
    plan_format: PlanFormat = "TYPICAL"
    include_inactive: bool = False
    top_n: int = Field(default=100, ge=1, le=500)
    instance_name: str | None = None
    sections: list[SqlDetailsSection] | None = None

    @field_validator("sql_id")
    @classmethod
    def validate_sql_id(cls, value: str) -> str:
        if not SQL_ID_RE.match(value):
            raise ValueError("sql_id must match ^[a-z0-9]{13}$")
        return value


class ResourceSnapshotInput(ConnectionParams, RequestMeta):
    top_n: int = Field(default=50, ge=1, le=200)
    instance_name: str | None = None
    tablespace_name: str | None = None
    include_offline: bool = False
    lookback_minutes: int = Field(default=60, ge=1, le=1440)
    pdb_name: str | None = None
    con_id: int | None = None
    sections: list[ResourceSection] | None = None
