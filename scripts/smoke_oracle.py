#!/usr/bin/env python3
"""Smoke-check Oracle Basic Diagnostic MCP tools against a live database.

Usage:
  export ORACLE_CONNECTION_STRING='host:1521/service'
  export ORACLE_USERNAME='diag_ro'
  export ORACLE_PASSWORD='***'
  python scripts/smoke_oracle.py
  python scripts/smoke_oracle.py --tool get_db_overview
  python scripts/smoke_oracle.py --sql-id 4k8n2xq1abcd1
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

from app.models.tools import (
    CapabilitiesInput,
    DbOverviewInput,
    ResourceSnapshotInput,
    SessionSnapshotInput,
    SqlDetailsInput,
    TopSqlInput,
)
from app.services.diagnostics import DiagnosticService


def _require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise SystemExit(f"Missing required env var: {name}")
    return value


def main() -> int:
    load_dotenv(ROOT / ".env")

    parser = argparse.ArgumentParser(description="Smoke test Oracle diagnostic tools")
    parser.add_argument(
        "--tool",
        choices=[
            "all",
            "get_diagnostic_capabilities",
            "get_db_overview",
            "get_session_snapshot",
            "get_top_sql",
            "get_sql_details",
            "get_resource_snapshot",
        ],
        default="all",
    )
    parser.add_argument("--sql-id", default=None, help="Required for get_sql_details if --tool selects it")
    parser.add_argument("--top-n", type=int, default=5)
    parser.add_argument("--pretty", action="store_true", default=True)
    args = parser.parse_args()

    connection_string = _require_env("ORACLE_CONNECTION_STRING")
    username = _require_env("ORACLE_USERNAME")
    password = _require_env("ORACLE_PASSWORD")

    service = DiagnosticService()
    creds = {
        "connection_string": connection_string,
        "username": username,
        "password": password,
        "request_id": "smoke-local",
    }

    tools = {
        "get_diagnostic_capabilities": lambda: service.get_diagnostic_capabilities(
            CapabilitiesInput(**creds)
        ),
        "get_db_overview": lambda: service.get_db_overview(DbOverviewInput(**creds)),
        "get_session_snapshot": lambda: service.get_session_snapshot(
            SessionSnapshotInput(**creds, top_n=args.top_n, sections=["active_sessions", "wait_summary", "blocking"])
        ),
        "get_top_sql": lambda: service.get_top_sql(
            TopSqlInput(**creds, top_n=args.top_n, order_by="elapsed_time", include_sql_text=False)
        ),
        "get_resource_snapshot": lambda: service.get_resource_snapshot(
            ResourceSnapshotInput(**creds, top_n=args.top_n, sections=["memory", "tablespaces", "temp", "undo"])
        ),
    }

    selected = list(tools.keys()) if args.tool == "all" else [args.tool]
    if args.tool in {"all", "get_sql_details"}:
        if not args.sql_id:
            if args.tool == "get_sql_details":
                raise SystemExit("--sql-id is required for get_sql_details")
        else:
            tools["get_sql_details"] = lambda: service.get_sql_details(
                SqlDetailsInput(**creds, sql_id=args.sql_id, top_n=args.top_n)
            )
            if args.tool == "all":
                selected.append("get_sql_details")

    exit_code = 0
    for name in selected:
        print(f"\n=== {name} ===")
        result = tools[name]()
        status = result.get("status")
        error = result.get("error")
        print(f"status={status}")
        if error:
            print(f"error={error}")
            exit_code = 1
        section_status = (result.get("data_quality") or {}).get("section_status") or {}
        if section_status:
            print(f"sections={json.dumps(section_status, ensure_ascii=False)}")
        print(f"execution_ms={(result.get('meta') or {}).get('execution_ms')}")
        print(f"row_count={(result.get('meta') or {}).get('row_count')}")
        if args.pretty:
            # Keep output bounded for terminals
            preview = {
                "database": result.get("database"),
                "data_quality": result.get("data_quality"),
                "meta": result.get("meta"),
                "error": result.get("error"),
                "data_keys": sorted((result.get("data") or {}).keys()),
            }
            print(json.dumps(preview, ensure_ascii=False, indent=2, default=str))

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
