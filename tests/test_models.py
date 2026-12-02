import pytest
from pydantic import ValidationError

from app.models.tools import SessionSnapshotInput, SqlDetailsInput, TopSqlInput


def test_sql_id_validation():
    with pytest.raises(ValidationError):
        SqlDetailsInput(
            connection_string="localhost:1521/orcl",
            username="u",
            password="p",
            sql_id="BAD",
        )


def test_sql_id_ok():
    params = SqlDetailsInput(
        connection_string="localhost:1521/orcl",
        username="u",
        password="p",
        sql_id="4k8n2xq1abcd1",
    )
    assert params.sql_id == "4k8n2xq1abcd1"


def test_order_by_allowlist():
    params = TopSqlInput(
        connection_string="localhost:1521/orcl",
        username="u",
        password="p",
        order_by="cpu_time",
    )
    assert params.order_by == "cpu_time"


def test_session_username_separate_from_login():
    params = SessionSnapshotInput(
        connection_string="localhost:1521/orcl",
        username="diag_ro",
        password="p",
        session_username="APP_USER",
    )
    assert params.username == "diag_ro"
    assert params.session_username == "APP_USER"
