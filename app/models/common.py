from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, SecretStr


Status = Literal["ok", "partial", "no_data", "unsupported", "error"]
DataQualityStatus = Literal["complete", "partial", "empty", "error"]


class ConnectionParams(BaseModel):
    connection_string: str = Field(..., min_length=1, description="Easy Connect or connect descriptor")
    username: str = Field(..., min_length=1)
    password: SecretStr = Field(..., min_length=1)


class DatabaseInfo(BaseModel):
    dbid: int | None = None
    name: str | None = None
    db_unique_name: str | None = None
    cdb: bool | None = None
    version: str | None = None
    connected_as: str | None = None


class TargetInfo(BaseModel):
    instance_name: str | None = None
    pdb_name: str | None = None
    con_id: int | None = None


class SourceInfo(BaseModel):
    service: str
    tool: str
    views: list[str] = Field(default_factory=list)


class DataQuality(BaseModel):
    status: DataQualityStatus = "complete"
    section_status: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class MetaInfo(BaseModel):
    request_id: str | None = None
    investigation_id: str | None = None
    execution_ms: int = 0
    row_count: int = 0
    truncated: bool = False


class ErrorInfo(BaseModel):
    code: str
    message: str


class ResponseEnvelope(BaseModel):
    status: Status
    database: DatabaseInfo = Field(default_factory=DatabaseInfo)
    target: TargetInfo = Field(default_factory=TargetInfo)
    source: SourceInfo
    observed_at: str
    data: dict[str, Any] = Field(default_factory=dict)
    data_quality: DataQuality = Field(default_factory=DataQuality)
    meta: MetaInfo = Field(default_factory=MetaInfo)
    error: ErrorInfo | None = None


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def ok_envelope(
    *,
    tool: str,
    service: str,
    data: dict[str, Any],
    views: list[str] | None = None,
    database: DatabaseInfo | None = None,
    target: TargetInfo | None = None,
    section_status: dict[str, str] | None = None,
    warnings: list[str] | None = None,
    limitations: list[str] | None = None,
    execution_ms: int = 0,
    row_count: int = 0,
    truncated: bool = False,
    request_id: str | None = None,
    investigation_id: str | None = None,
    status: Status | None = None,
) -> dict[str, Any]:
    section_status = section_status or {}
    warnings = warnings or []
    limitations = limitations or []

    if status is None:
        if any(v in {"error", "unsupported"} for v in section_status.values()) and any(
            v == "ok" for v in section_status.values()
        ):
            status = "partial"
        elif section_status and all(v == "no_data" for v in section_status.values()):
            status = "no_data"
        elif section_status and all(v in {"error", "unsupported"} for v in section_status.values()):
            status = "error" if any(v == "error" for v in section_status.values()) else "unsupported"
        else:
            status = "ok"

    if any(v != "ok" for v in section_status.values()):
        dq_status: DataQualityStatus = "partial"
    elif row_count == 0 and status == "no_data":
        dq_status = "empty"
    else:
        dq_status = "complete"

    envelope = ResponseEnvelope(
        status=status,
        database=database or DatabaseInfo(),
        target=target or TargetInfo(),
        source=SourceInfo(service=service, tool=tool, views=views or []),
        observed_at=utc_now_iso(),
        data=data,
        data_quality=DataQuality(
            status=dq_status,
            section_status=section_status,
            warnings=warnings,
            limitations=limitations,
        ),
        meta=MetaInfo(
            request_id=request_id,
            investigation_id=investigation_id,
            execution_ms=execution_ms,
            row_count=row_count,
            truncated=truncated,
        ),
        error=None,
    )
    return envelope.model_dump()


def error_envelope(
    *,
    tool: str,
    service: str,
    code: str,
    message: str,
    execution_ms: int = 0,
    request_id: str | None = None,
    investigation_id: str | None = None,
    database: DatabaseInfo | None = None,
    target: TargetInfo | None = None,
) -> dict[str, Any]:
    envelope = ResponseEnvelope(
        status="error",
        database=database or DatabaseInfo(),
        target=target or TargetInfo(),
        source=SourceInfo(service=service, tool=tool, views=[]),
        observed_at=utc_now_iso(),
        data={},
        data_quality=DataQuality(status="error"),
        meta=MetaInfo(
            request_id=request_id,
            investigation_id=investigation_id,
            execution_ms=execution_ms,
        ),
        error=ErrorInfo(code=code, message=message),
    )
    return envelope.model_dump()
