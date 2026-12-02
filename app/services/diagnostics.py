from __future__ import annotations

import time
from typing import Any

import oracledb

from app.config import Settings, get_settings
from app.connection import OracleConnectionError, classify_query_error, oracle_connection
from app.models.common import DatabaseInfo, TargetInfo, error_envelope, ok_envelope
from app.models.tools import (
    CapabilitiesInput,
    DbOverviewInput,
    ResourceSnapshotInput,
    SessionSnapshotInput,
    SqlDetailsInput,
    TopSqlInput,
)
from app.queries.sql_templates import CAPABILITY_VIEWS, PLAN_FORMATS, TOP_SQL_ORDER_BY
from app.services.repository import OracleRepository, SectionResult


class DiagnosticService:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()

    def _clamp(self, value: int, default: int, maximum: int) -> int:
        return max(1, min(value or default, maximum))

    def _database_info(self, repo: OracleRepository) -> DatabaseInfo:
        try:
            row = repo.fetch_one("capabilities.identity")
        except Exception:
            return DatabaseInfo()
        if not row:
            return DatabaseInfo()
        cdb_val = row.get("cdb")
        cdb = None
        if cdb_val is not None:
            cdb = str(cdb_val).upper() in {"YES", "Y", "TRUE", "1"}
        return DatabaseInfo(
            dbid=row.get("dbid"),
            name=row.get("db_name"),
            db_unique_name=row.get("db_unique_name"),
            cdb=cdb,
            version=row.get("version"),
            connected_as=row.get("session_user"),
        )

    def _assemble(
        self,
        *,
        tool: str,
        sections: list[SectionResult],
        database: DatabaseInfo,
        target: TargetInfo,
        started: float,
        request_id: str | None,
        investigation_id: str | None,
        extra_warnings: list[str] | None = None,
        extra_limitations: list[str] | None = None,
    ) -> dict[str, Any]:
        data: dict[str, Any] = {}
        section_status: dict[str, str] = {}
        views: list[str] = []
        warnings = list(extra_warnings or [])
        limitations = list(extra_limitations or [])
        row_count = 0

        for section in sections:
            section_status[section.name] = section.status
            views.extend(section.views)
            row_count += section.row_count
            if section.status == "ok":
                data[section.name] = section.data
            elif section.status == "no_data":
                data[section.name] = section.data
                if section.limitation:
                    limitations.append(f"{section.name}: {section.limitation}")
            else:
                data[section.name] = {
                    "error_code": section.error_code,
                    "message": section.error_message,
                }
                if section.limitation:
                    limitations.append(f"{section.name}: {section.limitation}")

        # unique views preserving order
        seen: set[str] = set()
        uniq_views: list[str] = []
        for view in views:
            key = view.upper()
            if key not in seen:
                seen.add(key)
                uniq_views.append(view)

        return ok_envelope(
            tool=tool,
            service=self.settings.service_name,
            data=data,
            views=uniq_views,
            database=database,
            target=target,
            section_status=section_status,
            warnings=warnings,
            limitations=limitations,
            execution_ms=int((time.perf_counter() - started) * 1000),
            row_count=row_count,
            request_id=request_id,
            investigation_id=investigation_id,
        )

    def _handle_conn_error(
        self,
        tool: str,
        exc: OracleConnectionError,
        started: float,
        request_id: str | None,
        investigation_id: str | None,
    ) -> dict[str, Any]:
        return error_envelope(
            tool=tool,
            service=self.settings.service_name,
            code=exc.code,
            message=exc.message,
            execution_ms=int((time.perf_counter() - started) * 1000),
            request_id=request_id,
            investigation_id=investigation_id,
        )

    def get_diagnostic_capabilities(self, params: CapabilitiesInput) -> dict[str, Any]:
        started = time.perf_counter()
        tool = "get_diagnostic_capabilities"
        try:
            with oracle_connection(
                params.connection_string,
                params.username,
                params.password.get_secret_value(),
                self.settings,
            ) as conn:
                repo = OracleRepository(conn, password=params.password.get_secret_value())
                database = self._database_info(repo)

                identity = repo.run_section(
                    "identity",
                    "capabilities.identity",
                    views=["V$INSTANCE", "V$DATABASE"],
                    as_list=False,
                )
                rac = repo.run_section(
                    "rac_probe",
                    "capabilities.rac_probe",
                    views=["GV$INSTANCE"],
                    as_list=False,
                )
                xplan = repo.run_section(
                    "dbms_xplan",
                    "capabilities.xplan_probe",
                    views=["ALL_PROCEDURES"],
                    as_list=False,
                )

                available: dict[str, Any] = {}
                missing: list[str] = []
                for view in CAPABILITY_VIEWS:
                    probe = repo.probe_view(view)
                    available[view] = probe.status == "ok"
                    if probe.status != "ok":
                        missing.append(view)

                rac_flag = False
                if rac.status == "ok" and isinstance(rac.data, dict):
                    rac_flag = int(rac.data.get("instance_count") or 0) > 1

                sections = [
                    identity,
                    SectionResult(
                        name="views",
                        status="ok",
                        data={"available": available, "missing_or_unavailable": missing},
                        row_count=len(available),
                    ),
                    SectionResult(
                        name="rac",
                        status="ok",
                        data={"is_rac": rac_flag, "instance_count": (rac.data or {}).get("instance_count")},
                        views=["GV$INSTANCE"],
                    ),
                    SectionResult(
                        name="dbms_xplan_display_cursor",
                        status="ok" if xplan.status == "ok" else "unsupported",
                        data={"available": xplan.status == "ok"},
                        views=["ALL_PROCEDURES"],
                        limitation=None if xplan.status == "ok" else "DBMS_XPLAN.DISPLAY_CURSOR not available",
                    ),
                ]
                return self._assemble(
                    tool=tool,
                    sections=sections,
                    database=database,
                    target=TargetInfo(),
                    started=started,
                    request_id=params.request_id,
                    investigation_id=params.investigation_id,
                )
        except OracleConnectionError as exc:
            return self._handle_conn_error(tool, exc, started, params.request_id, params.investigation_id)

    def get_db_overview(self, params: DbOverviewInput) -> dict[str, Any]:
        started = time.perf_counter()
        tool = "get_db_overview"
        try:
            with oracle_connection(
                params.connection_string,
                params.username,
                params.password.get_secret_value(),
                self.settings,
            ) as conn:
                repo = OracleRepository(conn, password=params.password.get_secret_value())
                database = self._database_info(repo)
                database_section = repo.run_section(
                    "database",
                    "overview.database",
                    views=["V$DATABASE"],
                    as_list=False,
                )
                version_section = repo.run_section(
                    "version",
                    "overview.version",
                    views=["V$VERSION"],
                    as_list=True,
                )
                instances = repo.run_section(
                    "instances",
                    "overview.instances",
                    views=["GV$INSTANCE"],
                    as_list=True,
                )
                if params.instance_name and instances.status == "ok" and isinstance(instances.data, list):
                    filtered = [
                        row for row in instances.data if row.get("instance_name") == params.instance_name
                    ]
                    instances.data = filtered
                    instances.row_count = len(filtered)
                    if not filtered:
                        instances.status = "no_data"
                        instances.limitation = f"instance_name={params.instance_name} not found"

                return self._assemble(
                    tool=tool,
                    sections=[database_section, version_section, instances],
                    database=database,
                    target=TargetInfo(instance_name=params.instance_name),
                    started=started,
                    request_id=params.request_id,
                    investigation_id=params.investigation_id,
                )
        except OracleConnectionError as exc:
            return self._handle_conn_error(tool, exc, started, params.request_id, params.investigation_id)

    def get_session_snapshot(self, params: SessionSnapshotInput) -> dict[str, Any]:
        started = time.perf_counter()
        tool = "get_session_snapshot"
        selected = params.sections or ["active_sessions", "wait_summary", "blocking", "longops"]
        top_n = self._clamp(params.top_n, self.settings.default_top_n_sessions, self.settings.max_top_n_sessions)
        try:
            with oracle_connection(
                params.connection_string,
                params.username,
                params.password.get_secret_value(),
                self.settings,
            ) as conn:
                repo = OracleRepository(conn, password=params.password.get_secret_value())
                database = self._database_info(repo)
                sections: list[SectionResult] = []

                common_binds = {
                    "instance_name": params.instance_name,
                    "username": params.session_username,
                    "sql_id": params.sql_id,
                    "wait_class": params.wait_class,
                    "top_n": top_n,
                }

                if "active_sessions" in selected:
                    qid = "sessions.active_with_sql" if params.include_sql_text else "sessions.active"
                    sections.append(
                        repo.run_section(
                            "active_sessions",
                            qid,
                            binds=common_binds,
                            views=["GV$SESSION", "GV$INSTANCE"]
                            + (["GV$SQLSTATS"] if params.include_sql_text else []),
                        )
                    )
                if "wait_summary" in selected:
                    sections.append(
                        repo.run_section(
                            "wait_summary",
                            "sessions.wait_summary",
                            binds={"instance_name": params.instance_name, "top_n": top_n},
                            views=["GV$SESSION", "GV$INSTANCE"],
                        )
                    )
                if "blocking" in selected:
                    blocking = repo.run_section(
                        "blocking",
                        "sessions.blocking",
                        binds={"instance_name": params.instance_name, "top_n": top_n},
                        views=["GV$SESSION", "GV$INSTANCE"],
                    )
                    roots = repo.run_section(
                        "root_blockers",
                        "sessions.root_blockers",
                        binds={"top_n": top_n},
                        views=["GV$SESSION"],
                    )
                    if blocking.status == "ok":
                        blocking.data = {
                            "pairs": blocking.data,
                            "root_blockers": roots.data if roots.status == "ok" else [],
                        }
                    sections.append(blocking)
                    if roots.status not in {"ok", "no_data"}:
                        sections.append(roots)
                if "longops" in selected:
                    sections.append(
                        repo.run_section(
                            "longops",
                            "sessions.longops",
                            binds={
                                "instance_name": params.instance_name,
                                "minimum_elapsed_seconds": params.minimum_elapsed_seconds,
                                "top_n": self._clamp(
                                    top_n,
                                    self.settings.default_top_n_longops,
                                    self.settings.max_top_n_longops,
                                ),
                            },
                            views=["GV$SESSION_LONGOPS", "GV$INSTANCE"],
                        )
                    )

                return self._assemble(
                    tool=tool,
                    sections=sections,
                    database=database,
                    target=TargetInfo(instance_name=params.instance_name),
                    started=started,
                    request_id=params.request_id,
                    investigation_id=params.investigation_id,
                    extra_limitations=["active_sessions/wait_summary/blocking/longops are current snapshots"],
                )
        except OracleConnectionError as exc:
            return self._handle_conn_error(tool, exc, started, params.request_id, params.investigation_id)

    def get_top_sql(self, params: TopSqlInput) -> dict[str, Any]:
        started = time.perf_counter()
        tool = "get_top_sql"
        top_n = self._clamp(params.top_n, self.settings.default_top_n_sql, self.settings.max_top_n_sql)
        query_id = TOP_SQL_ORDER_BY[params.order_by]
        try:
            with oracle_connection(
                params.connection_string,
                params.username,
                params.password.get_secret_value(),
                self.settings,
            ) as conn:
                repo = OracleRepository(conn, password=params.password.get_secret_value())
                database = self._database_info(repo)
                section = repo.run_section(
                    "top_sql",
                    query_id,
                    binds={
                        "instance_name": params.instance_name,
                        "top_n": top_n,
                        "include_sql_text": 1 if params.include_sql_text else 0,
                    },
                    views=["GV$SQLSTATS", "GV$INSTANCE"],
                )
                return self._assemble(
                    tool=tool,
                    sections=[section],
                    database=database,
                    target=TargetInfo(instance_name=params.instance_name),
                    started=started,
                    request_id=params.request_id,
                    investigation_id=params.investigation_id,
                    extra_limitations=[
                        "SQL statistics are cumulative cursor counters from GV$SQLSTATS, not a time-window rate",
                        f"ordered_by={params.order_by}",
                    ],
                )
        except OracleConnectionError as exc:
            return self._handle_conn_error(tool, exc, started, params.request_id, params.investigation_id)

    def get_sql_details(self, params: SqlDetailsInput) -> dict[str, Any]:
        started = time.perf_counter()
        tool = "get_sql_details"
        selected = params.sections or ["sql_statistics", "sql_plan", "sql_sessions"]
        top_n = self._clamp(params.top_n, self.settings.default_top_n_sessions, self.settings.max_top_n_sessions)
        try:
            with oracle_connection(
                params.connection_string,
                params.username,
                params.password.get_secret_value(),
                self.settings,
            ) as conn:
                repo = OracleRepository(conn, password=params.password.get_secret_value())
                database = self._database_info(repo)
                sections: list[SectionResult] = []

                if "sql_statistics" in selected:
                    stats = repo.run_section(
                        "sql_statistics",
                        "sql_details.stats",
                        binds={"sql_id": params.sql_id, "instance_name": params.instance_name},
                        views=["GV$SQLSTATS", "GV$INSTANCE"],
                    )
                    children = repo.run_section(
                        "sql_children",
                        "sql_details.children",
                        binds={
                            "sql_id": params.sql_id,
                            "child_number": params.child_number,
                            "instance_name": params.instance_name,
                        },
                        views=["GV$SQL", "GV$INSTANCE"],
                    )
                    if stats.status == "ok":
                        stats.data = {
                            "aggregates": stats.data,
                            "children": children.data if children.status in {"ok", "no_data"} else [],
                        }
                    sections.append(stats)

                if "sql_plan" in selected:
                    plan_format = PLAN_FORMATS[params.plan_format]
                    try:
                        sql = """
SELECT *
FROM TABLE(
  DBMS_XPLAN.DISPLAY_CURSOR(
    :sql_id,
    :child_number,
    :plan_format
  )
)
"""
                        rows = repo.fetch_raw(
                            sql,
                            {
                                "sql_id": params.sql_id,
                                "child_number": params.child_number,
                                "plan_format": plan_format,
                            },
                        )
                        if not rows:
                            sections.append(
                                SectionResult(
                                    name="sql_plan",
                                    status="no_data",
                                    data=[],
                                    views=["DBMS_XPLAN.DISPLAY_CURSOR"],
                                    limitation="cursor_not_in_cache",
                                )
                            )
                        else:
                            plan_text = [row.get("plan_table_output") for row in rows]
                            # detect "cannot find" style messages
                            joined = "\n".join(str(x) for x in plan_text if x is not None)
                            if "cannot find" in joined.lower() or "no plan" in joined.lower():
                                sections.append(
                                    SectionResult(
                                        name="sql_plan",
                                        status="no_data",
                                        data={"format": plan_format, "lines": plan_text},
                                        views=["DBMS_XPLAN.DISPLAY_CURSOR"],
                                        limitation="cursor_not_in_cache",
                                    )
                                )
                            else:
                                sections.append(
                                    SectionResult(
                                        name="sql_plan",
                                        status="ok",
                                        data={"format": plan_format, "lines": plan_text},
                                        views=["DBMS_XPLAN.DISPLAY_CURSOR"],
                                        row_count=len(plan_text),
                                    )
                                )
                    except oracledb.Error as exc:
                        code, message = classify_query_error(exc, password=params.password.get_secret_value())
                        sections.append(
                            SectionResult(
                                name="sql_plan",
                                status="unsupported" if code in {"UNSUPPORTED_CAPABILITY", "INSUFFICIENT_PRIVILEGES"} else "error",
                                data={},
                                views=["DBMS_XPLAN.DISPLAY_CURSOR"],
                                error_code=code,
                                error_message=message,
                                limitation=message,
                            )
                        )

                if "sql_sessions" in selected:
                    sections.append(
                        repo.run_section(
                            "sql_sessions",
                            "sql_details.sessions",
                            binds={
                                "sql_id": params.sql_id,
                                "include_inactive": 1 if params.include_inactive else 0,
                                "instance_name": params.instance_name,
                                "top_n": top_n,
                            },
                            views=["GV$SESSION", "GV$INSTANCE"],
                        )
                    )

                return self._assemble(
                    tool=tool,
                    sections=sections,
                    database=database,
                    target=TargetInfo(instance_name=params.instance_name),
                    started=started,
                    request_id=params.request_id,
                    investigation_id=params.investigation_id,
                    extra_limitations=["SQL statistics are cumulative cursor counters"],
                )
        except OracleConnectionError as exc:
            return self._handle_conn_error(tool, exc, started, params.request_id, params.investigation_id)

    def get_resource_snapshot(self, params: ResourceSnapshotInput) -> dict[str, Any]:
        started = time.perf_counter()
        tool = "get_resource_snapshot"
        selected = params.sections or ["memory", "tablespaces", "temp", "undo", "pdb_resource"]
        top_n = self._clamp(
            params.top_n,
            self.settings.default_top_n_tablespaces,
            self.settings.max_top_n_tablespaces,
        )
        lookback = self._clamp(
            params.lookback_minutes,
            self.settings.default_undo_lookback_minutes,
            self.settings.max_undo_lookback_minutes,
        )
        try:
            with oracle_connection(
                params.connection_string,
                params.username,
                params.password.get_secret_value(),
                self.settings,
            ) as conn:
                repo = OracleRepository(conn, password=params.password.get_secret_value())
                database = self._database_info(repo)
                sections: list[SectionResult] = []

                if "memory" in selected:
                    sga = repo.run_section("sga", "resources.sga", views=["V$SGA"])
                    sgainfo = repo.run_section("sgainfo", "resources.sgainfo", views=["V$SGAINFO"])
                    pga = repo.run_section("pga", "resources.pga", views=["V$PGASTAT"])
                    if any(s.status == "ok" for s in (sga, sgainfo, pga)):
                        final_status = "ok"
                    else:
                        final_status = next(
                            (s.status for s in (sga, sgainfo, pga) if s.status != "ok"),
                            "no_data",
                        )
                    sections.append(
                        SectionResult(
                            name="memory",
                            status=final_status,
                            data={
                                "sga": sga.data if sga.status in {"ok", "no_data"} else {"error": sga.error_message},
                                "sgainfo": sgainfo.data
                                if sgainfo.status in {"ok", "no_data"}
                                else {"error": sgainfo.error_message},
                                "pga": pga.data if pga.status in {"ok", "no_data"} else {"error": pga.error_message},
                            },
                            views=["V$SGA", "V$SGAINFO", "V$PGASTAT"],
                            row_count=sga.row_count + sgainfo.row_count + pga.row_count,
                            limitation="; ".join(x.limitation for x in (sga, sgainfo, pga) if x.limitation) or None,
                        )
                    )

                if "tablespaces" in selected:
                    sections.append(
                        repo.run_section(
                            "tablespaces",
                            "resources.tablespaces",
                            binds={
                                "tablespace_name": params.tablespace_name,
                                "include_offline": 1 if params.include_offline else 0,
                                "top_n": top_n,
                            },
                            views=["DBA_TABLESPACES", "DBA_DATA_FILES", "DBA_FREE_SPACE"],
                        )
                    )

                if "temp" in selected:
                    usage = repo.run_section(
                        "temp_usage",
                        "resources.temp_usage",
                        views=["DBA_TEMP_FILES", "V$TEMP_EXTENT_POOL"],
                    )
                    consumers = repo.run_section(
                        "temp_consumers",
                        "resources.temp_consumers",
                        binds={
                            "instance_name": params.instance_name,
                            "top_n": self._clamp(
                                top_n,
                                self.settings.default_top_n_temp,
                                self.settings.max_top_n_temp,
                            ),
                        },
                        views=["GV$TEMPSEG_USAGE", "GV$SESSION", "DBA_TABLESPACES"],
                    )
                    if usage.status == "ok" or consumers.status == "ok":
                        status = "ok"
                    else:
                        status = usage.status if usage.status != "no_data" else consumers.status
                    sections.append(
                        SectionResult(
                            name="temp",
                            status=status,
                            data={
                                "usage": usage.data if usage.status in {"ok", "no_data"} else {"error": usage.error_message},
                                "consumers": consumers.data
                                if consumers.status in {"ok", "no_data"}
                                else {"error": consumers.error_message},
                            },
                            views=usage.views + consumers.views,
                            row_count=usage.row_count + consumers.row_count,
                            limitation="; ".join(
                                x for x in [usage.limitation, consumers.limitation] if x
                            )
                            or None,
                            error_code=usage.error_code or consumers.error_code,
                            error_message=usage.error_message or consumers.error_message,
                        )
                    )

                if "undo" in selected:
                    extents = repo.run_section(
                        "undo_extents",
                        "resources.undo_extents",
                        views=["DBA_UNDO_EXTENTS"],
                    )
                    undostat = repo.run_section(
                        "undo_stat",
                        "resources.undo_stat",
                        binds={"lookback_minutes": lookback},
                        views=["V$UNDOSTAT"],
                    )
                    if extents.status == "ok" or undostat.status == "ok":
                        status = "ok"
                    else:
                        status = extents.status if extents.status != "no_data" else undostat.status
                    sections.append(
                        SectionResult(
                            name="undo",
                            status=status,
                            data={
                                "extents": extents.data
                                if extents.status in {"ok", "no_data"}
                                else {"error": extents.error_message},
                                "undostat": undostat.data
                                if undostat.status in {"ok", "no_data"}
                                else {"error": undostat.error_message},
                            },
                            views=extents.views + undostat.views,
                            row_count=extents.row_count + undostat.row_count,
                            limitation="; ".join(
                                x for x in [extents.limitation, undostat.limitation] if x
                            )
                            or None,
                        )
                    )

                if "pdb_resource" in selected:
                    sections.append(
                        repo.run_section(
                            "pdb_resource",
                            "resources.pdb_metric",
                            binds={"con_id": params.con_id, "pdb_name": params.pdb_name},
                            views=["GV$RSRCPDBMETRIC", "V$CONTAINERS"],
                        )
                    )

                return self._assemble(
                    tool=tool,
                    sections=sections,
                    database=database,
                    target=TargetInfo(
                        instance_name=params.instance_name,
                        pdb_name=params.pdb_name,
                        con_id=params.con_id,
                    ),
                    started=started,
                    request_id=params.request_id,
                    investigation_id=params.investigation_id,
                    extra_limitations=[
                        "used_percent = 100 * used_bytes / allocated_bytes; max_bytes is autoextend ceiling",
                        "pdb_resource is a live snapshot, not history",
                    ],
                )
        except OracleConnectionError as exc:
            return self._handle_conn_error(tool, exc, started, params.request_id, params.investigation_id)
