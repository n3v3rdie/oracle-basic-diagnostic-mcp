from app.models.common import DatabaseInfo, error_envelope, ok_envelope


def test_ok_envelope_partial_when_section_fails():
    payload = ok_envelope(
        tool="get_session_snapshot",
        service="oracle_basic_diagnostic",
        data={"active_sessions": [], "blocking": {"error_code": "INSUFFICIENT_PRIVILEGES"}},
        section_status={"active_sessions": "ok", "blocking": "error"},
        row_count=0,
    )
    assert payload["status"] == "partial"
    assert payload["data_quality"]["status"] == "partial"


def test_error_envelope_has_code():
    payload = error_envelope(
        tool="get_db_overview",
        service="oracle_basic_diagnostic",
        code="DATABASE_UNAVAILABLE",
        message="listener down",
        database=DatabaseInfo(name="ORCL"),
    )
    assert payload["status"] == "error"
    assert payload["error"]["code"] == "DATABASE_UNAVAILABLE"
    assert "password" not in payload["error"]["message"].lower()
