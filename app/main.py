from __future__ import annotations

from typing import Any, Literal

from fastmcp import FastMCP
from pydantic import ValidationError
from starlette.requests import Request
from starlette.responses import JSONResponse

from app import __version__
from app.config import get_settings
from app.models.common import error_envelope
from app.models.tools import (
    CapabilitiesInput,
    DbOverviewInput,
    ResourceSnapshotInput,
    SessionSnapshotInput,
    SqlDetailsInput,
    TopSqlInput,
)
from app.services.diagnostics import DiagnosticService

settings = get_settings()
mcp = FastMCP(
    name="Oracle Basic Diagnostic MCP",
    instructions=(
        "Read-only Oracle diagnostics via predefined SQL templates. "
        "Pass connection_string, username, password on every tool call. "
        "Do not invent SQL; choose one of the six tools."
    ),
)
service = DiagnosticService(settings)


@mcp.custom_route("/health/live", methods=["GET"])
async def health_live(_request: Request) -> JSONResponse:
    """Liveness: process is up and responding."""
    return JSONResponse(
        {
            "status": "ok",
            "service": settings.service_name,
            "version": __version__,
        }
    )


@mcp.custom_route("/health/ready", methods=["GET"])
async def health_ready(_request: Request) -> JSONResponse:
    """Readiness: config loaded. Does not probe Oracle (credentials are per-call)."""
    return JSONResponse(
        {
            "status": "ready",
            "service": settings.service_name,
            "version": __version__,
            "query_timeout_sec": settings.query_timeout_sec,
            "mcp_path": settings.mcp_path,
        }
    )


@mcp.custom_route("/version", methods=["GET"])
async def http_version(_request: Request) -> JSONResponse:
    return JSONResponse(
        {
            "service": settings.service_name,
            "version": __version__,
            "query_timeout_sec": settings.query_timeout_sec,
        }
    )


def _validation_error(tool: str, exc: ValidationError) -> dict[str, Any]:
    return error_envelope(
        tool=tool,
        service=settings.service_name,
        code="INVALID_PARAMETER",
        message=str(exc),
    )


@mcp.tool(
    name="get_diagnostic_capabilities",
    description=(
        "Probe Oracle version/topology and which diagnostic views/packages are available "
        "before running heavier checks."
    ),
)
def get_diagnostic_capabilities(
    connection_string: str,
    username: str,
    password: str,
    request_id: str | None = None,
    investigation_id: str | None = None,
) -> dict[str, Any]:
    try:
        params = CapabilitiesInput(
            connection_string=connection_string,
            username=username,
            password=password,
            request_id=request_id,
            investigation_id=investigation_id,
        )
    except ValidationError as exc:
        return _validation_error("get_diagnostic_capabilities", exc)
    return service.get_diagnostic_capabilities(params)


@mcp.tool(
    name="get_db_overview",
    description="Return database identity/role/open_mode and instance status (RAC-aware via GV$INSTANCE).",
)
def get_db_overview(
    connection_string: str,
    username: str,
    password: str,
    instance_name: str | None = None,
    request_id: str | None = None,
    investigation_id: str | None = None,
) -> dict[str, Any]:
    try:
        params = DbOverviewInput(
            connection_string=connection_string,
            username=username,
            password=password,
            instance_name=instance_name,
            request_id=request_id,
            investigation_id=investigation_id,
        )
    except ValidationError as exc:
        return _validation_error("get_db_overview", exc)
    return service.get_db_overview(params)


@mcp.tool(
    name="get_session_snapshot",
    description=(
        "Current snapshot of active sessions, wait-event summary, blocking chains, and long operations. "
        "Not historical."
    ),
)
def get_session_snapshot(
    connection_string: str,
    username: str,
    password: str,
    top_n: int = 100,
    instance_name: str | None = None,
    session_username: str | None = None,
    sql_id: str | None = None,
    wait_class: str | None = None,
    include_sql_text: bool = False,
    minimum_elapsed_seconds: int = 30,
    sections: list[Literal["active_sessions", "wait_summary", "blocking", "longops"]] | None = None,
    request_id: str | None = None,
    investigation_id: str | None = None,
) -> dict[str, Any]:
    try:
        params = SessionSnapshotInput(
            connection_string=connection_string,
            username=username,
            password=password,
            top_n=top_n,
            instance_name=instance_name,
            session_username=session_username,
            sql_id=sql_id,
            wait_class=wait_class,
            include_sql_text=include_sql_text,
            minimum_elapsed_seconds=minimum_elapsed_seconds,
            sections=sections,
            request_id=request_id,
            investigation_id=investigation_id,
        )
    except ValidationError as exc:
        return _validation_error("get_session_snapshot", exc)
    return service.get_session_snapshot(params)


@mcp.tool(
    name="get_top_sql",
    description=(
        "Top-N SQL from GV$SQLSTATS ordered by elapsed_time/cpu_time/disk_reads/buffer_gets/executions. "
        "Values are cumulative cursor counters."
    ),
)
def get_top_sql(
    connection_string: str,
    username: str,
    password: str,
    order_by: Literal["elapsed_time", "cpu_time", "disk_reads", "buffer_gets", "executions"] = "elapsed_time",
    top_n: int = 20,
    include_sql_text: bool = False,
    instance_name: str | None = None,
    request_id: str | None = None,
    investigation_id: str | None = None,
) -> dict[str, Any]:
    try:
        params = TopSqlInput(
            connection_string=connection_string,
            username=username,
            password=password,
            order_by=order_by,
            top_n=top_n,
            include_sql_text=include_sql_text,
            instance_name=instance_name,
            request_id=request_id,
            investigation_id=investigation_id,
        )
    except ValidationError as exc:
        return _validation_error("get_top_sql", exc)
    return service.get_top_sql(params)


@mcp.tool(
    name="get_sql_details",
    description=(
        "Deep dive for one sql_id: cumulative statistics, DBMS_XPLAN.DISPLAY_CURSOR plan, "
        "and current sessions executing it."
    ),
)
def get_sql_details(
    connection_string: str,
    username: str,
    password: str,
    sql_id: str,
    child_number: int | None = None,
    plan_format: Literal["BASIC", "TYPICAL", "ALL", "ALLSTATS LAST"] = "TYPICAL",
    include_inactive: bool = False,
    top_n: int = 100,
    instance_name: str | None = None,
    sections: list[Literal["sql_statistics", "sql_plan", "sql_sessions"]] | None = None,
    request_id: str | None = None,
    investigation_id: str | None = None,
) -> dict[str, Any]:
    try:
        params = SqlDetailsInput(
            connection_string=connection_string,
            username=username,
            password=password,
            sql_id=sql_id,
            child_number=child_number,
            plan_format=plan_format,
            include_inactive=include_inactive,
            top_n=top_n,
            instance_name=instance_name,
            sections=sections,
            request_id=request_id,
            investigation_id=investigation_id,
        )
    except ValidationError as exc:
        return _validation_error("get_sql_details", exc)
    return service.get_sql_details(params)


@mcp.tool(
    name="get_resource_snapshot",
    description=(
        "Resource snapshot: SGA/PGA memory, permanent tablespace usage, TEMP usage/consumers, "
        "UNDO extents/undostat, and live PDB resource metrics."
    ),
)
def get_resource_snapshot(
    connection_string: str,
    username: str,
    password: str,
    top_n: int = 50,
    instance_name: str | None = None,
    tablespace_name: str | None = None,
    include_offline: bool = False,
    lookback_minutes: int = 60,
    pdb_name: str | None = None,
    con_id: int | None = None,
    sections: list[Literal["memory", "tablespaces", "temp", "undo", "pdb_resource"]] | None = None,
    request_id: str | None = None,
    investigation_id: str | None = None,
) -> dict[str, Any]:
    try:
        params = ResourceSnapshotInput(
            connection_string=connection_string,
            username=username,
            password=password,
            top_n=top_n,
            instance_name=instance_name,
            tablespace_name=tablespace_name,
            include_offline=include_offline,
            lookback_minutes=lookback_minutes,
            pdb_name=pdb_name,
            con_id=con_id,
            sections=sections,
            request_id=request_id,
            investigation_id=investigation_id,
        )
    except ValidationError as exc:
        return _validation_error("get_resource_snapshot", exc)
    return service.get_resource_snapshot(params)


@mcp.tool(name="get_service_version", description="Return MCP service version and timeout defaults.")
def get_service_version() -> dict[str, Any]:
    return {
        "service": settings.service_name,
        "version": __version__,
        "query_timeout_sec": settings.query_timeout_sec,
        "tools": [
            "get_diagnostic_capabilities",
            "get_db_overview",
            "get_session_snapshot",
            "get_top_sql",
            "get_sql_details",
            "get_resource_snapshot",
        ],
    }


def main() -> None:
    mcp.run(
        transport="http",
        host=settings.host,
        port=settings.port,
        path=settings.mcp_path,
    )


if __name__ == "__main__":
    main()
