from app.security.redact import redact_oracle_error, redact_secrets, safe_connection_label


def test_redact_password_literal():
    assert "secret" not in redact_secrets("pwd=secret host=db", password="secret")
    assert "***" in redact_secrets("pwd=secret host=db", password="secret")


def test_redact_user_password_at_dsn():
    text = "connect system/TopSecret@host:1521/orcl"
    redacted = redact_secrets(text, password="TopSecret")
    assert "TopSecret" not in redacted


def test_safe_connection_label_strips_userinfo():
    label = safe_connection_label("user/pass@dbhost:1521/svc")
    assert "pass" not in label
    assert "dbhost:1521/svc" in label


def test_redact_oracle_error():
    err = Exception("ORA-01017: invalid username/password; logon denied password=hunter2")
    msg = redact_oracle_error(err, password="hunter2")
    assert "hunter2" not in msg
